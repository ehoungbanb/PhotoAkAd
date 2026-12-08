"""Import, aperçus et rendu des photos."""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path

import cv2
import numpy as np

from . import imaging, pipeline
from .catalog import Catalog, file_sha256
from .config import PROXY_SIZE, THUMB_SIZE, Paths
from .jobs import Job, JobManager
from .settings import EditSettings


class _LRU:
    def __init__(self, size: int):
        self.size, self.data, self.lock = size, OrderedDict(), threading.Lock()

    def get(self, key):
        with self.lock:
            if key in self.data:
                self.data.move_to_end(key)
                return self.data[key]
        return None

    def put(self, key, value) -> None:
        with self.lock:
            self.data[key] = value
            self.data.move_to_end(key)
            while len(self.data) > self.size:
                self.data.popitem(last=False)

    def drop(self, key) -> None:
        with self.lock:
            self.data.pop(key, None)


class Library:
    def __init__(self, paths: Paths, catalog: Catalog, jobs: JobManager):
        self.paths, self.catalog, self.jobs = paths, catalog, jobs
        self._proxies = _LRU(8)
        self._full = _LRU(2)

    # --- import ---------------------------------------------------------------
    @staticmethod
    def scan(folder: Path, recursive: bool = True) -> list[Path]:
        it = folder.rglob("*") if recursive else folder.glob("*")
        files = [
            p for p in it
            if p.is_file() and imaging.is_supported(p)
            and not any(part.startswith(".") for part in p.relative_to(folder).parts)
        ]
        return sorted(files, key=lambda p: str(p).lower())

    def start_import(self, folder: Path, recursive: bool = True, name: str | None = None) -> tuple[int, Job]:
        folder = folder.expanduser().resolve()
        if not folder.is_dir():
            raise FileNotFoundError(f"Dossier introuvable : {folder}")
        cid = self.catalog.create_collection(name or folder.name, folder)

        def work(job: Job) -> None:
            files = self.scan(folder, recursive)
            ids = [pid for f in files if (pid := self.catalog.add_photo(cid, f, imaging.kind_of(f)))]
            job.result = {"collection_id": cid, "photos": len(ids)}
            self.jobs.map(job, ids, self.prepare)
            job.message = f"{job.done - job.failed} photo(s) importée(s)"

        return cid, self.jobs.start("import", f"Import de « {folder.name} »", work)

    def prepare(self, pid: str) -> None:
        """Lit les infos, calcule l'empreinte, crée l'aperçu de travail et la vignette."""
        photo = self.catalog.photo(pid)
        path = Path(photo["path"])
        try:
            info = imaging.read_info(path)
            proxy = imaging.load_image(path, PROXY_SIZE)
            self._write_proxy(pid, proxy)
            self.catalog.update_photo(
                pid,
                width=info.width, height=info.height, taken_at=info.taken_at, camera=info.camera,
                sha256=file_sha256(path), size_bytes=path.stat().st_size,
                status="prete", error=None,
            )
            self.write_thumb(pid, proxy)
        except Exception as exc:
            self.catalog.update_photo(pid, status="erreur", error=str(exc))
            raise

    # --- cache ----------------------------------------------------------------
    def proxy_path(self, pid: str) -> Path:
        return self.paths.proxies / f"{pid}.png"

    def thumb_path(self, pid: str) -> Path:
        return self.paths.thumbs / f"{pid}.jpg"

    def _write_proxy(self, pid: str, linear: np.ndarray) -> None:
        bgr = cv2.cvtColor(imaging.to_uint16(linear), cv2.COLOR_RGB2BGR)
        cv2.imwrite(str(self.proxy_path(pid)), bgr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        self._proxies.put(pid, linear)

    def proxy(self, pid: str) -> np.ndarray:
        cached = self._proxies.get(pid)
        if cached is not None:
            return cached
        f = self.proxy_path(pid)
        if not f.exists():
            self.prepare(pid)
            return self._proxies.get(pid)
        bgr = cv2.imread(str(f), cv2.IMREAD_UNCHANGED)
        linear = imaging.srgb_to_linear(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 65535.0)
        self._proxies.put(pid, linear)
        return linear

    def full(self, pid: str) -> np.ndarray:
        cached = self._full.get(pid)
        if cached is not None:
            return cached
        img = imaging.load_image(self.catalog.photo(pid)["path"])
        self._full.put(pid, img)
        return img

    def write_thumb(self, pid: str, proxy: np.ndarray | None = None, settings: EditSettings | None = None) -> None:
        proxy = self.proxy(pid) if proxy is None else proxy
        settings = settings or self.catalog.settings(pid)
        small = imaging.resize_max(proxy, THUMB_SIZE * 2)
        out = imaging.resize_max(pipeline.render(small, settings), THUMB_SIZE)
        self.thumb_path(pid).write_bytes(imaging.encode_preview_jpeg(out, 82))

    def forget(self, pid: str) -> None:
        for f in (self.proxy_path(pid), self.thumb_path(pid), self.paths.edits / f"{pid}.json"):
            f.unlink(missing_ok=True)
        self._proxies.drop(pid)
        self._full.drop(pid)

    # --- rendu ----------------------------------------------------------------
    def render_jpeg(
        self,
        pid: str,
        settings: EditSettings | None,
        *,
        before: bool = False,
        size: int = PROXY_SIZE,
        do_crop: bool = True,
    ) -> bytes:
        """Aperçu JPEG. size=0 : pleine résolution (zoom 100 %)."""
        src = self.full(pid) if size == 0 else self.proxy(pid)
        if size:
            src = imaging.resize_max(src, size)
        settings = settings or self.catalog.settings(pid)
        if before:
            # « Avant » : aucun réglage de retouche, mais le même cadrage que
            # l'« Après », pour que la comparaison (rideau) reste alignée.
            out = pipeline.render(src, EditSettings(geometry=settings.geometry), do_crop=do_crop)
        else:
            out = pipeline.render(src, settings, do_crop=do_crop)
        return imaging.encode_preview_jpeg(out, 90 if size == 0 else 86)
