"""Format des réglages (schéma JSON versionné).

Chaque module a ses propres réglages ; un preset ou une synchronisation
ne copie que les modules choisis. Les curseurs bipolaires vont de -100 à 100,
les curseurs simples de 0 à 100. La valeur par défaut = « pas d'effet ».

Version 2 (Phase 2) : le module provisoire « base » est remplacé par les modules
Balance des blancs, Lumière, Couleur, Courbes, Étalonnage, Look, Détail et Grain.
Les réglages version 1 sont convertis automatiquement à la lecture.

Version 3 (Phases 3 et 4) : retouche du visage (peau, yeux et dents, maquillage ; mêmes réglages
pour tous les visages, ou par personne si on le choisit), cheveux, effacement au pinceau,
visage et corps, fond, cadrage qui suit le visage. Les réglages v2 restent valables tels quels.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 3

Aspect = Literal["original", "libre", "1:1", "4:5", "5:4", "2:3", "3:2", "9:16", "16:9"]
Profile = Literal["auto", "neutre", "standard", "vif", "portrait"]
HUES = ("rouge", "orange", "jaune", "vert", "turquoise", "bleu", "violet", "magenta")


class _Module(BaseModel):
    model_config = ConfigDict(extra="ignore")

    def is_default(self) -> bool:
        return self == type(self)()


def _bi(desc: str):
    return Field(0.0, ge=-100, le=100, description=desc)


def _uni(desc: str, default: float = 0.0):
    return Field(default, ge=0, le=100, description=desc)


class WhiteBalance(_Module):
    temperature: float = _bi("Température (− froid, + chaud)")
    tint: float = _bi("Teinte (− vert, + magenta)")


class Light(_Module):
    profile: Profile = Field("auto", description="Profil de rendu (RAW uniquement)")
    exposure: float = Field(0.0, ge=-4, le=4, description="Exposition (IL)")
    contrast: float = _bi("Contraste")
    highlights: float = _bi("Hautes lumières")
    shadows: float = _bi("Ombres")
    whites: float = _bi("Blancs")
    blacks: float = _bi("Noirs")


class HueAdjust(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hue: float = _bi("Teinte")
    sat: float = _bi("Saturation")
    lum: float = _bi("Luminance")


def _hsl_default() -> dict[str, HueAdjust]:
    return {h: HueAdjust() for h in HUES}


class Color(_Module):
    vibrance: float = _bi("Vibrance")
    saturation: float = _bi("Saturation")
    hsl: dict[str, HueAdjust] = Field(default_factory=_hsl_default)

    @field_validator("hsl")
    @classmethod
    def _all_hues(cls, v: dict[str, HueAdjust]) -> dict[str, HueAdjust]:
        return {h: v.get(h, HueAdjust()) for h in HUES}


Point = tuple[float, float]
_IDENTITY: list[Point] = [(0.0, 0.0), (1.0, 1.0)]


class Curves(_Module):
    """Points (entrée, sortie) dans l'espace encodé 0..1, triés par entrée."""

    rgb: list[Point] = Field(default_factory=lambda: list(_IDENTITY))
    r: list[Point] = Field(default_factory=lambda: list(_IDENTITY))
    g: list[Point] = Field(default_factory=lambda: list(_IDENTITY))
    b: list[Point] = Field(default_factory=lambda: list(_IDENTITY))

    @field_validator("rgb", "r", "g", "b")
    @classmethod
    def _clean(cls, pts: list[Point]) -> list[Point]:
        clean: dict[float, float] = {}
        for x, y in pts:
            clean[round(min(max(float(x), 0.0), 1.0), 4)] = round(min(max(float(y), 0.0), 1.0), 4)
        out = sorted(clean.items())
        if len(out) < 2:
            return list(_IDENTITY)
        return out[:16]


class Tone(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hue: float = Field(0.0, ge=0, le=360, description="Teinte (degrés)")
    sat: float = _uni("Intensité")
    lum: float = _bi("Luminance")


class Grading(_Module):
    shadows: Tone = Field(default_factory=Tone)
    midtones: Tone = Field(default_factory=Tone)
    highlights: Tone = Field(default_factory=Tone)
    global_: Tone = Field(default_factory=Tone, alias="global")
    blending: float = _uni("Fusion", 50.0)
    balance: float = _bi("Équilibre")

    model_config = ConfigDict(extra="ignore", populate_by_name=True, serialize_by_alias=True)


class Look(_Module):
    lut_id: str | None = None
    lut_name: str | None = None
    amount: float = _uni("Intensité", 100.0)


class Detail(_Module):
    sharpen: float = Field(0.0, ge=0, le=150, description="Netteté")
    radius: float = Field(1.0, ge=0.5, le=3.0, description="Rayon")
    masking: float = _uni("Masque (épargne les aplats et la peau)")
    noise: float = _uni("Réduction du bruit (luminance)")
    color_noise: float = _uni("Réduction du bruit (couleur)")


class Grain(_Module):
    amount: float = _uni("Quantité")
    size: float = _uni("Taille", 25.0)
    roughness: float = _uni("Irrégularité", 50.0)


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
    # cadrage qui suit le visage : le cadre est recalculé sur chaque photo (synchronisable sur un lot)
    follow_face: bool = False
    face_size: float = _uni("Taille du visage dans le cadre", 30.0)
    face_x: float = Field(0.5, ge=0, le=1, description="Position horizontale du visage")
    face_y: float = Field(0.3, ge=0, le=1, description="Hauteur des yeux dans le cadre")


# --- Phase 3 : retouche du visage -------------------------------------------------------
class Skin(BaseModel):
    model_config = ConfigDict(extra="ignore")
    blemishes: float = _uni("Imperfections")
    keep_moles: bool = True
    smooth: float = _uni("Lissage")
    texture: float = _bi("Texture")
    shine: float = _uni("Brillance")
    dark_circles: float = _uni("Cernes")
    wrinkles: float = _uni("Rides (front, lion, yeux)")
    folds: float = _uni("Sillons")
    neck: float = _uni("Cou")
    glow: float = _uni("Éclat")
    even: float = _uni("Teint uniforme")
    # part de la retouche de peau appliquée au cou et au corps (même réglages que le visage)
    body: float = _uni("Cou et corps", 100.0)


class EyesTeeth(BaseModel):
    model_config = ConfigDict(extra="ignore")
    whites: float = _uni("Blanc des yeux")
    iris: float = _uni("Éclat de l'iris")
    teeth: float = _uni("Dents")


class Makeup(BaseModel):
    model_config = ConfigDict(extra="ignore")
    lips: float = _uni("Lèvres")
    lips_color: str = Field("#a33a3f", pattern=r"^#[0-9a-fA-F]{6}$")
    shadow: float = _uni("Fard à paupières")
    shadow_color: str = Field("#8a6650", pattern=r"^#[0-9a-fA-F]{6}$")
    liner: float = _uni("Eyeliner")
    blush: float = _uni("Blush")
    blush_color: str = Field("#c96a5a", pattern=r"^#[0-9a-fA-F]{6}$")
    contour: float = _uni("Contouring")
    highlight: float = _uni("Hautes lumières")


class FaceAdjust(BaseModel):
    model_config = ConfigDict(extra="ignore")
    skin: Skin = Field(default_factory=Skin)
    eyes: EyesTeeth = Field(default_factory=EyesTeeth)
    makeup: Makeup = Field(default_factory=Makeup)


class Portrait(_Module):
    """Mêmes réglages pour tous les visages ; par personne seulement si `per_person`."""

    everyone: FaceAdjust = Field(default_factory=FaceAdjust)
    per_person: bool = False
    people: dict[str, FaceAdjust] = Field(default_factory=dict)  # « 1 », « 2 »… de gauche à droite

    def for_face(self, index: int) -> FaceAdjust:
        if self.per_person:
            return self.people.get(str(index + 1), self.everyone)
        return self.everyone


class Hair(_Module):
    flyaways: float = _uni("Mèches rebelles")
    smooth: float = _uni("Lissage")
    shine: float = _uni("Brillance")
    grey: float = _uni("Foncer les reflets gris")


class Stroke(BaseModel):
    points: list[Point] = Field(min_length=1, max_length=2000)  # normalisés, dans l'original
    radius: float = Field(gt=0, le=0.3)  # rapporté au grand côté de l'image


class Erase(_Module):
    strokes: list[Stroke] = Field(default_factory=list, max_length=200)


# --- Phase 4 : visage et corps, fond ----------------------------------------------------
class Reshape(_Module):
    eyes: float = _bi("Taille des yeux")
    nose: float = _bi("Largeur du nez")
    jaw: float = _bi("Mâchoire")
    chin: float = _bi("Menton")
    face: float = _bi("Visage")
    shoulders: float = _bi("Épaules")
    waist: float = _bi("Taille")
    hips: float = _bi("Hanches")
    arms: float = _bi("Bras")
    legs: float = _bi("Longueur des jambes")


class Background(_Module):
    clean: float = _uni("Nettoyer le fond")
    lum: float = _bi("Luminosité du fond")
    sat: float = _bi("Saturation du fond")
    replace: bool = False
    color: str = Field("#f3f0ea", pattern=r"^#[0-9a-fA-F]{6}$")
    shadows: float = _uni("Ombres gardées", 70.0)


class EditSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: int = SCHEMA_VERSION
    wb: WhiteBalance = Field(default_factory=WhiteBalance)
    light: Light = Field(default_factory=Light)
    color: Color = Field(default_factory=Color)
    curves: Curves = Field(default_factory=Curves)
    grading: Grading = Field(default_factory=Grading)
    look: Look = Field(default_factory=Look)
    detail: Detail = Field(default_factory=Detail)
    grain: Grain = Field(default_factory=Grain)
    geometry: GeometrySettings = Field(default_factory=GeometrySettings)
    portrait: Portrait = Field(default_factory=Portrait)
    hair: Hair = Field(default_factory=Hair)
    erase: Erase = Field(default_factory=Erase)
    reshape: Reshape = Field(default_factory=Reshape)
    background: Background = Field(default_factory=Background)

    @model_validator(mode="before")
    @classmethod
    def _migrate(cls, data):
        if isinstance(data, dict) and "base" in data:
            data = migrate_v1(data)
        return data

    def model_dump(self, **kw):  # JSON pur (listes, alias « global »), stable et comparable
        kw.setdefault("by_alias", True)
        kw.setdefault("mode", "json")
        return super().model_dump(**kw)


def migrate_v1(data: dict) -> dict:
    """Réglages Phase 1 -> Phase 2 (le module « base » est réparti dans les nouveaux)."""
    data = dict(data)
    base = data.pop("base", None) or {}
    exp = float(base.get("exposure", 0) or 0)
    data.setdefault("light", {})
    data["light"] = {**data["light"], "exposure": round(exp / 50.0, 3), "contrast": base.get("contrast", 0)}
    data["wb"] = {"temperature": base.get("temperature", 0), "tint": base.get("tint", 0)}
    data["color"] = {**data.get("color", {}), "saturation": base.get("saturation", 0)}
    data["version"] = SCHEMA_VERSION
    return data


MODULES: dict[str, str] = {
    "wb": "Balance des blancs",
    "light": "Lumière",
    "color": "Couleur",
    "curves": "Courbes",
    "grading": "Étalonnage",
    "look": "Look (LUT)",
    "detail": "Détail",
    "grain": "Grain",
    "geometry": "Recadrage et rotation",
    "portrait": "Retouche du visage",
    "hair": "Cheveux",
    "erase": "Effacement",
    "reshape": "Visage et corps",
    "background": "Fond",
}


def merge_modules(target: EditSettings, source: EditSettings | dict, modules: list[str]) -> EditSettings:
    """Copie dans `target` les modules `modules` de `source` (le reste est conservé)."""
    src = source if isinstance(source, EditSettings) else EditSettings.model_validate(source)
    data = target.model_dump()
    src_data = src.model_dump()
    for key in modules:
        if key not in MODULES:
            raise ValueError(f"Module inconnu : {key}")
        data[key] = src_data[key]
    return EditSettings.model_validate(data)
