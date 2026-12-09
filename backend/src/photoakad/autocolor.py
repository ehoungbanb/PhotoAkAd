"""Balance des blancs automatique, pipette et cohérence d'un lot.

Tout est exprimé en curseurs ordinaires (température, teinte, exposition,
blancs) : le résultat reste modifiable à la main.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from . import adjust
from . import colormath as cm
from .settings import EditSettings

WORK_SIZE = 256  # taille des calculs de mesure (rapide, et suffisant pour une moyenne)


def _clamp(v: float, lo: float = -100.0, hi: float = 100.0) -> float:
    return float(min(max(v, lo), hi))


def small(img: np.ndarray, size: int = WORK_SIZE) -> np.ndarray:
    h, w = img.shape[:2]
    s = size / max(h, w)
    if s >= 1:
        return img
    return cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)


# --- neutralité d'une couleur ------------------------------------------------------

def _ab(rgb: np.ndarray, t: float, g: float) -> np.ndarray:
    out = adjust.wb_matrix(round(t, 3), round(g, 3)) @ rgb
    lab = cm.p3_to_oklab(out.reshape(1, 1, 3).astype(np.float32))[0, 0]
    return np.array([lab[1], lab[2]], np.float64)


def neutral_wb(rgb: np.ndarray, start: tuple[float, float] = (0.0, 0.0)) -> tuple[float, float]:
    """Température et teinte qui rendent la couleur `rgb` (P3 linéaire) neutre."""
    rgb = np.asarray(rgb, np.float32).reshape(3)
    if float(rgb @ cm.LUMA_P3) <= 1e-5:
        return start
    rgb = rgb / float(rgb @ cm.LUMA_P3)
    p = np.array(start, np.float64)
    for _ in range(12):
        f = _ab(rgb, *p)
        if np.abs(f).max() < 2e-4:
            break
        jac = np.empty((2, 2))
        for j, step in enumerate((2.0, 2.0)):
            q = p.copy()
            q[j] += step
            jac[:, j] = (_ab(rgb, *q) - f) / step
        try:
            delta = np.linalg.solve(jac, -f)
        except np.linalg.LinAlgError:
            break
        p = np.clip(p + np.clip(delta, -40, 40), -100, 100)
    return round(float(p[0]), 1), round(float(p[1]), 1)


def auto_wb(img: np.ndarray) -> tuple[float, float]:
    """Estimation du blanc : zones claires non saturées (fond, blancs) + monde gris."""
    im = small(img)
    px = im.reshape(-1, 3)
    y = px @ cm.LUMA_P3
    ok = (px.max(axis=1) < 0.97) & (y > 0.02)
    if ok.sum() < 50:
        return 0.0, 0.0
    px, y = px[ok], y[ok]
    top = px[y >= np.percentile(y, 90)]
    lab = cm.p3_to_oklab(top.reshape(1, -1, 3))[0]
    # les plus neutres parmi les plus claires (évite une peau ou un mur coloré)
    c = np.hypot(lab[:, 1], lab[:, 2])
    bright = top[c <= np.percentile(c, 50)]
    est1 = bright.mean(axis=0) / max(float(bright.mean(axis=0) @ cm.LUMA_P3), 1e-6)
    est2 = px.mean(axis=0) / max(float(px.mean(axis=0) @ cm.LUMA_P3), 1e-6)
    return neutral_wb(0.75 * est1 + 0.25 * est2)


def sample(img: np.ndarray, x: float, y: float, radius: float = 0.006) -> np.ndarray:
    """Couleur moyenne autour du point (x, y) normalisé."""
    h, w = img.shape[:2]
    r = max(1, int(radius * max(h, w)))
    cx, cy = int(min(max(x, 0), 1) * (w - 1)), int(min(max(y, 0), 1) * (h - 1))
    patch = img[max(0, cy - r): cy + r + 1, max(0, cx - r): cx + r + 1]
    return patch.reshape(-1, 3).mean(axis=0)


# --- fond (zones neutres) et cohérence du lot -----------------------------------------

@dataclass
class Background:
    mask: np.ndarray  # booléen, à la taille de travail
    coverage: float  # part de l'image
    compatible: bool = True  # faux : fond d'une autre couleur que la cible (rouge, vert…), laissé tel quel

    @property
    def reliable(self) -> bool:
        return self.coverage >= 0.06 and self.compatible


def find_background(img: np.ndarray) -> Background:
    """Fond clair et uni : pixels proches de la couleur des bords, reliés aux bords."""
    im = small(img)
    h, w = im.shape[:2]
    lab = cm.p3_to_oklab(np.clip(im, 0, None))
    band = max(2, int(0.06 * min(h, w)))
    border = np.zeros((h, w), bool)
    border[:band], border[-band:], border[:, :band], border[:, -band:] = True, True, True, True
    ref = np.median(lab[border], axis=0)
    dist = np.linalg.norm(lab - ref, axis=-1)
    cand = (dist < 0.06) & (lab[..., 0] > 0.45)
    n, labels = cv2.connectedComponents(cand.astype(np.uint8), connectivity=8)
    keep = np.unique(labels[border & cand])
    mask = np.isin(labels, keep[keep > 0])
    if mask.mean() < 0.02:
        mask = cand
    return Background(mask, float(mask.mean()))


def bg_lab(rendered_small: np.ndarray, bg: Background) -> np.ndarray:
    px = np.clip(rendered_small[bg.mask], 0, 1)
    if not len(px):
        px = np.clip(rendered_small.reshape(-1, 3), 0, 1)
    return cm.p3_to_lab(px.mean(axis=0).reshape(1, 3))[0]


def _with(settings: EditSettings, p: np.ndarray, keys: tuple[str, ...]) -> EditSettings:
    data = settings.model_dump()
    for k, v in zip(keys, p):
        mod, field = k.split(".")
        data[mod][field] = float(v)
    return EditSettings.model_validate(data)


BLOWN_MAX = 0.15  # part du fond tolérée au blanc pur


def _blown(rendered_small: np.ndarray, bg: Background) -> float:
    px = rendered_small[bg.mask]
    return float((px.min(axis=-1) >= 0.985).mean()) if len(px) else 0.0


_LIMITS = {
    "wb.temperature": (-100, 100, 3.0), "wb.tint": (-100, 100, 3.0),
    "light.exposure": (-4, 4, 0.05), "light.whites": (-100, 100, 4.0),
}


def match_background(
    src_small: np.ndarray,
    settings: EditSettings,
    target: np.ndarray,
    render,
    keys: tuple[str, ...] = ("wb.temperature", "wb.tint", "light.exposure"),
    bg: Background | None = None,
) -> tuple[EditSettings, float, Background]:
    """Ajuste `keys` pour que le fond rendu ait la couleur Lab `target`.

    `render(img, settings)` est la chaîne de couleur ; renvoie (réglages, ΔE final, fond).
    """
    bg = bg or find_background(src_small)
    target = np.asarray(target, np.float64)
    p = np.array([float(getattr(getattr(settings, k.split(".")[0]), k.split(".")[1])) for k in keys])

    def f(q: np.ndarray) -> np.ndarray:
        lab = bg_lab(render(src_small, _with(settings, q, keys)), bg)
        return lab - target

    cur = f(p)
    if bg.coverage < 0.06:  # fond introuvable : on ne règle rien à l'aveugle, on le signale
        return settings, float(cm.delta_e2000(cur + target, target)), bg
    if np.hypot(cur[1], cur[2]) > 25:  # fond coloré : on ne le blanchit pas, on le signale
        bg.compatible = False
        return settings, float(cm.delta_e2000(cur + target, target)), bg
    for _ in range(8):
        if np.abs(cur).max() < 0.3:
            break
        jac = np.empty((3, len(keys)))
        for j, k in enumerate(keys):
            lo_k, hi_k, step = _LIMITS[k]
            if p[j] + step > hi_k:  # près d'une borne : dérivée prise de l'autre côté
                step = -step
            q = p.copy()
            q[j] += step
            jac[:, j] = (f(q) - cur) / step
        delta, *_ = np.linalg.lstsq(jac, -cur, rcond=None)
        lo = np.array([_LIMITS[k][0] for k in keys])
        hi = np.array([_LIMITS[k][1] for k in keys])
        step = 1.0
        for _ls in range(5):  # recherche linéaire : on n'accepte que les progrès
            q = np.clip(p + step * delta, lo, hi)
            new = f(q)
            if np.linalg.norm(new) < np.linalg.norm(cur):
                p, cur = q, new
                break
            step /= 2
        else:
            break
    # fond en dégradé : viser la moyenne peut brûler sa partie claire -> on recule vers le départ
    p0 = np.array([float(getattr(getattr(settings, k.split(".")[0]), k.split(".")[1])) for k in keys])
    if _blown(render(src_small, _with(settings, p, keys)), bg) > BLOWN_MAX:
        lo_t, hi_t = 0.0, 1.0
        for _ in range(6):
            mid = (lo_t + hi_t) / 2
            if _blown(render(src_small, _with(settings, p0 + mid * (p - p0), keys)), bg) > BLOWN_MAX:
                hi_t = mid
            else:
                lo_t = mid
        p = p0 + lo_t * (p - p0)
    rounded = [round(float(v), 3 if k == "light.exposure" else 1) for k, v in zip(keys, p)]
    out = _with(settings, np.array(rounded), keys)
    de = float(cm.delta_e2000(bg_lab(render(src_small, out), bg), target))
    return out, de, bg
