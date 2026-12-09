"""Import, aperçus et rendu des photos."""

from __future__ import annotations

import io
import json
import threading
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from . import apple, autocolor, cull, faces, imaging, models, pipeline, rawprofile
from .catalog import Catalog, file_sha256
from .config import PROXY_SIZE, THUMB_SIZE, Paths
from .jobs import Job, JobManager
from .settings import Detail, EditSettings, Grain


ANALYSIS_VERSION = 1


def _npz(seg: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.savez_compressed(buf, seg=seg)
    return buf.getvalue()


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
        self._analyses = _LRU(64)
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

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
        """Lit les infos, calcule l'empreinte, crée l'aperçu de travail (et sa carte HDR) et la vignette."""
        photo = self.catalog.photo(pid)
        path = Path(photo["path"])
        try:
            info = imaging.read_info(path)
            dec = imaging.decode_image(path, PROXY_SIZE)
            meta: dict = {"kind": info.kind, "headroom": 1.0, "hdr": dec.gain is not None}
            if info.kind == "raw":
                meta["headroom"] = rawprofile.HEADROOM
                preview = rawprofile.embedded_preview(path)
                fitted = rawprofile.fit(dec.image, preview) if preview is not None else None
                meta["raw_fit"] = fitted
            self._write_proxy(pid, dec, meta)
            self.catalog.update_photo(
                pid,
                width=info.width, height=info.height, taken_at=info.taken_at, camera=info.camera,
                sha256=file_sha256(path), size_bytes=path.stat().st_size,
                status="prete", error=None,
            )
            self.write_thumb(pid)
        except Exception as exc:
            self.catalog.update_photo(pid, status="erreur", error=str(exc))
            raise

    # --- cache ----------------------------------------------------------------
    def proxy_path(self, pid: str) -> Path:
        return self.paths.proxies / f"{pid}.heic"

    def _gain_path(self, pid: str) -> Path:
        return self.paths.proxies / f"{pid}.gain.png"

    def _meta_path(self, pid: str) -> Path:
        return self.paths.proxies / f"{pid}.json"

    def _faces_path(self, pid: str) -> Path:
        return self.paths.proxies / f"{pid}.faces.json"

    def _seg_path(self, pid: str) -> Path:
        return self.paths.proxies / f"{pid}.seg.npz"

    # --- analyse (visages, segmentation, corps) ---------------------------------
    def analysis(self, pid: str) -> faces.Analysis | None:
        """Calculée une fois sur l'aperçu de travail, gardée sur disque. None si les modèles manquent."""
        cached = self._analyses.get(pid)
        if cached is not None:
            return cached
        with self._analysis_lock(pid):
            cached = self._analyses.get(pid)
            if cached is not None:
                return cached
            fj, fs = self._faces_path(pid), self._seg_path(pid)
            an = None
            if fj.exists() and fs.exists():
                try:
                    data = json.loads(fj.read_text("utf-8"))
                    if data.get("v") == ANALYSIS_VERSION:
                        an = faces.Analysis.from_json(data, np.load(fs)["seg"])
                except Exception:  # cache abîmé : on recalcule
                    an = None
            if an is None:
                if not (models.available("face") and models.available("segment")):
                    return None
                an = faces.analyze(self.source(pid).image)
                fs.write_bytes(_npz(an.seg))
                fj.write_text(json.dumps({"v": ANALYSIS_VERSION, **an.to_json()}), "utf-8")
            self._analyses.put(pid, an)
            return an

    def _analysis_lock(self, pid: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(pid, threading.Lock())

    def faces_info(self, pid: str) -> dict:
        """Visages trouvés (cadres normalisés dans l'original, de gauche à droite) et personnes (corps)."""
        an = self.analysis(pid)
        if an is None:
            return {"available": False, "faces": [], "people": 0}
        return {
            "available": True,
            "faces": [
                {"index": i, "box": [round(v, 4) for v in f.box()], "eyes_closed": max(f.blink) > cull.BLINK}
                for i, f in enumerate(an.faces)
            ],
            "people": len(an.poses),
        }

    def start_cull(self, pids: list[str]) -> Job:
        """Tri automatique d'une sélection : netteté, yeux fermés, doublons."""

        def run(job: Job) -> None:
            def one(pid: str) -> cull.Score:
                return cull.score(pid, imaging.resize_max(self.source(pid).image, 1024), self.analysis(pid))

            scores = [s for s in self.jobs.map(job, pids, one) if s is not None]
            job.result = {"photos": [s.to_json() for s in cull.cull(scores)]}

        return self.jobs.start("tri", f"Tri de {len(pids)} photo(s)", run)

    def attach(self, pid: str, src: pipeline.Source, settings: EditSettings) -> pipeline.Source:
        """Ajoute à la source ce dont les réglages ont besoin (analyse, identifiant pour les caches)."""
        an = self.analysis(pid) if pipeline.needs_analysis(settings) else None
        return replace(src, analysis=an, key=pid)

    def thumb_path(self, pid: str) -> Path:
        return self.paths.thumbs / f"{pid}.jpg"

    def _write_proxy(self, pid: str, dec: imaging.Decoded, meta: dict) -> None:
        self.proxy_path(pid).write_bytes(imaging.encode_proxy(dec.image, meta["headroom"]))
        if dec.gain is not None:
            self._gain_path(pid).write_bytes(imaging.encode_gain(cv2.resize(
                dec.gain, (max(1, dec.gain.shape[1] // 2), max(1, dec.gain.shape[0] // 2)),
                interpolation=cv2.INTER_AREA)))
        else:
            self._gain_path(pid).unlink(missing_ok=True)
        self._meta_path(pid).write_text(json.dumps(meta), "utf-8")
        (self.paths.proxies / f"{pid}.png").unlink(missing_ok=True)  # ancien cache (Phase 1)
        self._proxies.put(pid, pipeline.Source(dec.image, dec.gain, meta["kind"], meta.get("raw_fit")))

    def meta(self, pid: str) -> dict:
        f = self._meta_path(pid)
        if not f.exists() or not self.proxy_path(pid).exists():
            self.prepare(pid)
        return json.loads(f.read_text("utf-8"))

    def source(self, pid: str) -> pipeline.Source:
        """Aperçu de travail (2048 px) prêt pour la chaîne de rendu."""
        cached = self._proxies.get(pid)
        if cached is not None:
            return cached
        meta = self.meta(pid)
        cached = self._proxies.get(pid)  # prepare() vient peut-être de le créer
        if cached is not None:
            return cached
        img = imaging.decode_proxy(self.proxy_path(pid).read_bytes(), meta["headroom"])
        gain = None
        if meta.get("hdr") and self._gain_path(pid).exists():
            gain = imaging.decode_gain(self._gain_path(pid).read_bytes())
            gain = cv2.resize(gain, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
        src = pipeline.Source(img, gain, meta["kind"], meta.get("raw_fit"))
        self._proxies.put(pid, src)
        return src

    def proxy(self, pid: str) -> np.ndarray:
        return self.source(pid).image

    def full_source(self, pid: str) -> pipeline.Source:
        cached = self._full.get(pid)
        if cached is not None:
            return cached
        meta = self.meta(pid)
        dec = imaging.decode_image(self.catalog.photo(pid)["path"])
        src = pipeline.Source(dec.image, dec.gain, meta["kind"], meta.get("raw_fit"))
        self._full.put(pid, src)
        return src

    def write_thumb(self, pid: str, settings: EditSettings | None = None) -> None:
        settings = settings or self.catalog.settings(pid)
        src = self.source(pid)
        small = replace(self.attach(pid, src, settings), image=imaging.resize_max(src.image, THUMB_SIZE * 2), gain=None)
        out = imaging.resize_max(pipeline.render(small, settings), THUMB_SIZE)
        self.thumb_path(pid).write_bytes(imaging.encode_preview_jpeg(out, 82))

    def forget(self, pid: str) -> None:
        for f in (
            self.proxy_path(pid), self._gain_path(pid), self._meta_path(pid),
            self._faces_path(pid), self._seg_path(pid),
            self.paths.proxies / f"{pid}.png", self.thumb_path(pid), self.paths.edits / f"{pid}.json",
        ):
            f.unlink(missing_ok=True)
        self._proxies.drop(pid)
        self._full.drop(pid)
        self._analyses.drop(pid)

    # --- rendu ----------------------------------------------------------------
    def render_jpeg(
        self,
        pid: str,
        settings: EditSettings | None,
        *,
        before: bool = False,
        whole: bool = False,
        size: int = PROXY_SIZE,
        do_crop: bool = True,
        hdr: bool = False,
    ) -> bytes:
        """Aperçu JPEG (Display P3). size=0 : pleine résolution (zoom 100 %).

        `before` : sans retouche ; avec `whole`, la photo d'origine entière (sans
        recadrage ni rotation), sinon le même cadrage que l'« Après » (rideau aligné).
        `hdr` : JPEG avec carte de gain, affiché en HDR sur un écran compatible.
        """
        src = self.full_source(pid) if size == 0 else self.source(pid)
        if size:
            scale_img = imaging.resize_max(src.image, size)
            gain = None
            if src.gain is not None and hdr:
                gain = cv2.resize(src.gain, (scale_img.shape[1], scale_img.shape[0]), interpolation=cv2.INTER_AREA)
            src = replace(src, image=scale_img, gain=gain)
        elif not hdr:
            src = replace(src, gain=None)
        settings = settings or self.catalog.settings(pid)
        if before:
            # pour un RAW, l'« avant » est le rendu de l'appareil (profil Auto par défaut)
            settings = EditSettings() if whole else EditSettings(geometry=settings.geometry)
        src = self.attach(pid, src, settings)
        out = pipeline.render_full(src, settings, do_crop=do_crop)
        quality = 90 if size == 0 else 86
        if hdr and out.gain is not None and apple.available():
            return apple.encode(out.image, out.hdr(), "jpeg", quality)
        return imaging.encode_preview_jpeg(out.image, quality)

    # --- mesures : balance auto, pipette, fond -----------------------------------
    def _work(self, pid: str):
        src = self.source(pid)
        img = autocolor.small(src.image)

        def render(im: np.ndarray, st: EditSettings) -> np.ndarray:
            st = st.model_copy(update={"detail": Detail(), "grain": Grain()})
            return np.clip(pipeline.apply_color_modules(im, st, src.kind, src.raw_fit), 0, 1)

        return img, render

    def auto_wb(self, pid: str) -> tuple[float, float]:
        return autocolor.auto_wb(self.source(pid).image)

    def pick_wb(self, pid: str, settings: EditSettings, x: float, y: float, crop: bool = True) -> tuple[float, float]:
        """Pipette : (x, y) normalisés dans l'image affichée (après rotation et recadrage)."""
        img = imaging.resize_max(self.source(pid).image, 1024)
        shown = pipeline.apply_geometry(img, settings.geometry, do_crop=crop)
        return autocolor.neutral_wb(autocolor.sample(shown, x, y), (settings.wb.temperature, settings.wb.tint))

    def background(self, pid: str, settings: EditSettings) -> tuple[np.ndarray, autocolor.Background]:
        img, render = self._work(pid)
        bg = autocolor.find_background(img)
        return autocolor.bg_lab(render(img, settings), bg), bg

    def match_background(
        self, pid: str, settings: EditSettings, target, keys: tuple[str, ...]
    ) -> tuple[EditSettings, float, bool]:
        img, render = self._work(pid)
        out, de, bg = autocolor.match_background(img, settings, np.asarray(target), render, keys)
        return out, de, bg.reliable
