"""Chaîne de rendu.

Le MÊME code sert à l'aperçu (sur une image réduite) et à l'export (pleine
résolution) : l'aperçu est donc fidèle au rendu final. Les réglages de
géométrie sont exprimés en coordonnées normalisées, indépendantes de la taille.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from .settings import Aspect, BaseSettings, CropRect, EditSettings, GeometrySettings

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)  # Rec. 709, linéaire


# --- module « Réglages de base » -------------------------------------------

def apply_base(img: np.ndarray, s: BaseSettings) -> np.ndarray:
    if s.is_default():
        return img
    out = img.astype(np.float32, copy=True)

    if s.temperature or s.tint:
        t, g = s.temperature / 100.0, s.tint / 100.0
        gains = np.array(
            [2 ** (0.35 * t), 2 ** (-0.25 * g), 2 ** (-0.35 * t)], dtype=np.float32
        )
        gains /= float(gains @ LUMA)  # luminance constante
        out *= gains

    if s.exposure:
        out *= 2.0 ** (s.exposure / 50.0)  # ±2 IL

    if s.contrast:
        # courbe en S douce dans l'espace perceptuel, centrée sur le gris moyen
        c = s.contrast / 100.0
        v = np.clip(out, 0, None) ** (1 / 2.2)
        hi = np.clip(v, 0, 1)
        smooth = hi * hi * (3 - 2 * hi)
        v = np.where(v <= 1, v + c * (smooth - hi), v)
        out = np.clip(v, 0, None) ** 2.2

    if s.saturation:
        y = out @ LUMA
        out = y[..., None] + (out - y[..., None]) * (1 + s.saturation / 100.0)
        out = np.clip(out, 0, None)

    return out.astype(np.float32, copy=False)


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

def render(img: np.ndarray, s: EditSettings, *, do_crop: bool = True) -> np.ndarray:
    """Applique tous les modules, dans l'ordre : couleur, puis géométrie."""
    out = apply_base(img, s.base)
    out = apply_geometry(out, s.geometry, do_crop=do_crop)
    return np.clip(out, 0.0, 1.0)


def social_crop(img: np.ndarray, ratio_name: str) -> np.ndarray:
    """Recadrage centré au format réseau (4:5, 9:16, 1:1) dans l'image déjà rendue."""
    h, w = img.shape[:2]
    a, b = ratio_name.split(":")
    rect = fit_rect(int(a) / int(b), CropRect(), w, h)
    return np.ascontiguousarray(crop(img, rect))
