"""Cheveux : mèches rebelles, lissage directionnel, brillance, reflets gris d'une perruque.

Masque des cheveux : segmenteur MediaPipe, affiné sur l'image (filtre guidé).
Les tailles suivent la largeur des visages de la photo.
"""

from __future__ import annotations

import cv2
import numpy as np

from . import colormath as cm
from . import models
from .adjust import guided_filter
from .faces import BROW_L, BROW_R, FACE_OVAL, Analysis
from .portrait import _mblur, fast_blur
from .settings import Hair


def active(s: Hair) -> bool:
    return bool(s.flyaways or s.smooth or s.shine or s.grey)


def _scale(an: Analysis, h: int, w: int) -> float:
    if an.faces:
        return float(np.median([f.width(w, h) for f in an.faces]))
    return 0.12 * max(h, w)


def face_guard(an: Analysis, h: int, w: int) -> np.ndarray:
    """Le visage sous le haut des sourcils n'est jamais traité comme des cheveux
    (sourcils clairs, fard blanc, reflets de la peau peuvent tromper le segmenteur)."""
    g = np.zeros((h, w), np.float32)
    for f in an.faces:
        p = f.px(w, h)
        fw = f.width(w, h)
        top = float(min(p[BROW_R][:, 1].min(), p[BROW_L][:, 1].min()) - 0.04 * fw)
        m = np.zeros((h, w), np.uint8)
        cv2.fillPoly(m, [np.round(p[FACE_OVAL]).astype(np.int32)], 1)
        m[: max(0, int(top))] = 0
        g = np.maximum(g, fast_blur(m.astype(np.float32), 0.02 * fw))
    return g


def hair_mask(img: np.ndarray, an: Analysis) -> np.ndarray:
    h, w = img.shape[:2]
    m = an.mask(models.HAIR, h, w) * (1 - face_guard(an, h, w))
    guide = cm.encode(np.clip(cm.luminance(img), 0, 1)).astype(np.float32)
    r = max(2, int(0.004 * max(h, w)))
    return np.clip(guided_filter(guide, r, 1e-3, m), 0, 1).astype(np.float32)


def _box(mask: np.ndarray, pad: int) -> tuple[slice, slice] | None:
    ys, xs = np.nonzero(mask > 0.1)
    if not len(ys):
        return None
    h, w = mask.shape
    return (slice(max(0, ys.min() - pad), min(h, ys.max() + pad + 1)),
            slice(max(0, xs.min() - pad), min(w, xs.max() + pad + 1)))


def _directional(e: np.ndarray, y: np.ndarray, s: float) -> np.ndarray:
    """Moyenne le long des mèches (perpendiculairement au gradient)."""
    gx = cv2.Sobel(y, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(y, cv2.CV_32F, 0, 1, ksize=3)
    sig = 0.012 * s
    jxx, jyy, jxy = fast_blur(gx * gx, sig), fast_blur(gy * gy, sig), fast_blur(gx * gy, sig)
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + np.pi / 2  # direction des mèches
    dx, dy = np.cos(theta).astype(np.float32), np.sin(theta).astype(np.float32)
    h, w = y.shape
    gxs, gys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    step = max(1.0, 0.005 * s)
    acc = e.copy()
    n = 1
    for k in (-4, -3, -2, -1, 1, 2, 3, 4):
        acc += cv2.remap(e, gxs + dx * k * step, gys + dy * k * step, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        n += 1
    return acc / n


def apply_hair(img: np.ndarray, an: Analysis | None, s: Hair) -> np.ndarray:
    if an is None or an.seg is None or not active(s):
        return img
    h, w = img.shape[:2]
    S = _scale(an, h, w)
    full = hair_mask(img, an)
    box = _box(full, int(0.15 * S))
    if box is None:
        return img
    out = img.copy()
    region = out[box]
    H = full[box]
    e = cm.encode(np.maximum(region, 0)).astype(np.float32)
    hard = (H > 0.5).astype(np.float32) + 1e-3
    r = e

    if s.grey or s.shine:
        lab = cm.p3_to_oklab(cm.decode(np.clip(r, 0, None)))
        L = lab[..., 0]
        C = np.hypot(lab[..., 1], lab[..., 2])
        sel = H > 0.6
        if sel.sum() > 50:
            c_med = float(np.median(C[sel]))
            ab_med = np.median(lab[..., 1:][sel], axis=0)
            if s.grey:
                not_bg = 1 - np.clip(an.mask(models.BACKGROUND, h, w)[box] * 2, 0, 1)  # le fond clair n'est pas un reflet
                # teinte de référence : la partie sombre des cheveux autour (pas les reflets eux-mêmes)
                l_med = float(np.median(L[sel]))
                dark = hard * (L <= l_med)
                ref = _mblur(L, dark + 1e-4, 0.03 * S)
                wl = np.clip((L - ref) / 0.10, 0, 1)
                wc = np.clip(1 - C / (c_med + 0.02), 0, 1) ** 1.5
                a = np.clip((s.grey / 100) * 1.15 * wl * wc, 0, 1) * H * not_bg
                L = L - a * (L - ref)
                lab[..., 1:] += (a * 0.7)[..., None] * (ab_med - lab[..., 1:])
            if s.shine:
                local = _mblur(L, hard, 0.01 * S)
                L = L + (s.shine / 100) * 0.7 * H * (L - local)
            lab[..., 0] = L
            r = r + (cm.encode(np.clip(cm.oklab_to_p3(lab), 0, None)) - r)

    if s.smooth:
        y = cm.luminance(r).astype(np.float32)
        sm = _directional(r, y, S)
        r = r + ((s.smooth / 100) * 0.65 * H)[..., None] * (sm - r)

    if s.flyaways:
        # silhouette pleine des cheveux (sans les mèches fines), puis bande autour où l'on cherche les mèches
        hb = (H > 0.5).astype(np.uint8)
        k = max(3, int(0.07 * S)) | 1
        core = cv2.morphologyEx(hb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        kd = max(3, int(0.012 * S)) | 1
        core_d = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kd, kd))).astype(np.float32)
        kb = max(3, int(0.12 * S)) | 1
        band = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kb, kb))).astype(np.float32) * (1 - core_d)
        seg = an.seg
        bg = an.mask(models.BACKGROUND, h, w)[box]
        other = np.clip(an.mask((models.BODY_SKIN, models.FACE_SKIN, models.CLOTHES, models.OTHERS), h, w)[box] * 2, 0, 1)
        clean_bg = (bg > 0.6).astype(np.float32) * (1 - band) + 1e-4
        fill = _mblur(r, clean_bg, 0.03 * S)
        diff = np.abs(cm.luminance(r) - cm.luminance(fill)) + 0.5 * np.abs(r - fill).max(-1)
        strands = band * np.clip((diff - 0.012) / 0.025, 0, 1) * (1 - fast_blur(other, 0.01 * S))
        # seulement les mèches fines : une masse de cheveux survit à une ouverture, une mèche non
        cand = (strands > 0.3).astype(np.uint8)
        kt = max(3, int(0.012 * S)) | 1
        thick = cv2.morphologyEx(cand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kt, kt)))
        thick = cv2.dilate(thick, np.ones((3, 3), np.uint8), iterations=2).astype(np.float32)
        strands = strands * (1 - thick)
        strands = fast_blur(strands, 0.002 * S)
        strands = np.clip(strands * (0.5 + s.flyaways / 100), 0, 1)
        del seg
        # grain du fond remis par-dessus (le remplissage seul serait trop lisse)
        hp = r - fast_blur(r, 1.2)
        sel_bg = bg > 0.8
        sigma_n = float(np.std(hp[sel_bg])) if sel_bg.sum() > 100 else 0.0
        noise = np.random.default_rng(7).standard_normal(r.shape[:2]).astype(np.float32)[..., None] * sigma_n
        r = r + (strands * min(1.0, s.flyaways / 60))[..., None] * (fill + noise - r)

    out[box] = cm.decode(r)
    return out
