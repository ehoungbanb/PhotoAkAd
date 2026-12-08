"""Format des réglages (schéma JSON versionné).

Chaque module a ses propres réglages ; un preset ou une synchronisation
ne copie que les modules choisis. Les curseurs bipolaires vont de -100 à 100,
les curseurs simples de 0 à 100. La valeur 0 = « pas d'effet ».
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1

Aspect = Literal["original", "libre", "1:1", "4:5", "5:4", "2:3", "3:2", "9:16", "16:9"]


class _Module(BaseModel):
    model_config = ConfigDict(extra="ignore")

    def is_default(self) -> bool:
        return self == type(self)()


class BaseSettings(_Module):
    """Réglages de base, provisoires : remplacés par le module Couleur en Phase 2."""

    exposure: float = Field(0, ge=-100, le=100, description="Exposition (±2 IL)")
    contrast: float = Field(0, ge=-100, le=100, description="Contraste")
    temperature: float = Field(0, ge=-100, le=100, description="Température")
    tint: float = Field(0, ge=-100, le=100, description="Teinte")
    saturation: float = Field(0, ge=-100, le=100, description="Saturation")


class CropRect(BaseModel):
    """Rectangle normalisé (0..1) dans l'image redressée."""

    x: float = Field(0, ge=0, le=1)
    y: float = Field(0, ge=0, le=1)
    w: float = Field(1, gt=0, le=1)
    h: float = Field(1, gt=0, le=1)


class GeometrySettings(_Module):
    angle: float = Field(0, ge=-45, le=45, description="Redressement (degrés)")
    quarter_turns: int = Field(0, ge=0, le=3, description="Rotation par quart de tour")
    flip_h: bool = False
    aspect: Aspect = "original"
    crop: CropRect | None = None


class EditSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: int = SCHEMA_VERSION
    base: BaseSettings = Field(default_factory=BaseSettings)
    geometry: GeometrySettings = Field(default_factory=GeometrySettings)


MODULES: dict[str, str] = {
    "base": "Réglages de base",
    "geometry": "Recadrage et rotation",
}


def merge_modules(target: EditSettings, source: EditSettings | dict, modules: list[str]) -> EditSettings:
    """Copie dans `target` les modules `modules` de `source` (le reste est conservé)."""
    src = source if isinstance(source, EditSettings) else EditSettings.model_validate(source)
    data = target.model_dump()
    for key in modules:
        if key not in MODULES:
            raise ValueError(f"Module inconnu : {key}")
        data[key] = getattr(src, key).model_dump()
    return EditSettings.model_validate(data)
