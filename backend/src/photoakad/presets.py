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


# Presets livrés avec l'app (lecture seule).
# « target » : couleur visée pour le fond (CIE Lab), atteinte photo par photo en
# ajustant les curseurs listés : le fond est identique sur toute la série.
BUILTIN: list[dict] = [
    {
        "format": "photoakad-preset",
        "version": 2,
        "id": "blanc-casse-chaud-studio",
        "name": "Blanc cassé chaud studio",
        "builtin": True,
        "description": (
            "Fond blanc cassé à peine chaud (L* 96, b* +2,6), peau chaude et lumineuse, "
            "rouges et verts saturés. Le fond est calé photo par photo."
        ),
        "target": {"background_lab": [96.0, -0.3, 2.6], "keys": ["wb.temperature", "wb.tint", "light.whites"]},
        "modules": {
            "wb": {"temperature": 0.0, "tint": 0.0},
            "light": {
                "profile": "auto", "exposure": 0.12, "contrast": 10.0, "highlights": -12.0,
                "shadows": 14.0, "whites": 0.0, "blacks": -6.0,
            },
            "color": {
                "vibrance": 10.0,
                "saturation": 0.0,
                "hsl": {
                    "rouge": {"hue": 0.0, "sat": 20.0, "lum": -2.0},
                    "orange": {"hue": -3.0, "sat": 8.0, "lum": 12.0},
                    "jaune": {"hue": 0.0, "sat": 6.0, "lum": 0.0},
                    "vert": {"hue": 0.0, "sat": 22.0, "lum": -4.0},
                },
            },
            "grading": {
                # pas de teinte rosée dans les gris du fond : la chaleur de la peau vient des oranges (TSL)
                "shadows": {"hue": 45.0, "sat": 0.0, "lum": 0.0},
                "midtones": {"hue": 45.0, "sat": 4.0, "lum": 0.0},
                "highlights": {"hue": 60.0, "sat": 2.0, "lum": 0.0},
                "global": {"hue": 0.0, "sat": 0.0, "lum": 0.0},
                "blending": 50.0,
                "balance": 0.0,
            },
        },
        "created_at": "2026-12-08T00:00:00+00:00",
    }
]


def _normalize(preset: dict) -> dict:
    """Presets Phase 1 : le module « base » est converti au format v2."""
    mods = preset.get("modules", {})
    if "base" in mods:
        from .settings import migrate_v1

        migrated = migrate_v1({"base": mods["base"]})
        new = {k: v for k, v in mods.items() if k != "base"}
        new.update({k: migrated[k] for k in ("wb", "light", "color")})
        preset = {**preset, "modules": new, "version": 2}
    return preset


class Presets:
    def __init__(self, folder: Path):
        self.folder = folder

    def all(self) -> list[dict]:
        items = [_normalize(json.loads(f.read_text("utf-8"))) for f in sorted(self.folder.glob("*.json"))]
        return [*BUILTIN, *sorted(items, key=lambda p: p["name"].lower())]

    def get(self, preset_id: str) -> dict:
        for b in BUILTIN:
            if b["id"] == preset_id:
                return b
        f = self.folder / f"{preset_id}.json"
        if not f.exists():
            raise KeyError(preset_id)
        return _normalize(json.loads(f.read_text("utf-8")))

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
        if any(b["id"] == preset_id for b in BUILTIN):
            raise ValueError("Ce preset est fourni avec PhotoAKAD : il ne peut pas être supprimé.")
        (self.folder / f"{preset_id}.json").unlink(missing_ok=True)
