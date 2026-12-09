"""Fond par masque : nettoyer (plis, taches, poussières), luminosité, saturation, remplacement de couleur.

Masque : classe « fond » du segmenteur, affinée sur l'image (filtre guidé) pour suivre les cheveux.
Appliqué après les couleurs : la couleur choisie est celle qu'on obtient à l'export.
"""

from __future__ import annotations

import cv2
import numpy as np

from . import colormath as cm
from . import models
from .adjust import guided_filter
from .faces import Analysis
from .portrait import _hex, _mblur, fast_blur
from .settings import Background


def active(s: Background) -> bool:
    return not s.is_default()


def background_mask(img: np.ndarray, an: Analysis) -> np.ndarray:
    h, w = img.shape[:2]
    m = an.mask(models.BACKGROUND, h, w)
    guide = cm.encode(np.clip(cm.luminance(img), 0, 1)).astype(np.float32)
    r = max(2, int(0.006 * max(h, w)))
    m = guided_filter(guide, r, 4e-4, m)
    return np.clip((m - 0.08) / 0.84, 0, 1).astype(np.float32)


def apply_background(img: np.ndarray, an: Analysis | None, s: Background) -> np.ndarray:
    if an is None or an.seg is None or not active(s):
        return img
    h, w = img.shape[:2]
    M = background_mask(img, an)
    if M.max() < 0.05:
        return img
    side = max(h, w)
    e = cm.encode(np.clip(img, 0, 1)).astype(np.float32)
    hard = (M > 0.9).astype(np.float32) + 1e-4
    out = e
    if s.clean or s.replace:
        smooth = _mblur(e, hard, 0.02 * side)  # éclairage du fond, sans plis ni taches
        # garde-fou : on ne touche qu'à ce qui ressemble vraiment à l'ancien fond
        # (le segmenteur prend parfois un vêtement clair ou un bord de cheveux pour du fond)
        dist = np.abs(e - smooth).max(-1)
    if s.clean:
        a = s.clean / 100
        fine = e - fast_blur(e, 0.0012 * side)  # grain gardé
        cleaned = smooth + fine
        like = np.clip(1 - (dist - 0.04) / 0.10, 0, 1)  # plis et taches : oui ; cheveux, vêtements : non
        # près du sujet, l'ombre portée naturelle du fond est gardée (sinon : liseré clair)
        subj = (M < 0.5).astype(np.uint8)
        dt = cv2.distanceTransform(1 - subj, cv2.DIST_L2, 5)
        ramp = np.clip(dt / (0.03 * side), 0, 1)
        out = out + (a * M * like * ramp)[..., None] * (cleaned - out)
    if s.replace:
        # on change la couleur du fond par différence : les mèches et bords semi-transparents
        # prennent la nouvelle teinte (pas de halo clair), le grain du fond est gardé
        target = _hex(s.color).astype(np.float32)
        y_s = cm.luminance(cm.decode(smooth))
        # seules les ombres (plus sombres que le fond médian) sont gardées : la couleur choisie
        # est obtenue partout ailleurs, sans point chaud
        ref = float(np.median(y_s[M > 0.9])) if (M > 0.9).sum() > 100 else float(y_s.max())
        shade = np.clip(y_s / max(ref, 1e-4), 0, 1.0)
        shade = 1 + (s.shadows / 100) * (shade - 1)
        new_s = cm.encode(np.clip(cm.decode(target[None, None]) * shade[..., None], 0, 1))
        # près du fond, un pixel qui ressemble à l'ancien fond en contient (mèches, bords flous)
        k = max(3, int(0.08 * side)) | 1
        near = cv2.dilate((M > 0.5).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).astype(np.float32)
        near = fast_blur(near, 0.006 * side)
        # seulement autour des cheveux (mèches semi-transparentes), jamais sur un vêtement clair
        hz = np.clip(fast_blur((an.mask(models.HAIR, h, w) > 0.3).astype(np.float32), 0.01 * side) * 2, 0, 1)
        bgness = np.clip(1 - (dist - 0.015) / 0.05, 0, 1) * near * hz
        like = np.clip(1 - (dist - 0.05) / 0.25, 0, 1)  # bords mêlés : en partie ; vêtement clair : non
        reach = np.maximum(np.clip(fast_blur(M, 0.003 * side) * 1.25, 0, 1) * like, bgness)
        out = out + reach[..., None] * (new_s - smooth)
    if s.lum or s.sat:
        lab = cm.p3_to_oklab(cm.decode(np.clip(out, 0, None)))
        if s.lum:
            k = s.lum / 100
            L = lab[..., 0]
            lab[..., 0] = L + M * (k * 0.25 * (1 - L) if k > 0 else k * 0.25 * L)
        if s.sat:
            lab[..., 1:] *= (1 + M * s.sat / 100)[..., None]
        out = cm.encode(np.clip(cm.oklab_to_p3(lab), 0, None))
    return np.clip(cm.decode(out), 0, 1).astype(np.float32)
