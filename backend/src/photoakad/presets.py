"""Presets : un sous-ensemble de modules enregistré sous un nom, en JSON."""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from pathlib import Path

from .catalog import now
from .settings import MODULES, EditSettings


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower() or "preset"


class Presets:
    def __init__(self, folder: Path):
        self.folder = folder

    def all(self) -> list[dict]:
        items = [json.loads(f.read_text("utf-8")) for f in sorted(self.folder.glob("*.json"))]
        return sorted(items, key=lambda p: p["name"].lower())

    def get(self, preset_id: str) -> dict:
        f = self.folder / f"{preset_id}.json"
        if not f.exists():
            raise KeyError(preset_id)
        return json.loads(f.read_text("utf-8"))

    def create(self, name: str, settings: EditSettings, modules: list[str]) -> dict:
        modules = [m for m in modules if m in MODULES]
        if not modules:
            raise ValueError("Choisis au moins un module.")
        pid = f"{_slug(name)}-{uuid.uuid4().hex[:6]}"
        data = settings.model_dump()
        preset = {
            "format": "photoakad-preset",
            "version": settings.version,
            "id": pid,
            "name": name.strip() or "Preset",
            "modules": {m: data[m] for m in modules},
            "created_at": now(),
        }
        (self.folder / f"{pid}.json").write_text(json.dumps(preset, ensure_ascii=False, indent=2), "utf-8")
        return preset

    def delete(self, preset_id: str) -> None:
        (self.folder / f"{preset_id}.json").unlink(missing_ok=True)
