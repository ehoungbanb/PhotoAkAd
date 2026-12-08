"""Export par lot : toujours dans un dossier de sortie, jamais par-dessus un original."""

from __future__ import annotations

import re
import threading
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from . import imaging, pipeline
from .catalog import Catalog
from .jobs import Job, JobManager

_EXPORT_SLOTS = threading.Semaphore(3)  # une photo pleine résolution ≈ 1 Go de calcul


class ExportOptions(BaseModel):
    dest: str
    format: Literal["jpeg", "png"] = "jpeg"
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


def export_one(catalog: Catalog, pid: str, opts: ExportOptions, out_path: Path) -> Path:
    photo = catalog.photo(pid)
    with _EXPORT_SLOTS:
        img = imaging.load_image(photo["path"])
        out = pipeline.render(img, catalog.settings(pid))
        del img
        if opts.social != "aucun":
            out = pipeline.social_crop(out, opts.social)
        out = imaging.resize_max(out, opts.long_edge)
        if opts.format == "jpeg":
            exif = imaging.read_exif_bytes(photo["path"]) if opts.keep_exif else None
            data = imaging.encode_jpeg(out, opts.quality, exif)
        else:
            data = imaging.encode_png(out, opts.png_bits)
    tmp = out_path.with_name(f".{out_path.name}.part")
    tmp.write_bytes(data)
    tmp.replace(out_path)
    return out_path


def start_export(catalog: Catalog, jobs: JobManager, photo_ids: list[str], opts: ExportOptions) -> Job:
    dest = Path(opts.dest).expanduser().resolve()
    photos = [p for pid in photo_ids if (p := catalog.photo(pid)) and p["status"] == "prete"]
    if not photos:
        raise ValueError("Aucune photo prête à exporter.")
    originals = {Path(p["path"]).resolve() for p in photos}
    ext = ".jpg" if opts.format == "jpeg" else ".png"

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
        done = jobs.map(job, plan, lambda item: export_one(catalog, item[0], opts, item[1]))
        job.result = {"dest": str(dest), "files": [str(f) for f in done if f]}
        job.message = f"{len(job.result['files'])} photo(s) exportée(s) dans {dest}"

    return jobs.start("export", f"Export de {len(photos)} photo(s)", work)
