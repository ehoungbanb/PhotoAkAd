"""Chaîne de rendu.

Le MÊME code sert à l'aperçu (sur une image réduite) et à l'export (pleine
résolution) : l'aperçu est donc fidèle au rendu final. Les réglages de
géométrie sont exprimés en coordonnées normalisées, indépendantes de la taille.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from dataclasses import dataclass
from typing import Callable

from . import adjust, rawprofile
from . import colormath as cm
from .luts import apply_lut
from .settings import Aspect, CropRect, EditSettings, GeometrySettings


@dataclass
class Source:
    """Image à retoucher et ce qu'on sait d'elle."""

    image: np.ndarray  # SDR, P3 linéaire
    gain: np.ndarray | None = None  # rapport HDR / SDR (carte de gain d'iPhone)
    kind: str = "jpeg"
    raw_fit: dict | None = None  # profil « Auto » calé sur le JPEG de l'appareil


@dataclass
class Rendered:
    image: np.ndarray  # SDR, P3 linéaire, 0..1
    gain: np.ndarray | None = None  # à multiplier par `image` pour la version HDR

    def hdr(self) -> np.ndarray | None:
        return None if self.gain is None else (self.image * self.gain[..., None]).astype(np.float32)


_lut_provider: Callable[[str], tuple | None] = lambda _lid: None


def set_lut_provider(fn: Callable[[str], tuple | None]) -> None:
    global _lut_provider
    _lut_provider = fn


# --- couleur et tonalité ------------------------------------------------------------

def apply_color_modules(img: np.ndarray, s: EditSettings, kind: str = "jpeg", raw_fit: dict | None = None) -> np.ndarray:
    out = adjust.apply_wb(img, s.wb)
    out = adjust.apply_exposure(out, s.light.exposure)
    if kind == "raw":
        out = rawprofile.apply_profile(out, rawprofile.resolve(s.light.profile, raw_fit))
    out = adjust.apply_noise_reduction(out, s.detail)
    out = adjust.apply_tone(out, s.light)
    out = adjust.apply_color_grading(out, s.color, s.grading)
    out = adjust.apply_curves(out, s.curves)
    if s.look.lut_id and s.look.amount > 0:
        table = _lut_provider(s.look.lut_id)
        if table is not None:
            out = apply_lut(out, *table, s.look.amount)
    if out is not img:
        out = cm.fit_gamut(out)
    out = adjust.apply_sharpen(out, s.detail)
    out = adjust.apply_grain(out, s.grain)
    return out


# --- module « Recadrage et rotation » --------------------------------------

def aspect_ratio(aspect: Aspect, width: int, height: int) -> float | None:
    """Rapport largeur / hauteur imposé, ou None (libre)."""
    if aspect == "libre":
        return None
    if aspect == "original":
        return width / height
    a, b = aspect.split(":")
    return int(a) / int(b)


def fit_rect(ratio: float, inside: CropRect, img_w: int, img_h: int) -> CropRect:
    """Plus grand rectangle de rapport `ratio`, centré dans `inside` (normalisé)."""
    pw, ph = inside.w * img_w, inside.h * img_h
    if pw / ph > ratio:
        nw, nh = ph * ratio, ph
    else:
        nw, nh = pw, pw / ratio
    cx, cy = (inside.x + inside.w / 2) * img_w, (inside.y + inside.h / 2) * img_h
    return clamp_rect(
        CropRect.model_construct(
            x=(cx - nw / 2) / img_w, y=(cy - nh / 2) / img_h, w=nw / img_w, h=nh / img_h
        )
    )


def clamp_rect(r: CropRect) -> CropRect:
    w, h = min(max(r.w, 1e-4), 1.0), min(max(r.h, 1e-4), 1.0)
    x, y = min(max(r.x, 0.0), 1.0 - w), min(max(r.y, 0.0), 1.0 - h)
    return CropRect(x=x, y=y, w=w, h=h)


def effective_crop(g: GeometrySettings, w: int, h: int) -> CropRect:
    full = CropRect()
    rect = clamp_rect(g.crop) if g.crop else full
    ratio = aspect_ratio(g.aspect, w, h)
    if ratio is None:
        return rect
    # tolérance : un recadrage déjà au bon rapport est gardé tel quel
    if abs((rect.w * w) / (rect.h * h) - ratio) / ratio < 0.004:
        return rect
    return fit_rect(ratio, rect, w, h)


def straighten(img: np.ndarray, angle: float) -> np.ndarray:
    """Rotation autour du centre, agrandie juste assez pour ne laisser aucun coin vide."""
    if abs(angle) < 1e-3:
        return img
    h, w = img.shape[:2]
    a = math.radians(abs(angle))
    scale = math.cos(a) + max(w / h, h / w) * math.sin(a)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, scale)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def orient(img: np.ndarray, g: GeometrySettings) -> np.ndarray:
    if g.quarter_turns:
        img = np.rot90(img, k=-g.quarter_turns)  # sens horaire
    if g.flip_h:
        img = img[:, ::-1]
    return np.ascontiguousarray(straighten(np.ascontiguousarray(img), g.angle))


def crop(img: np.ndarray, r: CropRect) -> np.ndarray:
    h, w = img.shape[:2]
    x0, y0 = round(r.x * w), round(r.y * h)
    x1, y1 = max(x0 + 1, round((r.x + r.w) * w)), max(y0 + 1, round((r.y + r.h) * h))
    return img[y0:y1, x0:x1]


def apply_geometry(img: np.ndarray, g: GeometrySettings, *, do_crop: bool = True) -> np.ndarray:
    img = orient(img, g)
    if not do_crop:
        return img
    h, w = img.shape[:2]
    return np.ascontiguousarray(crop(img, effective_crop(g, w, h)))


# --- rendu complet ----------------------------------------------------------

def render_full(src: Source | np.ndarray, s: EditSettings, *, do_crop: bool = True) -> Rendered:
    """Applique tous les modules, dans l'ordre : couleur, puis géométrie (carte de gain comprise)."""
    if not isinstance(src, Source):
        src = Source(src)
    out = apply_color_modules(src.image, s, src.kind, src.raw_fit)
    out = np.clip(out, 0.0, 1.0)
    gain = src.gain
    if gain is None:
        return Rendered(apply_geometry(out, s.geometry, do_crop=do_crop))
    h, w = out.shape[:2]
    if gain.shape[:2] != (h, w):
        gain = cv2.resize(gain, (w, h), interpolation=cv2.INTER_LINEAR)
    both = apply_geometry(np.dstack([out, gain]), s.geometry, do_crop=do_crop)
    return Rendered(np.ascontiguousarray(both[..., :3]), np.ascontiguousarray(both[..., 3]))


def render(src: Source | np.ndarray, s: EditSettings, *, do_crop: bool = True) -> np.ndarray:
    return render_full(src, s, do_crop=do_crop).image


def social_crop(img: np.ndarray, ratio_name: str) -> np.ndarray:
    """Recadrage centré au format réseau (4:5, 9:16, 1:1) dans l'image déjà rendue."""
    h, w = img.shape[:2]
    a, b = ratio_name.split(":")
    rect = fit_rect(int(a) / int(b), CropRect(), w, h)
    return np.ascontiguousarray(crop(img, rect))
