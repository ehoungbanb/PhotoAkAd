"""Modules de couleur et de tonalité (Phase 2).

Tout se passe en Display P3 linéaire. Les rayons des filtres sont proportionnels
à la taille de l'image : l'aperçu réduit et l'export pleine résolution ont le
même rendu.
"""

from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np

from . import colormath as cm
from .settings import HUES, Color, Curves, Detail, Grading, Grain, Light, Tone, WhiteBalance

REF_SIZE = 2048.0  # taille de référence pour les rayons proportionnels


def _scale(img: np.ndarray) -> float:
    return max(img.shape[:2]) / REF_SIZE


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def guided_filter(guide: np.ndarray, radius: float, eps: float, src: np.ndarray | None = None) -> np.ndarray:
    """Filtre guidé (lissage qui respecte les contours), calculé en basse résolution."""
    src = guide if src is None else src
    h, w = guide.shape
    sub = max(1, int(radius / 4))
    if sub > 1:
        size = (max(1, w // sub), max(1, h // sub))
        g = cv2.resize(guide, size, interpolation=cv2.INTER_AREA)
        p = g if src is guide else cv2.resize(src, size, interpolation=cv2.INTER_AREA)
    else:
        g, p = guide, src
    r = max(1, int(round(radius / sub)))
    k = (2 * r + 1, 2 * r + 1)

    def box(x):
        return cv2.boxFilter(x, cv2.CV_32F, k, borderType=cv2.BORDER_REFLECT)

    mean_g, mean_p = box(g), box(p)
    var = box(g * g) - mean_g * mean_g
    cov = box(g * p) - mean_g * mean_p
    a = cov / (var + eps)
    b = mean_p - a * mean_g
    mean_a, mean_b = box(a), box(b)
    if sub > 1:
        mean_a = cv2.resize(mean_a, (w, h), interpolation=cv2.INTER_LINEAR)
        mean_b = cv2.resize(mean_b, (w, h), interpolation=cv2.INTER_LINEAR)
    return (mean_a * guide + mean_b).astype(np.float32)


# --- balance des blancs ----------------------------------------------------------

def _planck_xy(cct: float) -> tuple[float, float]:
    """Lieu de Planck (approximation de Kim et al., 1667–25000 K)."""
    t = min(max(cct, 1667.0), 25000.0)
    if t <= 4000:
        x = -0.2661239e9 / t**3 - 0.2343589e6 / t**2 + 0.8776956e3 / t + 0.179910
    else:
        x = -3.0258469e9 / t**3 + 2.1070379e6 / t**2 + 0.2226347e3 / t + 0.240390
    if t <= 2222:
        y = -1.1063814 * x**3 - 1.34811020 * x**2 + 2.18555832 * x - 0.20219683
    elif t <= 4000:
        y = -0.9549476 * x**3 - 1.37418593 * x**2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x**3 - 5.87338670 * x**2 + 3.75112997 * x - 0.37001483
    return x, y


def _xy_to_uv(x: float, y: float) -> tuple[float, float]:
    d = -2 * x + 12 * y + 3
    return 4 * x / d, 6 * y / d


def _uv_to_xyz(u: float, v: float) -> np.ndarray:
    d = 2 * u - 8 * v + 4
    x, y = 3 * u / d, 2 * v / d
    return np.array([x / y, 1.0, (1 - x - y) / y])


_MIRED_D65 = 1e6 / 6504.0
_BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])


@lru_cache(maxsize=512)
def wb_matrix(temperature: float, tint: float) -> np.ndarray:
    """Matrice P3 -> P3 : adaptation chromatique (Bradford) depuis un blanc supposé.

    + température = image plus chaude (on corrige une lumière supposée plus froide),
    + teinte = plus magenta. 0/0 = identité exacte.
    """
    u0, v0 = _xy_to_uv(*_planck_xy(6504.0))
    ud, vd = _xy_to_uv(0.31270, 0.32900)  # D65 (légèrement au-dessus du lieu de Planck)
    mired = _MIRED_D65 - temperature * 1.1
    u, v = _xy_to_uv(*_planck_xy(1e6 / max(mired, 30.0)))
    u, v = u + (ud - u0), v + (vd - v0) + tint / 100.0 * 0.018
    src, dst = _uv_to_xyz(u, v), _uv_to_xyz(ud, vd)
    s, d = _BRADFORD @ src, _BRADFORD @ dst
    m = np.linalg.inv(_BRADFORD) @ np.diag(d / s) @ _BRADFORD
    out = cm.XYZ_TO_P3 @ m @ cm.P3_TO_XYZ
    return out.astype(np.float32)


def apply_wb(img: np.ndarray, s: WhiteBalance) -> np.ndarray:
    if s.is_default():
        return img
    return cm.mat(img, wb_matrix(round(s.temperature, 2), round(s.tint, 2)))


# --- lumière ----------------------------------------------------------------------

def apply_exposure(img: np.ndarray, ev: float) -> np.ndarray:
    return img if not ev else (img * np.float32(2.0**ev)).astype(np.float32)


def apply_tone(img: np.ndarray, s: Light) -> np.ndarray:
    """Contraste, hautes lumières, ombres, blancs, noirs (sur la luminance, teintes conservées)."""
    if not (s.contrast or s.highlights or s.shadows or s.whites or s.blacks):
        return img
    y = np.maximum(cm.luminance(img), 1e-6)
    v = cm.encode(y)
    out_v = v
    if s.highlights or s.shadows:
        # couche de base lissée : on éclaircit / assombrit des zones, pas des pixels,
        # ce qui garde le micro-contraste (texture de peau, tissus).
        base = np.clip(guided_filter(np.clip(v, 0, 2), radius=24 * _scale(img), eps=0.02), 0, 2)
        dv = (s.shadows / 100.0) * 0.30 * (1 - smoothstep(0.05, 0.6, base)) * smoothstep(-0.05, 0.25, base + 0.05)
        dv = dv + (s.highlights / 100.0) * 0.30 * smoothstep(0.35, 1.0, base)
        gain = cm.decode(np.clip(base + dv, 0.0, None)) / np.maximum(cm.decode(base), 1e-6)
        out_v = cm.encode(y * gain)
    if s.blacks:
        out_v = out_v + (s.blacks / 100.0) * 0.10 * np.clip(1 - out_v, 0, 1) ** 4
    if s.whites:
        out_v = out_v + (s.whites / 100.0) * 0.12 * np.clip(out_v, 0, 1) ** 4
    if s.contrast:
        c = s.contrast / 100.0
        x = np.clip(out_v, 0, 1)
        pivot = 0.46
        # courbe en S autour du gris moyen, plus douce en contraste négatif
        lo = pivot * (x / pivot) ** (1 + 0.6 * c)
        hi = 1 - (1 - pivot) * ((1 - x) / (1 - pivot)) ** (1 + 0.6 * c)
        s_curve = np.where(x < pivot, lo, hi)
        out_v = np.where(out_v <= 1, s_curve, out_v)  # au-dessus de 1 (HDR) : inchangé
    ratio = cm.decode(np.maximum(out_v, 0)) / y
    return (img * ratio[..., None]).astype(np.float32)


# --- couleur (OKLab) ----------------------------------------------------------------

# Teinte OKLCh (degrés) au centre de chaque plage du TSL.
HUE_CENTERS = {
    "rouge": 25.0, "orange": 58.0, "jaune": 100.0, "vert": 142.0,
    "turquoise": 195.0, "bleu": 258.0, "violet": 295.0, "magenta": 335.0,
}


def hue_weights(h: np.ndarray) -> dict[str, np.ndarray]:
    """Poids de chaque plage de teinte (somme = 1, transitions douces)."""
    names = list(HUES)
    centers = [HUE_CENTERS[n] for n in names]
    weights = {n: np.zeros_like(h) for n in names}
    for i, n in enumerate(names):
        c0, c1 = centers[i], centers[(i + 1) % len(names)]
        span = (c1 - c0) % 360
        d = (h - c0) % 360
        inside = d < span
        t = np.where(inside, d / span, 0)
        w0 = 0.5 * (1 + np.cos(np.pi * t))
        weights[n] = weights[n] + np.where(inside, w0, 0)
        nxt = names[(i + 1) % len(names)]
        weights[nxt] = weights[nxt] + np.where(inside, 1 - w0, 0)
    return weights


def skin_weight(h: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Probabilité « teinte de peau » (OKLCh ~ 35–80°, chroma modérée)."""
    d = np.abs(((h - 57.0) + 180) % 360 - 180)
    return (1 - smoothstep(12, 30, d)) * (1 - smoothstep(0.10, 0.18, c)) * smoothstep(0.01, 0.03, c)


_HUE_BINS = 720


@lru_cache(maxsize=1)
def _hue_table() -> dict[str, np.ndarray]:
    h = np.arange(_HUE_BINS, dtype=np.float32) * (360.0 / _HUE_BINS)
    return hue_weights(h)


def _hue_lookup(h: np.ndarray, values: dict[str, float]) -> np.ndarray:
    """Somme pondérée des valeurs par plage de teinte (table précalculée)."""
    table = _hue_table()
    lut = np.zeros(_HUE_BINS, np.float32)
    for name, v in values.items():
        if v:
            lut += table[name] * np.float32(v)
    idx = (h * (_HUE_BINS / 360.0)).astype(np.int32) % _HUE_BINS
    return lut[idx]


def color_active(s: Color) -> bool:
    return bool(s.vibrance or s.saturation or any(v.hue or v.sat or v.lum for v in s.hsl.values()))


def grading_active(s: Grading) -> bool:
    return any(t.sat or t.lum for t in (s.shadows, s.midtones, s.highlights, s.global_))


def apply_color(img: np.ndarray, s: Color) -> np.ndarray:
    if not color_active(s):
        return img
    return cm.oklab_to_p3(color_lab(cm.p3_to_oklab(img), s))


def apply_color_grading(img: np.ndarray, color: Color, grading: Grading) -> np.ndarray:
    """Couleur puis étalonnage, en une seule conversion OKLab."""
    ca, ga = color_active(color), grading_active(grading)
    if not (ca or ga):
        return img
    lab = cm.p3_to_oklab(img)
    if ca:
        lab = color_lab(lab, color)
    if ga:
        lab = grading_lab(lab, grading)
    return cm.oklab_to_p3(lab)


def color_lab(lab: np.ndarray, s: Color) -> np.ndarray:
    hsl_active = any(v.hue or v.sat or v.lum for v in s.hsl.values())
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    C = np.hypot(a, b)
    h = np.degrees(np.arctan2(b, a)) % 360
    k = np.ones_like(C)  # facteur de chroma
    rot = None
    if hsl_active:
        gate = smoothstep(0.0, 0.04, C)  # les gris ne bougent pas
        if any(v.sat for v in s.hsl.values()):
            k *= np.maximum(1 + _hue_lookup(h, {n: v.sat / 100.0 for n, v in s.hsl.items()}) * gate, 0)
        if any(v.lum for v in s.hsl.values()):
            dl = _hue_lookup(h, {n: v.lum / 100.0 for n, v in s.hsl.items()})
            L = L * (1 + 0.22 * dl * gate * smoothstep(0.0, 0.12, C))
        if any(v.hue for v in s.hsl.values()):
            rot = np.radians(_hue_lookup(h, {n: v.hue / 100.0 * 30.0 for n, v in s.hsl.items()}) * gate)
    if s.vibrance:
        v = s.vibrance / 100.0
        protect = 1 - 0.6 * skin_weight(h, C * k)
        room = (1 - np.clip(C * k / 0.30, 0, 1)) ** 2
        k *= np.maximum(1 + v * room * protect, 0)
    if s.saturation:
        k *= max(1 + s.saturation / 100.0, 0)
    a2, b2 = a * k, b * k
    if rot is not None:
        cr, sr = np.cos(rot), np.sin(rot)
        a2, b2 = a2 * cr - b2 * sr, a2 * sr + b2 * cr
    return np.stack([L, a2, b2], axis=-1).astype(np.float32)


# --- courbes ---------------------------------------------------------------------------

def monotone_curve(points: list[tuple[float, float]], n: int = 1024) -> np.ndarray:
    """Interpolation cubique monotone (Fritsch–Carlson) : jamais d'inversion de tons."""
    pts = np.array(points, np.float64)
    x, y = pts[:, 0], pts[:, 1]
    xs = np.linspace(0, 1, n)
    if len(x) == 2:
        return np.interp(xs, x, y).astype(np.float32)
    d = np.diff(y) / np.maximum(np.diff(x), 1e-9)
    m = np.empty_like(y)
    m[0], m[-1] = d[0], d[-1]
    m[1:-1] = np.where(d[:-1] * d[1:] <= 0, 0, (d[:-1] + d[1:]) / 2)
    for i in range(len(d)):
        if d[i] == 0:
            m[i] = m[i + 1] = 0
            continue
        al, be = m[i] / d[i], m[i + 1] / d[i]
        r = al * al + be * be
        if r > 9:
            t = 3 / math.sqrt(r)
            m[i], m[i + 1] = t * al * d[i], t * be * d[i]
    idx = np.clip(np.searchsorted(x, xs, side="right") - 1, 0, len(x) - 2)
    hseg = x[idx + 1] - x[idx]
    t = (xs - x[idx]) / np.maximum(hseg, 1e-9)
    h00, h10 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t
    h01, h11 = -2 * t**3 + 3 * t**2, t**3 - t**2
    out = h00 * y[idx] + h10 * hseg * m[idx] + h01 * y[idx + 1] + h11 * hseg * m[idx + 1]
    out = np.where(xs < x[0], y[0], np.where(xs > x[-1], y[-1], out))
    # jamais d'inversion de tons : la courbe ne redescend pas (rendu naturel)
    return np.maximum.accumulate(np.clip(out, 0, 1)).astype(np.float32)


def _is_identity(pts) -> bool:
    return [tuple(p) for p in pts] == [(0.0, 0.0), (1.0, 1.0)]


def apply_curves(img: np.ndarray, s: Curves) -> np.ndarray:
    chans = [s.r, s.g, s.b]
    if _is_identity(s.rgb) and all(_is_identity(c) for c in chans):
        return img
    n = 4096
    xs = np.linspace(0, 1, n, dtype=np.float32)
    master = np.interp(xs, np.linspace(0, 1, 1024), monotone_curve(s.rgb)).astype(np.float32)
    v = cm.encode(img)
    out = np.empty_like(v)
    for i, pts in enumerate(chans):
        lut = master if _is_identity(pts) else np.interp(master, np.linspace(0, 1, 1024), monotone_curve(pts)).astype(np.float32)
        ch = v[..., i]
        idx = np.clip(ch * (n - 1) + 0.5, 0, n - 1).astype(np.int32)
        res = lut[idx]
        over = ch > 1
        if over.any():  # HDR : courbe prolongée
            res[over] = ch[over] - 1 + lut[-1]
        out[..., i] = res
    return cm.decode(out)


# --- étalonnage -------------------------------------------------------------------------

@lru_cache(maxsize=720)
def _wheel_to_ok(hue_deg: float) -> float:
    """Angle de la roue chromatique (0 rouge, 120 vert, 240 bleu) -> angle OKLab."""
    import colorsys

    r, g, b = colorsys.hsv_to_rgb((hue_deg % 360) / 360.0, 1.0, 1.0)
    lin = cm.mat(cm.decode(np.array([[r, g, b]], np.float32)), cm.SRGB_TO_P3)
    lab = cm.p3_to_oklab(lin)[0]
    return math.atan2(float(lab[2]), float(lab[1]))


def _tone_offset(t: Tone) -> tuple[float, float, float]:
    ang = _wheel_to_ok(round(t.hue))
    k = t.sat / 100.0 * 0.06
    return k * math.cos(ang), k * math.sin(ang), t.lum / 100.0 * 0.12


def apply_grading(img: np.ndarray, s: Grading) -> np.ndarray:
    if not grading_active(s):
        return img
    return cm.oklab_to_p3(grading_lab(cm.p3_to_oklab(img), s))


def grading_lab(lab: np.ndarray, s: Grading) -> np.ndarray:
    lab = lab.copy()
    L = np.clip(lab[..., 0], 0, 1.2)
    pivot = 0.55 + s.balance / 100.0 * 0.2
    width = 0.15 + s.blending / 100.0 * 0.35
    ws = 1 - smoothstep(pivot - width, pivot + width * 0.6, L)
    wh = smoothstep(pivot - width * 0.6, pivot + width, L)
    wm = np.exp(-(((L - pivot) / (width * 1.2)) ** 2))
    for t, w in ((s.shadows, ws), (s.midtones, wm), (s.highlights, wh), (s.global_, None)):
        if not (t.sat or t.lum):
            continue
        da, db, dl = _tone_offset(t)
        ww = 1.0 if w is None else w
        lab[..., 1] += da * ww
        lab[..., 2] += db * ww
        lab[..., 0] += dl * ww * (1 - 0.5 * np.clip(L, 0, 1))  # sans « délaver » le blanc
    return lab.astype(np.float32)


# --- détail ---------------------------------------------------------------------------------

def apply_noise_reduction(img: np.ndarray, s: Detail) -> np.ndarray:
    if not (s.noise or s.color_noise):
        return img
    sc = _scale(img)
    lab = cm.p3_to_oklab(img)
    if s.noise:
        L = lab[..., 0]
        k = s.noise / 100.0
        smooth = guided_filter(L, radius=max(1.0, 2.5 * sc), eps=(0.002 + 0.02 * k) ** 2)
        lab[..., 0] = L + (smooth - L) * min(1.0, 0.4 + 0.6 * k)
    if s.color_noise:
        k = s.color_noise / 100.0
        sigma = max(0.5, (1.0 + 5.0 * k) * sc)
        for i in (1, 2):
            blurred = cv2.GaussianBlur(lab[..., i], (0, 0), sigma)
            lab[..., i] = lab[..., i] + (blurred - lab[..., i]) * min(1.0, 0.3 + 0.7 * k)
    return cm.oklab_to_p3(lab)


def apply_sharpen(img: np.ndarray, s: Detail) -> np.ndarray:
    if not s.sharpen:
        return img
    sc = _scale(img)
    y = np.maximum(cm.luminance(img), 0)
    v = cm.encode(y)
    sigma = max(0.4, s.radius * 0.8 * sc)
    blur = cv2.GaussianBlur(v, (0, 0), sigma)
    detail = v - blur
    amount = s.sharpen / 100.0 * 1.2
    if s.masking:
        gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3) / max(sc, 1e-3)
        gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3) / max(sc, 1e-3)
        edge = np.hypot(gx, gy)
        th = s.masking / 100.0 * 0.25
        mask = smoothstep(th * 0.5, th * 1.5 + 1e-3, edge)
        detail = detail * mask
    v2 = v + amount * np.clip(detail, -0.25, 0.25)
    ratio = cm.decode(np.maximum(v2, 0)) / np.maximum(y, 1e-6)
    return (img * ratio[..., None]).astype(np.float32)


# --- grain ----------------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _grain_field(h: int, w: int, size: float, roughness: float, seed: int) -> np.ndarray:
    """Grain défini à l'échelle de l'image : même aspect à l'aperçu et à l'export.

    Quand un grain est plus petit qu'un pixel (petit aperçu), son amplitude est
    réduite comme le ferait la moyenne des pixels de l'export pleine résolution.
    """
    sc = max(h, w) / REF_SIZE
    cell = (0.6 + 2.4 * size / 100.0) * sc  # taille du grain en pixels
    rng = np.random.default_rng(seed)
    rough = roughness / 100.0
    noise = np.zeros((h, w), np.float32)
    for c, weight in ((cell, 1 - 0.5 * rough), (cell * 3, 0.5 * rough)):
        grid = max(c, 1.0)
        gh, gw = max(2, round(h / grid)), max(2, round(w / grid))
        octave = rng.standard_normal((gh, gw), dtype=np.float32)
        if (gh, gw) != (h, w):
            octave = cv2.resize(octave, (w, h), interpolation=cv2.INTER_CUBIC)
            octave /= max(float(octave.std()), 1e-6)
        noise += octave * np.float32(weight * min(c, 1.0))
    noise.flags.writeable = False
    return noise


def apply_grain(img: np.ndarray, s: Grain, seed: int = 20261208) -> np.ndarray:
    if not s.amount:
        return img
    h, w = img.shape[:2]
    noise = _grain_field(h, w, round(s.size, 1), round(s.roughness, 1), seed)
    y = np.maximum(cm.luminance(img), 1e-6)
    v = cm.encode(y)
    mid = 4 * np.clip(v, 0, 1) * (1 - np.clip(v, 0, 1))
    v2 = v + (s.amount / 100.0) * 0.06 * noise * (0.35 + 0.65 * mid)
    ratio = cm.decode(np.maximum(v2, 0)) / y
    return (img * ratio[..., None]).astype(np.float32)
