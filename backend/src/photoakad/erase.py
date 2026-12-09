"""Effacement au pinceau : LaMa remplit la zone peinte à partir de ce qui l'entoure.

Les traits sont enregistrés dans les réglages (coordonnées normalisées dans l'original) : rien
n'est détruit, tout est rejouable. Chaque zone est traitée sur un recadrage carré ramené à 512 px,
puis recollée avec un bord adouci et le grain de la photo. Les résultats sont gardés en cache.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict

import cv2
import numpy as np

from . import colormath as cm
from . import models
from .settings import Erase

LAMA_SIZE = 512
_CACHE: OrderedDict = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 64


def active(s: Erase) -> bool:
    return bool(s.strokes)


def stroke_mask(s: Erase, h: int, w: int) -> np.ndarray:
    m = np.zeros((h, w), np.uint8)
    side = max(h, w)
    for st in s.strokes:
        r = max(1, int(round(st.radius * side)))
        pts = np.round(np.asarray(st.points, np.float32) * np.array([w, h], np.float32)).astype(np.int32)
        if len(pts) == 1:
            cv2.circle(m, tuple(int(v) for v in pts[0]), r, 255, -1, cv2.LINE_AA)
        else:
            cv2.polylines(m, [pts], False, 255, thickness=2 * r, lineType=cv2.LINE_AA)
            for p in (pts[0], pts[-1]):
                cv2.circle(m, tuple(int(v) for v in p), r, 255, -1, cv2.LINE_AA)
    return m.astype(np.float32) / 255.0


def _lama(crop_enc: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """crop_enc : (n, n, 3) encodé 0..1 ; mask : (n, n) 0/1. Renvoie l'image remplie, même taille."""
    n = crop_enc.shape[0]
    img = cv2.resize(crop_enc, (LAMA_SIZE, LAMA_SIZE), interpolation=cv2.INTER_AREA if n > LAMA_SIZE else cv2.INTER_CUBIC)
    m = cv2.resize(mask, (LAMA_SIZE, LAMA_SIZE), interpolation=cv2.INTER_LINEAR)
    m = (m > 0.01).astype(np.float32)
    feed = {"image": np.clip(img, 0, 1).transpose(2, 0, 1)[None].astype(np.float32), "mask": m[None, None]}
    with models.LOCKS["lama"]:
        out = models.lama().run(None, feed)[0][0].transpose(1, 2, 0) / 255.0
    return cv2.resize(out.astype(np.float32), (n, n), interpolation=cv2.INTER_CUBIC)


def apply_erase(img: np.ndarray, s: Erase, key: str | None = None) -> np.ndarray:
    """`img` : P3 linéaire, orientation de l'original. `key` : identifiant de la photo (cache)."""
    if not active(s):
        return img
    h, w = img.shape[:2]
    mask = stroke_mask(s, h, w)
    grow = max(2, int(0.004 * max(h, w)))
    hard = cv2.dilate((mask > 0.02).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1,) * 2))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(hard)
    out = img.copy()
    for i in range(1, n):
        x, y, bw, bh = stats[i, :4]
        side = int(max(bw, bh) * 2.4 + 48)
        side = min(side, max(h, w))
        cx, cy = x + bw / 2, y + bh / 2
        x0 = int(np.clip(cx - side / 2, 0, max(0, w - side)))
        y0 = int(np.clip(cy - side / 2, 0, max(0, h - side)))
        x1, y1 = min(w, x0 + side), min(h, y0 + side)
        comp = (labels[y0:y1, x0:x1] == i).astype(np.float32)
        region = out[y0:y1, x0:x1]
        digest = hashlib.sha1(comp.tobytes() + np.float32([h, w, x0, y0]).tobytes()).hexdigest()
        ck = (key, digest) if key else None
        with _CACHE_LOCK:
            filled = _CACHE.get(ck) if ck else None
            if filled is not None:
                _CACHE.move_to_end(ck)
        if filled is None:
            enc = cm.encode(np.clip(region, 0, 1)).astype(np.float32)
            ph, pw = enc.shape[:2]
            sq = max(ph, pw)
            pad_enc = cv2.copyMakeBorder(enc, 0, sq - ph, 0, sq - pw, cv2.BORDER_REFLECT)
            pad_m = cv2.copyMakeBorder(comp, 0, sq - ph, 0, sq - pw, cv2.BORDER_CONSTANT, value=0)
            filled = _lama(pad_enc, pad_m)[:ph, :pw]
            if ck:
                with _CACHE_LOCK:
                    _CACHE[ck] = filled
                    while len(_CACHE) > _CACHE_MAX:
                        _CACHE.popitem(last=False)
        enc = cm.encode(np.clip(region, 0, 1)).astype(np.float32)
        # grain : même bruit que la photo autour de la zone
        ring = cv2.dilate(comp, np.ones((9, 9), np.uint8), iterations=3) - comp
        hp = enc - cv2.GaussianBlur(enc, (0, 0), 1.2)
        sig = float(np.std(hp[ring > 0])) if (ring > 0).sum() > 30 else 0.0
        rng = np.random.default_rng(int(digest[:8], 16))
        noise = rng.standard_normal(enc.shape[:2]).astype(np.float32)[..., None] * sig
        soft = cv2.GaussianBlur(comp, (0, 0), max(1.0, grow * 0.6))
        soft = np.clip(np.maximum(soft, comp * 0.0) * 1.3, 0, 1)[..., None]
        new = enc + soft * (filled + noise - enc)
        out[y0:y1, x0:x1] = cm.decode(new)
    return out
