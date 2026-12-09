"""Export par lot : toujours dans un dossier de sortie, jamais par-dessus un original."""

from __future__ import annotations

from dataclasses import replace

import re
import threading
from datetime import date
from pathlib import Path
from typing import Literal

from typing import TYPE_CHECKING

import numpy as np
from pydantic import BaseModel, Field

from . import apple, imaging, pipeline
from .jobs import Job, JobManager

if TYPE_CHECKING:
    from .library import Library

_EXPORT_SLOTS = threading.Semaphore(3)  # une photo pleine résolution ≈ 1 Go de calcul


class ExportOptions(BaseModel):
    dest: str
    format: Literal["jpeg", "heic", "png"] = "jpeg"
    space: Literal["p3", "srgb"] = "p3"
    hdr: bool = True  # carte de gain HDR (JPEG / HEIC) quand la source en a une
    quality: int = Field(92, ge=50, le=100)
    png_bits: Literal[8, 16] = 8
    long_edge: int | None = Field(None, ge=64, le=20000)
    social: Literal["aucun", "1:1", "4:5", "9:16"] = "aucun"
    template: str = "{nom}"
    keep_exif: bool = True


_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def output_name(template: str, photo: dict, index: int, collection: str, social: str) -> str:
    taken = (photo.get("taken_at") or "")[:10] or date.today().isoformat()
    name = (template or "{nom}").format_map(
        {
            "nom": Path(photo["filename"]).stem,
            "n": f"{index:03d}",
            "date": taken,
            "collection": collection,
            "format": "" if social == "aucun" else social.replace(":", "x"),
        }
    )
    name = _BAD.sub("_", name).strip(" .") or f"photo_{index:03d}"
    return name


def unique_path(folder: Path, stem: str, ext: str, forbidden: set[Path]) -> Path:
    candidate = folder / f"{stem}{ext}"
    n = 2
    while candidate.exists() or candidate.resolve() in forbidden:
        candidate = folder / f"{stem}-{n}{ext}"
        n += 1
    return candidate


def export_one(library: "Library", pid: str, opts: ExportOptions, out_path: Path) -> Path:
    photo = library.catalog.photo(pid)
    with _EXPORT_SLOTS:
        src = library.full_source(pid)
        want_hdr = opts.hdr and opts.format in ("jpeg", "heic") and src.gain is not None and apple.available()
        if not want_hdr:
            src = replace(src, gain=None)
        settings = library.catalog.settings(pid)
        out = pipeline.render_full(library.attach(pid, src, settings), settings)
        stack = out.image if out.gain is None else np.dstack([out.image, out.gain])
        if opts.social != "aucun":
            stack = pipeline.social_crop(stack, opts.social)
        stack = imaging.resize_max(stack, opts.long_edge)
        img = np.ascontiguousarray(stack[..., :3])
        exif = imaging.read_exif_bytes(photo["path"]) if opts.keep_exif else None
        if want_hdr:
            hdr = img * stack[..., 3:4]
            data = apple.encode(img, hdr, opts.format, opts.quality, opts.space)
            if opts.format == "jpeg":
                data = imaging.inject_jpeg_exif(data, exif)
        elif opts.format == "jpeg":
            data = imaging.encode_jpeg(img, opts.quality, exif, opts.space)
        elif opts.format == "heic":
            data = imaging.encode_heic(img, opts.quality, exif, opts.space)
        else:
            data = imaging.encode_png(img, opts.png_bits, opts.space)
        del src, out, stack, img
    tmp = out_path.with_name(f".{out_path.name}.part")
    tmp.write_bytes(data)
    tmp.replace(out_path)
    return out_path


def default_dest(home: Path, collection_name: str) -> Path:
    """Dossier proposé par défaut : <bibliothèque>/Exports/<nom de la collection>."""
    name = _BAD.sub("_", collection_name).strip(" .") or "Collection"
    return home / "Exports" / name


def start_export(library: "Library", jobs: JobManager, photo_ids: list[str], opts: ExportOptions) -> Job:
    catalog = library.catalog
    dest = Path(opts.dest).expanduser().resolve()
    photos = [p for pid in photo_ids if (p := catalog.photo(pid)) and p["status"] == "prete"]
    if not photos:
        raise ValueError("Aucune photo prête à exporter.")
    originals = {Path(p["path"]).resolve() for p in photos}
    ext = {"jpeg": ".jpg", "heic": ".heic", "png": ".png"}[opts.format]

    def work(job: Job) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        # noms réservés d'avance, dans l'ordre, pour un résultat stable
        plan: list[tuple[str, Path]] = []
        reserved: set[Path] = set(originals)
        for i, p in enumerate(photos, start=1):
            coll = (catalog.collection(p["collection_id"]) or {}).get("name", "")
            stem = output_name(opts.template, p, i, coll, opts.social)
            target = unique_path(dest, stem, ext, reserved)
            reserved.add(target.resolve())
            plan.append((p["id"], target))
        done = jobs.map(job, plan, lambda item: export_one(library, item[0], opts, item[1]))
        job.result = {"dest": str(dest), "files": [str(f) for f in done if f]}
        job.message = f"{len(job.result['files'])} photo(s) exportée(s) dans {dest}"

    return jobs.start("export", f"Export de {len(photos)} photo(s)", work)
