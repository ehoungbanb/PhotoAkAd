"""Visage et corps : déformations locales guidées par les points du visage (478) et du corps (33).

Chaque curseur crée un petit champ de déplacement lisse (« liquify » automatique) ; les champs
s'additionnent et l'image est rééchantillonnée une seule fois. Positif = plus grand / plus large /
plus long ; négatif = plus petit / plus fin / plus court. Mêmes réglages pour tout le monde.
"""

from __future__ import annotations

import cv2
import numpy as np

from .faces import EYE_L, EYE_R, Analysis
from .settings import Reshape

# points du corps (MediaPipe Pose)
SH_L, SH_R, EL_L, EL_R, WR_L, WR_R = 11, 12, 13, 14, 15, 16
HIP_L, HIP_R, KN_L, KN_R, AN_L, AN_R = 23, 24, 25, 26, 27, 28


def active(s: Reshape) -> bool:
    return not s.is_default()


class _Field:
    def __init__(self, h: int, w: int, step: int):
        self.h, self.w, self.step = h, w, step
        gh, gw = max(2, h // step), max(2, w // step)
        # nœuds placés comme cv2.resize les attend (centres de pixels) : l'agrandissement des
        # déplacements est alors exact, sans glissement de l'image
        xs = (np.arange(gw, dtype=np.float32) + 0.5) * w / gw - 0.5
        ys = (np.arange(gh, dtype=np.float32) + 0.5) * h / gh - 0.5
        self.x, self.y = np.meshgrid(xs, ys)
        self.dx = np.zeros_like(self.x)
        self.dy = np.zeros_like(self.y)

    def radial(self, c, radius: float, k: float) -> None:
        """Agrandit (k > 0) ou réduit (k < 0) autour de `c`."""
        rx, ry = self.x - c[0], self.y - c[1]
        d2 = (rx * rx + ry * ry) / (radius * radius)
        f = np.clip(1 - d2, 0, 1) ** 2
        # échantillonnage inverse : pour agrandir, on va chercher plus près du centre
        self.dx -= k * f * rx
        self.dy -= k * f * ry

    def squeeze_x(self, cx: float, cy: float, half: float, height: float, k: float) -> None:
        """Rapproche (k < 0) ou écarte (k > 0) horizontalement de l'axe x = cx, autour de la hauteur cy."""
        rx = self.x - cx
        gy = np.exp(-0.5 * ((self.y - cy) / height) ** 2)
        gx = np.clip(1 - (np.abs(rx) / (half * 2.2)) ** 2, 0, 1)
        self.dx -= k * rx * gy * gx

    def segment(self, a, b, half: float, k: float) -> None:
        """Affine (k < 0) ou épaissit (k > 0) autour du segment [a, b] (bras, jambes)."""
        a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
        ab = b - a
        L2 = float(ab @ ab) + 1e-6
        t = np.clip(((self.x - a[0]) * ab[0] + (self.y - a[1]) * ab[1]) / L2, 0, 1)
        px, py = a[0] + t * ab[0], a[1] + t * ab[1]
        rx, ry = self.x - px, self.y - py
        d = np.sqrt(rx * rx + ry * ry)
        f = np.clip(1 - (d / (half * 2.2)) ** 2, 0, 1) ** 1.5
        ends = np.clip(np.minimum(t, 1 - t) * 6, 0, 1)  # rien aux articulations
        self.dx -= k * rx * f * ends
        self.dy -= k * ry * f * ends

    def stretch_y(self, top: float, bottom: float, k: float) -> None:
        """Allonge la bande [top, bottom] et tasse d'autant ce qui est dessous (sol)."""
        H = float(self.h)
        new_bottom = min(bottom + k * (bottom - top), bottom + 0.8 * (H - bottom))
        y = self.y
        src = np.where(
            y <= top, y,
            np.where(y <= new_bottom, top + (y - top) * (bottom - top) / max(new_bottom - top, 1e-3),
                     bottom + (y - new_bottom) * (H - bottom) / max(H - new_bottom, 1e-3)))
        self.dy += src - y

    def remap(self, img: np.ndarray) -> np.ndarray:
        gy, gx = np.mgrid[0:self.h, 0:self.w].astype(np.float32)
        mx = gx + cv2.resize(self.dx, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
        my = gy + cv2.resize(self.dy, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
        return cv2.remap(img, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def apply_reshape(img: np.ndarray, an: Analysis | None, s: Reshape) -> np.ndarray:
    """`img` : (h, w, c), orientation de l'original (couleur et carte de gain empilées)."""
    if an is None or not active(s):
        return img
    h, w = img.shape[:2]
    field = _Field(h, w, max(2, int(max(h, w) / 512)))
    touched = False
    for f in an.faces:
        p = f.px(w, h)
        fw = f.width(w, h)
        if s.eyes:
            for idx in (EYE_R, EYE_L):
                c = p[idx].mean(0)
                ew = float(np.ptp(p[idx][:, 0]))
                field.radial(c, 1.5 * ew, 0.18 * s.eyes / 100)
        if s.nose:
            c = (p[1] + p[4] + p[2]) / 3
            field.squeeze_x(c[0], c[1], 0.12 * fw, 0.10 * fw, 0.22 * s.nose / 100)
        if s.jaw or s.face:
            cx = float(p[168][0])
            for i in (172, 136, 150, 397, 365, 379):
                c = p[i]
                rx = c[0] - cx
                field.squeeze_x(cx, float(c[1]), abs(rx), 0.10 * fw, 0.16 * s.jaw / 100 / 3)
            if s.face:
                for i in (234, 454):
                    field.squeeze_x(cx, float((p[i][1] + p[152][1]) / 2), 0.5 * fw, 0.25 * fw, 0.10 * s.face / 100)
        if s.chin:
            c = p[152]
            up = p[17] - c
            gy = np.clip(1 - ((field.x - c[0]) ** 2 + (field.y - c[1]) ** 2) / (0.3 * fw) ** 2, 0, 1) ** 2
            field.dy -= (s.chin / 100) * 0.12 * fw * gy * np.sign(-up[1] if up[1] else 1)
        touched = True
    for pose in an.poses:
        pts = pose[:, :2] * np.array([w, h], np.float32)
        vis = pose[:, 2]
        ok = lambda *i: all(vis[j] > 0.5 for j in i)  # noqa: E731
        if ok(SH_L, SH_R, HIP_L, HIP_R):
            sh_c = (pts[SH_L] + pts[SH_R]) / 2
            hip_c = (pts[HIP_L] + pts[HIP_R]) / 2
            torso_h = float(np.linalg.norm(hip_c - sh_c))
            hip_half = float(abs(pts[HIP_L][0] - pts[HIP_R][0])) * 0.75 + 0.05 * torso_h
            sh_half = float(abs(pts[SH_L][0] - pts[SH_R][0])) * 0.5
            if s.waist:
                wc = sh_c + 0.65 * (hip_c - sh_c)
                field.squeeze_x(wc[0], wc[1], hip_half * 0.85, 0.16 * torso_h, 0.15 * s.waist / 100)
            if s.hips:
                field.squeeze_x(hip_c[0], hip_c[1] + 0.05 * torso_h, hip_half, 0.18 * torso_h, 0.15 * s.hips / 100)
            if s.shoulders:
                field.squeeze_x(sh_c[0], sh_c[1], sh_half * 1.1, 0.12 * torso_h, 0.12 * s.shoulders / 100)
            if s.arms:
                for a, b, c in ((SH_L, EL_L, WR_L), (SH_R, EL_R, WR_R)):
                    if ok(a, b):
                        field.segment(pts[a], pts[b], 0.09 * torso_h, 0.25 * s.arms / 100)
                    if ok(b, c):
                        field.segment(pts[b], pts[c], 0.07 * torso_h, 0.20 * s.arms / 100)
            if s.legs and ok(KN_L, KN_R):
                ankles = [pts[i][1] for i in (AN_L, AN_R) if vis[i] > 0.4]
                bottom = max(ankles) if ankles else max(pts[KN_L][1], pts[KN_R][1]) + 0.5 * torso_h
                top = float(hip_c[1])
                if bottom > top + 10:
                    field.stretch_y(top + 0.1 * (bottom - top), min(bottom, h - 1), 0.10 * s.legs / 100)
            touched = True
    return field.remap(img) if touched else img
