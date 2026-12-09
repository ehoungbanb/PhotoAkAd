"""RAW : décodage linéaire et profils de rendu.

Le RAW est décodé en lumière « scène » (P3 linéaire, sans courbe), avec une
marge de 1 IL au-dessus du blanc pour récupérer les hautes lumières. Un profil
transforme ensuite cette lumière en image « affichable » :

- Auto : courbe de tons et saturation calées, pour chaque fichier, sur le JPEG
  que l'appareil a lui-même intégré dans le RAW (le rendu « comme l'appareil »).
- Neutre, Standard, Vif, Portrait : profils fixes.
"""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import rawpy
from PIL import Image, ImageCms

from . import colormath as cm
from .adjust import HUE_CENTERS, hue_weights

HEADROOM = 2.0  # le blanc capteur est ramené à 0.5 puis remonté : 1 IL de marge
_X_LO, _X_HI = -14.0, 1.5  # domaine de la courbe (log2 de la luminance scène)


def decode_raw(path: Path, max_size: int | None) -> np.ndarray:
    with rawpy.imread(str(path)) as raw:
        sizes = raw.sizes
        half = bool(max_size) and min(sizes.width, sizes.height) // 2 >= max_size * 0.6
        rgb = raw.postprocess(
            use_camera_wb=True,
            output_bps=16,
            gamma=(1, 1),
            no_auto_bright=True,
            bright=1.0 / HEADROOM,
            highlight_mode=rawpy.HighlightMode.Blend,
            output_color=rawpy.ColorSpace.P3D65,
            half_size=half,
        )
    return (rgb.astype(np.float32) / 65535.0) * np.float32(HEADROOM)


def embedded_preview(path: Path) -> np.ndarray | None:
    """JPEG intégré par l'appareil, en P3 linéaire (ou None)."""
    try:
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
    except Exception:
        return None
    if thumb.format != rawpy.ThumbFormat.JPEG:
        return None
    with Image.open(io.BytesIO(thumb.data)) as im:
        im = im.convert("RGB")
        icc = im.info.get("icc_profile")
        if icc:
            try:
                src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                im = ImageCms.profileToProfile(im, src, ImageCms.createProfile("sRGB"), outputMode="RGB")
            except Exception:
                pass
        arr = np.asarray(im).astype(np.float32) / 255.0
    return cm.mat(cm.decode(arr), cm.SRGB_TO_P3)


# --- application d'un profil ---------------------------------------------------------

def _curve_lut(points: tuple) -> tuple[np.ndarray, np.ndarray]:
    pts = np.array(points, np.float32)
    xs = np.concatenate([[_X_LO], pts[:, 0], [_X_HI + 4]])
    ys = np.concatenate([[0.0], pts[:, 1], [max(1.0, float(pts[-1, 1]))]])
    return xs.astype(np.float32), np.maximum.accumulate(ys).astype(np.float32)


def apply_profile(img: np.ndarray, prof: dict) -> np.ndarray:
    xs, ys = _curve_lut(tuple(map(tuple, prof["curve"])))
    y = np.maximum(cm.luminance(img), 1e-7)
    enc = np.interp(np.log2(y), xs, ys).astype(np.float32)
    ratio = cm.decode(enc) / y
    out = img * ratio[..., None]
    sat = float(prof.get("sat", 1.0))
    hue_sat = prof.get("hue_sat") or {}
    if abs(sat - 1) > 1e-3 or hue_sat:
        lab = cm.p3_to_oklab(out)
        C = np.hypot(lab[..., 1], lab[..., 2])
        h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
        k = np.full_like(C, sat)
        if hue_sat:
            w = hue_weights(h)
            k = k * sum(w[n] * float(hue_sat.get(n, 1.0)) for n in HUE_CENTERS)
        lab[..., 1] *= k
        lab[..., 2] *= k
        out = cm.oklab_to_p3(lab)
    return out.astype(np.float32)


def _filmic(x: np.ndarray, exposure: float, contrast: float) -> np.ndarray:
    """Courbe « film » (ACES, approximation de Narkowicz) -> valeur encodée."""
    v = x * (2.0**exposure) * 0.6
    f = (v * (2.51 * v + 0.03)) / (v * (2.43 * v + 0.59) + 0.14)
    f = np.clip(f, 0, 1)
    enc = cm.encode(f)
    pivot = 0.46
    return np.clip(pivot + (enc - pivot) * contrast, 0, 1)


@lru_cache(maxsize=8)
def builtin(name: str) -> dict:
    # exposition de base calée sur les JPEG d'appareils (Canon R6, Sony A7 III) : ΔE moyen 3,4
    params = {
        "neutre": (2.6, 0.88, 1.00, {}),
        "standard": (2.75, 1.0, 1.10, {}),
        "vif": (2.75, 1.06, 1.25, {}),
        "portrait": (2.85, 0.94, 1.04, {"orange": 0.94, "rouge": 0.97}),
    }[name]
    exposure, contrast, sat, hue_sat = params
    xs = np.linspace(-12, 1.2, 40)
    ys = _filmic(2.0**xs, exposure, contrast)
    return {"name": name, "curve": [[float(a), float(b)] for a, b in zip(xs, ys)], "sat": sat, "hue_sat": hue_sat}


def resolve(name: str, fitted: dict | None) -> dict:
    if name == "auto":
        return fitted or builtin("standard")
    return builtin(name)


# --- calage sur le JPEG de l'appareil -----------------------------------------------

def _align(raw_small: np.ndarray, jpeg: np.ndarray) -> np.ndarray | None:
    """Oriente et redimensionne le JPEG intégré pour le superposer au RAW."""
    h, w = raw_small.shape[:2]
    best, best_err = None, np.inf
    g_raw = cm.encode(np.clip(cm.luminance(raw_small), 0, 1))
    g_raw = (g_raw - g_raw.mean()) / (g_raw.std() + 1e-6)
    for k in range(4):
        cand = np.rot90(jpeg, k)
        ch, cw = cand.shape[:2]
        if abs(cw / ch - w / h) > 0.04:
            continue
        cand = cv2.resize(np.ascontiguousarray(cand), (w, h), interpolation=cv2.INTER_AREA)
        g = cm.encode(np.clip(cm.luminance(cand), 0, 1))
        g = (g - g.mean()) / (g.std() + 1e-6)
        err = float(np.mean((g - g_raw) ** 2))
        if err < best_err:
            best, best_err = cand, err
    return best if best_err < 0.8 else None


def fit(raw_lin: np.ndarray, jpeg_lin: np.ndarray) -> dict | None:
    """Courbe de tons + saturation (globale et par teinte) qui imitent le JPEG de l'appareil."""
    small = cv2.resize(raw_lin, None, fx=320 / max(raw_lin.shape[:2]), fy=320 / max(raw_lin.shape[:2]),
                       interpolation=cv2.INTER_AREA)
    jp = _align(small, jpeg_lin)
    if jp is None:
        return None
    small = cv2.GaussianBlur(small, (0, 0), 1.2)
    jp = cv2.GaussianBlur(jp, (0, 0), 1.2)
    yr = np.maximum(cm.luminance(small), 1e-7).ravel()
    yj = cm.encode(np.clip(cm.luminance(jp), 0, 1)).ravel()
    xr = np.log2(yr)
    ok = (yj > 0.01) & (yj < 0.99) & (yr < HEADROOM * 0.98)
    if ok.sum() < 500:
        return None
    lo, hi = np.percentile(xr[ok], [0.5, 99.8])
    edges = np.linspace(lo, hi, 33)
    pts = []
    for a, b in zip(edges[:-1], edges[1:]):
        sel = ok & (xr >= a) & (xr < b)
        if sel.sum() >= 12:
            pts.append(((a + b) / 2, float(np.median(yj[sel]))))
    if len(pts) < 6:
        return None
    xs = np.array([p[0] for p in pts])
    ys = np.maximum.accumulate(np.array([p[1] for p in pts]))
    # prolongements : vers le noir et vers le blanc capteur
    top_x = max(float(np.log2(HEADROOM * 0.98)), xs[-1] + 0.3)
    curve = [[float(a), float(b)] for a, b in zip(xs, ys)] + [[top_x, max(float(ys[-1]), 0.995)]]
    prof = {"name": "auto", "curve": curve, "sat": 1.0, "hue_sat": {}}

    # saturation : rapport de chroma OKLab, global puis par plage de teinte
    mapped = apply_profile(small, prof)
    lm, lj = cm.p3_to_oklab(mapped), cm.p3_to_oklab(np.clip(jp, 0, 1))
    cmap = np.hypot(lm[..., 1], lm[..., 2]).ravel()
    cj = np.hypot(lj[..., 1], lj[..., 2]).ravel()
    hue = (np.degrees(np.arctan2(lm[..., 2], lm[..., 1])) % 360).ravel()
    good = (cmap > 0.025) & (cj > 0.01) & (lm[..., 0].ravel() > 0.15) & (lm[..., 0].ravel() < 0.95)
    if good.sum() > 200:
        sat = float(np.clip(np.median(cj[good] / cmap[good]), 0.7, 1.6))
        prof["sat"] = sat
        w = hue_weights(hue)
        hue_sat = {}
        for name in HUE_CENTERS:
            sel = good & (w[name] > 0.6)
            if sel.sum() > 60:
                hue_sat[name] = float(np.clip(np.median(cj[sel] / cmap[sel]) / sat, 0.75, 1.35))
        prof["hue_sat"] = hue_sat
    # écart au JPEG, avant (profil Standard) et après (profil Auto)
    ref = cm.p3_to_lab(np.clip(jp, 0, 1))
    prof["de_standard"] = float(np.mean(cm.delta_e2000(cm.p3_to_lab(np.clip(apply_profile(small, builtin("standard")), 0, 1)), ref)))
    prof["de_auto"] = float(np.mean(cm.delta_e2000(cm.p3_to_lab(np.clip(apply_profile(small, prof), 0, 1)), ref)))
    return prof
