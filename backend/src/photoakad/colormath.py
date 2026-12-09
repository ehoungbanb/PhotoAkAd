"""Espaces de couleur.

Espace de travail : Display P3 *linéaire* (primaires P3, blanc D65), float32.
C'est l'espace natif des photos d'iPhone : aucune couleur saturée n'est écrêtée.
1.0 = blanc de référence SDR ; les valeurs > 1 (HDR, hautes lumières RAW) sont permises.

Les réglages de couleur sélectifs (TSL, vibrance, étalonnage) travaillent en OKLab,
un espace perceptif : déplacer une teinte ne change ni sa luminosité ni ses voisines.
"""

from __future__ import annotations

import struct
from datetime import datetime, timezone
from functools import lru_cache

import cv2
import numpy as np

# --- matrices (linéaire, D65) ------------------------------------------------

SRGB_TO_XYZ = np.array(
    [[0.4124564, 0.3575761, 0.1804375],
     [0.2126729, 0.7151522, 0.0721750],
     [0.0193339, 0.1191920, 0.9503041]], dtype=np.float64)
P3_TO_XYZ = np.array(
    [[0.4865709, 0.2656677, 0.1982173],
     [0.2289746, 0.6917385, 0.0792869],
     [0.0000000, 0.0451134, 1.0439444]], dtype=np.float64)
XYZ_TO_P3 = np.linalg.inv(P3_TO_XYZ)
SRGB_TO_P3 = (XYZ_TO_P3 @ SRGB_TO_XYZ).astype(np.float32)
P3_TO_SRGB = (np.linalg.inv(SRGB_TO_XYZ) @ P3_TO_XYZ).astype(np.float32)

LUMA_P3 = P3_TO_XYZ[1].astype(np.float32)  # luminance Y d'un pixel P3 linéaire
D65 = np.array([0.95047, 1.0, 1.08883])

_OK_M1 = np.array(
    [[0.4122214708, 0.5363325363, 0.0514459929],
     [0.2119034982, 0.6806995451, 0.1073969566],
     [0.0883024619, 0.2817188376, 0.6299787005]])
_OK_M2 = np.array(
    [[0.2104542553, 0.7936177850, -0.0040720468],
     [1.9779984951, -2.4285922050, 0.4505937099],
     [0.0259040371, 0.7827717662, -0.8086757660]])
_P3_TO_LMS = (_OK_M1 @ P3_TO_SRGB.astype(np.float64)).astype(np.float32)
_LMS_TO_P3 = np.linalg.inv(_OK_M1 @ P3_TO_SRGB.astype(np.float64)).astype(np.float32)
_OK_M2f = _OK_M2.astype(np.float32)
_OK_M2_INV = np.linalg.inv(_OK_M2).astype(np.float32)


def mat(img: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Applique une matrice 3×3 à chaque pixel."""
    return (img.reshape(-1, 3) @ np.asarray(m, np.float32).T).reshape(img.shape).astype(np.float32, copy=False)


def luminance(img: np.ndarray) -> np.ndarray:
    return (img @ LUMA_P3).astype(np.float32, copy=False)


# --- courbe de transfert sRGB (identique pour Display P3) ----------------------

def _pow(a: np.ndarray, p: float) -> np.ndarray:
    flat = np.ascontiguousarray(a, np.float32).reshape(-1, 1)
    return cv2.pow(flat, p).reshape(np.shape(a))


def encode(x: np.ndarray) -> np.ndarray:
    """Linéaire -> encodé (courbe sRGB), étendue symétriquement aux valeurs < 0 et > 1."""
    x = np.asarray(x, np.float32)
    sign = None
    if (x < 0).any():
        sign, x = np.sign(x), np.abs(x)
    y = _pow(x, 1 / 2.4)
    y *= 1.055
    y -= 0.055
    low = x <= 0.0031308
    y[low] = x[low] * 12.92
    return y * sign if sign is not None else y


def decode(x: np.ndarray) -> np.ndarray:
    """Encodé (courbe sRGB) -> linéaire, étendue aux valeurs hors 0..1."""
    x = np.asarray(x, np.float32)
    sign = None
    if (x < 0).any():
        sign, x = np.sign(x), np.abs(x)
    y = _pow((x + 0.055) * np.float32(1 / 1.055), 2.4)
    low = x <= 0.04045
    y[low] = x[low] / 12.92
    return y * sign if sign is not None else y


# --- OKLab ----------------------------------------------------------------------

def p3_to_oklab(img: np.ndarray) -> np.ndarray:
    lms = mat(img, _P3_TO_LMS)
    lms = np.cbrt(lms) if (lms < 0).any() else _pow(lms, 1 / 3)
    return mat(lms, _OK_M2f)


def oklab_to_p3(lab: np.ndarray) -> np.ndarray:
    lms = mat(lab, _OK_M2_INV)
    return mat(lms * lms * lms, _LMS_TO_P3)


# --- CIE Lab et ΔE2000 (mesures) --------------------------------------------------

def p3_to_lab(img: np.ndarray) -> np.ndarray:
    xyz = (np.asarray(img, np.float64).reshape(-1, 3) @ P3_TO_XYZ.T) / D65
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    lab = np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], 1)
    return lab.reshape(np.shape(img))


def lab_to_p3(lab: np.ndarray) -> np.ndarray:
    shape = np.shape(lab)
    flat = np.asarray(lab, np.float64).reshape(-1, 3)
    fy = (flat[:, 0] + 16) / 116
    f = np.stack([fy + flat[:, 1] / 500, fy, fy - flat[:, 2] / 200], 1)
    xyz = np.where(f > 6 / 29, f ** 3, 3 * (6 / 29) ** 2 * (f - 4 / 29)) * D65
    return (xyz @ XYZ_TO_P3.T).reshape(shape)


def delta_e2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    L1, a1, b1 = np.moveaxis(np.asarray(lab1, np.float64), -1, 0)
    L2, a2, b2 = np.moveaxis(np.asarray(lab2, np.float64), -1, 0)
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(C1p * C2p == 0, 0, dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh) / 2)
    Lm, Cmp = (L1 + L2) / 2, (C1p + C2p) / 2
    hs = h1p + h2p
    hm = np.where(np.abs(h1p - h2p) > 180, np.where(hs < 360, hs + 360, hs - 360), hs) / 2
    hm = np.where(C1p * C2p == 0, hs, hm)
    T = (1 - 0.17 * np.cos(np.radians(hm - 30)) + 0.24 * np.cos(np.radians(2 * hm))
         + 0.32 * np.cos(np.radians(3 * hm + 6)) - 0.20 * np.cos(np.radians(4 * hm - 63)))
    Sl = 1 + 0.015 * (Lm - 50) ** 2 / np.sqrt(20 + (Lm - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cmp, 1 + 0.015 * Cmp * T
    Rt = -2 * np.sqrt(Cmp ** 7 / (Cmp ** 7 + 25 ** 7)) * np.sin(np.radians(60 * np.exp(-(((hm - 275) / 25) ** 2))))
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


# --- gamme : ramène les couleurs hors 0..1 sans casser la teinte --------------------

def fit_gamut(img: np.ndarray, ceiling: float = 1.0) -> np.ndarray:
    """Ramène dans [0, ceiling] les pixels hors gamme en réduisant leur chroma OKLab,
    à luminosité et teinte constantes (pas de virage de teinte, pas d'écrêtage brutal)."""
    img = np.asarray(img, np.float32)
    flat = img.reshape(-1, 3)
    bad = (flat.max(axis=1) > ceiling) | (flat.min(axis=1) < 0)
    if not bad.any():
        return img
    out = flat.copy()
    lab = p3_to_oklab(flat[bad].reshape(-1, 1, 3)).reshape(-1, 3)
    white_l = float(np.cbrt(ceiling))
    lab[:, 0] = np.clip(lab[:, 0], 0.0, white_l)
    lo, hi = np.zeros(len(lab), np.float32), np.ones(len(lab), np.float32)
    for _ in range(12):  # dichotomie sur le facteur de chroma
        k = (lo + hi) / 2
        test = oklab_to_p3(np.stack([lab[:, 0], lab[:, 1] * k, lab[:, 2] * k], 1).reshape(-1, 1, 3)).reshape(-1, 3)
        inside = (test.max(axis=1) <= ceiling + 1e-4) & (test.min(axis=1) >= -1e-4)
        lo, hi = np.where(inside, k, lo), np.where(inside, hi, k)
    res = oklab_to_p3(np.stack([lab[:, 0], lab[:, 1] * lo, lab[:, 2] * lo], 1).reshape(-1, 1, 3)).reshape(-1, 3)
    out[bad] = np.clip(res, 0.0, ceiling)
    return out.reshape(img.shape)


# --- profil ICC Display P3 (écrit par nous, libre de droits) -------------------------

_D50 = np.array([0.9642, 1.0, 0.8249])
_BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])


def _chad(src_white: np.ndarray, dst_white: np.ndarray) -> np.ndarray:
    s, d = _BRADFORD @ src_white, _BRADFORD @ dst_white
    return np.linalg.inv(_BRADFORD) @ np.diag(d / s) @ _BRADFORD


def _s15(v: float) -> bytes:
    return struct.pack(">i", int(round(v * 65536)))


def _xyz_tag(v) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(_s15(x) for x in v)


def _desc_tag(text: str) -> bytes:
    a = text.encode("ascii") + b"\0"
    return b"desc\0\0\0\0" + struct.pack(">I", len(a)) + a + b"\0" * 8 + b"\0\0\0" + b"\0" * 67


def _pad(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


@lru_cache(maxsize=4)
def icc_profile(space: str = "p3") -> bytes:
    """Profil ICC v2 « Display P3 » ou « sRGB » (primaires + courbe sRGB)."""
    to_xyz = P3_TO_XYZ if space == "p3" else SRGB_TO_XYZ
    name = "Display P3 (PhotoAKAD)" if space == "p3" else "sRGB IEC61966-2.1 (PhotoAKAD)"
    d65 = to_xyz.sum(axis=1)
    chad = _chad(d65, _D50)
    cols = chad @ to_xyz  # primaires adaptées à D50
    xs = np.linspace(0, 1, 1024)
    curve = np.where(xs <= 0.04045, xs / 12.92, ((xs + 0.055) / 1.055) ** 2.4)
    trc = b"curv\0\0\0\0" + struct.pack(">I", 1024) + np.round(curve * 65535).astype(">u2").tobytes()
    tags = [
        (b"desc", _desc_tag(name)),
        (b"cprt", b"text\0\0\0\0" + b"No copyright, use freely\0"),
        (b"wtpt", _xyz_tag(_D50)),
        (b"chad", b"sf32\0\0\0\0" + b"".join(_s15(x) for x in chad.flatten())),
        (b"rXYZ", _xyz_tag(cols[:, 0])),
        (b"gXYZ", _xyz_tag(cols[:, 1])),
        (b"bXYZ", _xyz_tag(cols[:, 2])),
        (b"rTRC", trc), (b"gTRC", trc), (b"bTRC", trc),
    ]
    table_size = 4 + 12 * len(tags)
    offset = 128 + table_size
    entries, blobs, shared = [], [], {}
    for sig, data in tags:
        if data in shared:  # les trois courbes partagent les mêmes données
            entries.append((sig, shared[data], len(data)))
            continue
        shared[data] = offset
        entries.append((sig, offset, len(data)))
        blobs.append(_pad(data))
        offset += len(_pad(data))
    body = struct.pack(">I", len(tags)) + b"".join(struct.pack(">4sII", s, o, n) for s, o, n in entries)
    body += b"".join(blobs)
    size = 128 + len(body)
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    header = (
        struct.pack(">I", size) + b"lcms" + struct.pack(">I", 0x02100000) + b"mntrRGB XYZ "
        + struct.pack(">6H", now.year, now.month, now.day, 0, 0, 0) + b"acspAPPL"
        + struct.pack(">I", 0) + b"\0\0\0\0" + b"\0\0\0\0" + b"\0" * 8 + struct.pack(">I", 0)
        + b"".join(_s15(x) for x in _D50) + b"PAKD" + b"\0" * 16 + b"\0" * 28
    )
    assert len(header) == 128
    return header + body
