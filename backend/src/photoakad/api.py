"""API HTTP de PhotoAKAD (servie en local)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import apple, models, pipeline
from .catalog import Catalog
from .config import PROXY_SIZE, Paths, default_paths
from .export import ExportOptions, default_dest, start_export
from .jobs import JobManager
from .library import Library
from .luts import LutError, Luts
from .presets import Presets
from .settings import HUES, MODULES, EditSettings, merge_modules

NO_CACHE = {"Cache-Control": "no-store"}


class ImportRequest(BaseModel):
    path: str
    recursive: bool = True
    name: str | None = None


class PhotoPatch(BaseModel):
    rating: int | None = Field(None, ge=0, le=5)
    flag: Literal[-1, 0, 1] | None = None


class SaveRequest(BaseModel):
    settings: EditSettings
    label: str = "Réglage"


class PreviewRequest(BaseModel):
    settings: EditSettings
    size: int = Field(PROXY_SIZE, ge=0, le=8192)
    crop: bool = True
    avant: bool = False
    entier: bool = False  # avec « avant » : photo d'origine entière, sans recadrage
    hdr: bool = False


class SettingsBody(BaseModel):
    settings: EditSettings


class PipetteRequest(BaseModel):
    settings: EditSettings
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    crop: bool = True


class HarmonizeRequest(BaseModel):
    reference_id: str
    photo_ids: list[str]


class PathBody(BaseModel):
    path: str


class HistoryMove(BaseModel):
    step: int | None = None
    to: int | None = None


class PresetCreate(BaseModel):
    name: str
    photo_id: str
    modules: list[str]


class ApplyRequest(BaseModel):
    photo_ids: list[str]
    modules: list[str] | None = None  # None = tous les modules du preset / de la source
    source_id: str | None = None
    preset_id: str | None = None


class PhotoIds(BaseModel):
    photo_ids: list[str] = Field(min_length=1)


class ExportRequest(BaseModel):
    photo_ids: list[str]
    options: ExportOptions


def create_app(paths: Paths | None = None, static_dir: Path | None = None) -> FastAPI:
    paths = paths or default_paths()
    catalog = Catalog(paths)
    jobs = JobManager()
    library = Library(paths, catalog, jobs)
    presets = Presets(paths.presets)
    luts = Luts(paths.luts)
    pipeline.set_lut_provider(luts.table)

    app = FastAPI(title="PhotoAKAD", version="0.2.0")
    app.state.catalog, app.state.jobs, app.state.library = catalog, jobs, library

    def photo_or_404(pid: str) -> dict:
        p = catalog.photo(pid)
        if not p:
            raise HTTPException(404, "Photo introuvable")
        return p

    def edit_payload(pid: str) -> dict:
        doc = catalog.read_edit_doc(pid)
        return {
            "settings": doc["settings"],
            "history": [{"label": h["label"], "at": h["at"]} for h in doc["history"]],
            "cursor": doc["cursor"],
            "revision": catalog.photo(pid)["revision"],
        }

    # --- infos ----------------------------------------------------------------
    @app.get("/api/info")
    def info() -> dict:
        return {
            "version": app.version,
            "home": str(paths.home),
            "modules": MODULES,
            "hues": list(HUES),
            "defaults": EditSettings().model_dump(),
            "hdr": apple.available(),
            "models": {k: models.available(k) for k in models.FILES},
        }

    def _osascript(script: str) -> dict:
        if sys.platform != "darwin":
            raise HTTPException(501, "Sélecteur natif disponible sur macOS uniquement")
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if res.returncode != 0:
            return {"path": None}
        return {"path": res.stdout.strip()}

    @app.post("/api/fs/choisir-dossier")
    def choose_folder() -> dict:
        """Ouvre le sélecteur de dossier natif de macOS."""
        return _osascript('POSIX path of (choose folder with prompt "Choisis un dossier")')

    @app.post("/api/fs/choisir-lut")
    def choose_lut() -> dict:
        return _osascript('POSIX path of (choose file with prompt "Choisis une LUT (.cube)")')

    # --- collections ----------------------------------------------------------
    @app.get("/api/collections")
    def list_collections() -> list[dict]:
        return [{**c, "export_dir": str(default_dest(paths.home, c["name"]))} for c in catalog.collections()]

    @app.post("/api/collections/import")
    def import_folder(req: ImportRequest) -> dict:
        try:
            cid, job = library.start_import(Path(req.path), req.recursive, req.name)
        except FileNotFoundError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"collection_id": cid, "job": job.to_dict()}

    @app.delete("/api/collections/{cid}")
    def delete_collection(cid: int) -> dict:
        """Retire la collection du catalogue (les originaux ne sont pas touchés)."""
        for pid in catalog.delete_collection(cid):
            library.forget(pid)
        return {"ok": True}

    @app.get("/api/collections/{cid}/photos")
    def list_photos(cid: int) -> list[dict]:
        return catalog.photos(cid)

    # --- photos ---------------------------------------------------------------
    @app.get("/api/photos/{pid}")
    def get_photo(pid: str) -> dict:
        return {"photo": photo_or_404(pid), **edit_payload(pid)}

    @app.patch("/api/photos/{pid}")
    def patch_photo(pid: str, patch: PhotoPatch) -> dict:
        photo_or_404(pid)
        catalog.update_photo(pid, **patch.model_dump(exclude_none=True))
        return catalog.photo(pid)

    @app.get("/api/photos/{pid}/vignette")
    def thumb(pid: str) -> FileResponse:
        photo_or_404(pid)
        f = library.thumb_path(pid)
        if not f.exists():
            raise HTTPException(404, "Vignette pas encore prête")
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=31536000"})

    @app.get("/api/photos/{pid}/apercu")
    def preview_saved(
        pid: str, avant: bool = False, entier: bool = False, size: int = PROXY_SIZE, crop: bool = True, hdr: bool = False
    ) -> Response:
        photo_or_404(pid)
        data = library.render_jpeg(pid, None, before=avant, whole=entier, size=size, do_crop=crop, hdr=hdr)
        return Response(data, media_type="image/jpeg", headers=NO_CACHE)

    @app.post("/api/photos/{pid}/apercu")
    def preview_live(pid: str, req: PreviewRequest) -> Response:
        """Aperçu de réglages non enregistrés (pendant qu'on bouge un curseur)."""
        photo_or_404(pid)
        data = library.render_jpeg(
            pid, req.settings, before=req.avant, whole=req.entier, size=req.size, do_crop=req.crop, hdr=req.hdr
        )
        return Response(data, media_type="image/jpeg", headers=NO_CACHE)

    @app.get("/api/photos/{pid}/source")
    def source_info(pid: str) -> dict:
        """Ce que PhotoAKAD sait de l'original : HDR, RAW (profil calé sur l'appareil)."""
        photo_or_404(pid)
        meta = library.meta(pid)
        fit = meta.get("raw_fit") or {}
        return {
            "kind": meta["kind"], "hdr": bool(meta.get("hdr")),
            "raw_auto": bool(fit), "de_standard": fit.get("de_standard"), "de_auto": fit.get("de_auto"),
        }

    @app.get("/api/photos/{pid}/visages")
    def photo_faces(pid: str) -> dict:
        """Visages trouvés (pour les réglages par personne) ; analyse calculée au premier appel."""
        photo_or_404(pid)
        return library.faces_info(pid)

    @app.post("/api/photos/{pid}/balance-auto")
    def auto_balance(pid: str) -> dict:
        photo_or_404(pid)
        t, g = library.auto_wb(pid)
        return {"temperature": t, "tint": g}

    @app.post("/api/photos/{pid}/pipette")
    def pipette(pid: str, req: PipetteRequest) -> dict:
        photo_or_404(pid)
        t, g = library.pick_wb(pid, req.settings, req.x, req.y, req.crop)
        return {"temperature": t, "tint": g}

    @app.put("/api/photos/{pid}/reglages")
    def save_settings(pid: str, req: SaveRequest) -> dict:
        photo_or_404(pid)
        catalog.save_settings(pid, req.settings, req.label)
        library.write_thumb(pid, settings=req.settings)
        return edit_payload(pid)

    @app.post("/api/photos/{pid}/historique")
    def move_history(pid: str, req: HistoryMove) -> dict:
        photo_or_404(pid)
        catalog.move_history(pid, req.step, req.to)
        library.write_thumb(pid)
        return edit_payload(pid)

    @app.get("/api/photos/{pid}/reglages.json")
    def settings_file(pid: str) -> dict:
        photo_or_404(pid)
        return catalog.read_edit_doc(pid)

    # --- presets & synchronisation -------------------------------------------
    @app.get("/api/presets")
    def list_presets() -> list[dict]:
        return presets.all()

    @app.post("/api/presets")
    def create_preset(req: PresetCreate) -> dict:
        photo_or_404(req.photo_id)
        try:
            return presets.create(req.name, catalog.settings(req.photo_id), req.modules)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/presets/{preset_id}")
    def delete_preset(preset_id: str) -> dict:
        try:
            presets.delete(preset_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    # --- LUT ------------------------------------------------------------------------
    @app.get("/api/luts")
    def list_luts() -> list[dict]:
        return luts.all()

    @app.post("/api/luts")
    def add_lut(req: PathBody) -> dict:
        try:
            return luts.add(Path(req.path))
        except (LutError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/luts/{lid}")
    def delete_lut(lid: str) -> dict:
        luts.delete(lid)
        return {"ok": True}

    # --- cohérence du lot ----------------------------------------------------------
    @app.post("/api/harmoniser")
    def harmonize(req: HarmonizeRequest) -> dict:
        """Même couleur et même luminosité de fond que la photo de référence."""
        ref = photo_or_404(req.reference_id)
        target, ref_bg = library.background(req.reference_id, catalog.settings(req.reference_id))
        targets = [pid for pid in req.photo_ids if pid != req.reference_id and catalog.photo(pid)]
        label = f"Harmonisé sur {ref['filename']}"

        def one(pid: str) -> dict:
            new, de, reliable = library.match_background(
                pid, catalog.settings(pid), target, ("wb.temperature", "wb.tint", "light.exposure")
            )
            catalog.save_settings(pid, new, label)
            library.write_thumb(pid)
            return {"id": pid, "filename": catalog.photo(pid)["filename"], "ecart": round(de, 2), "fiable": reliable}

        results = list(jobs.pool.map(one, targets))
        return {
            "reference": {"id": ref["id"], "lab": [round(float(v), 2) for v in target], "fiable": ref_bg.reliable},
            "updated": targets,
            "results": results,
        }

    @app.post("/api/appliquer")
    def apply(req: ApplyRequest) -> dict:
        """Applique un preset, ou synchronise les réglages d'une photo source, module par module."""
        if bool(req.source_id) == bool(req.preset_id):
            raise HTTPException(400, "Indique soit une photo source, soit un preset.")
        if req.preset_id:
            try:
                preset = presets.get(req.preset_id)
            except KeyError as exc:
                raise HTTPException(404, "Preset introuvable") from exc
            available = list(preset["modules"])
            source = EditSettings.model_validate({**EditSettings().model_dump(), **preset["modules"]})
            label = f"Preset « {preset['name']} »"
        else:
            preset = None
            src = photo_or_404(req.source_id)
            available = list(MODULES)
            source = catalog.settings(req.source_id)
            label = f"Synchronisé depuis {src['filename']}"
        modules = [m for m in (req.modules or available) if m in available]
        if not modules:
            raise HTTPException(400, "Aucun module à appliquer.")
        targets = [pid for pid in req.photo_ids if pid != req.source_id and catalog.photo(pid)]
        goal = (preset or {}).get("target") if req.preset_id else None
        if goal and not all(k.split(".")[0] in modules for k in goal["keys"]):
            goal = None  # le calage du fond n'a de sens qu'avec ses modules

        def one(pid: str) -> dict | None:
            new = merge_modules(catalog.settings(pid), source, modules)
            info = None
            if goal:
                new, de, reliable = library.match_background(pid, new, goal["background_lab"], tuple(goal["keys"]))
                info = {"id": pid, "ecart": round(de, 2), "fiable": reliable}
            catalog.save_settings(pid, new, label)
            library.write_thumb(pid)
            return info

        infos = list(jobs.pool.map(one, targets))  # list() : attend la fin et remonte les erreurs
        return {"updated": targets, "modules": modules, "fond": [i for i in infos if i]}

    # --- export & tâches ------------------------------------------------------
    @app.post("/api/export")
    def export(req: ExportRequest) -> dict:
        try:
            job = start_export(library, jobs, req.photo_ids, req.options)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return job.to_dict()

    @app.post("/api/tri")
    def start_cull(req: PhotoIds) -> dict:
        for pid in req.photo_ids:
            photo_or_404(pid)
        return library.start_cull(req.photo_ids).to_dict()

    @app.get("/api/taches/{jid}")
    def job_status(jid: str) -> dict:
        job = jobs.get(jid)
        if not job:
            raise HTTPException(404, "Tâche inconnue")
        return job.to_dict()

    # --- interface compilée (mode « app ») -----------------------------------
    if static_dir and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")

    return app


def _default_static() -> Path | None:
    d = Path(__file__).resolve().parents[3] / "frontend" / "dist" / "frontend" / "browser"
    return d if d.is_dir() else None


def make_app() -> FastAPI:
    """Point d'entrée d'uvicorn (`--factory`)."""
    return create_app(static_dir=_default_static())


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run("photoakad.api:make_app", factory=True, host="127.0.0.1", port=8765)
