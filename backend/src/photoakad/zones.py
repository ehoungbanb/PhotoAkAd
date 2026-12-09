"""Zones d'un visage tracées depuis ses 478 points, dans un recadrage autour du visage.

Tous les flous et épaisseurs sont proportionnels à la largeur du visage (`fw`) :
mêmes zones à toute résolution, donc aperçu = export.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import cv2
import numpy as np

from . import models
from .faces import (NOSE_WINGS, BROW_L, BROW_R, EYE_L, EYE_L_LOW, EYE_L_UP, EYE_R, EYE_R_LOW, EYE_R_UP, FACE_OVAL, IRIS_L,
                    IRIS_R, LIPS_IN, LIPS_OUT, Analysis, Face)


def _gauss(m: np.ndarray, sigma: float) -> np.ndarray:
    from .portrait import fast_blur

    return fast_blur(m, sigma) if sigma > 0.3 else m


@dataclass
class FaceCrop:
    """Recadrage de travail autour d'un visage (visage + cheveux proches + cou)."""

    x0: int
    y0: int
    x1: int
    y1: int
    pts: np.ndarray  # points en pixels du recadrage
    fw: float  # largeur du visage en pixels
    seg: np.ndarray  # (h, w, 6) confiances 0..1 dans le recadrage

    @property
    def shape(self) -> tuple[int, int]:
        return self.y1 - self.y0, self.x1 - self.x0

    @property
    def slice(self):
        return np.s_[self.y0:self.y1, self.x0:self.x1]

    # --- primitives --------------------------------------------------------------------
    def _blank(self) -> np.ndarray:
        return np.zeros(self.shape, np.float32)

    def poly(self, idx_or_pts, feather: float = 0.01, grow: float = 0.0) -> np.ndarray:
        pts = self.pts[idx_or_pts] if isinstance(idx_or_pts, list) else np.asarray(idx_or_pts, np.float32)
        m = self._blank()
        cv2.fillPoly(m, [np.round(pts * 4).astype(np.int32)], 1.0, lineType=cv2.LINE_AA, shift=2)
        if grow:
            k = max(1, int(abs(grow) * self.fw))
            ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1))
            m = cv2.dilate(m, ker) if grow > 0 else cv2.erode(m, ker)
        return _gauss(m, feather * self.fw)

    def line(self, pts, thick: float, feather: float = 0.01) -> np.ndarray:
        m = self._blank()
        p = np.round(np.asarray(pts, np.float32) * 4).astype(np.int32)
        cv2.polylines(m, [p], False, 1.0, thickness=max(1, int(thick * self.fw)), lineType=cv2.LINE_AA, shift=2)
        return _gauss(m, feather * self.fw)

    def ellipse(self, center, rx: float, ry: float, angle: float = 0.0, feather: float = 0.04) -> np.ndarray:
        m = self._blank()
        cv2.ellipse(m, (int(center[0]), int(center[1])), (max(1, int(rx * self.fw)), max(1, int(ry * self.fw))),
                    angle, 0, 360, 1.0, -1, cv2.LINE_AA)
        return _gauss(m, feather * self.fw)

    def p(self, i: int) -> np.ndarray:
        return self.pts[i]

    @property
    def roll(self) -> float:
        """Inclinaison de la tête (degrés), pour orienter les ellipses."""
        d = self.p(263) - self.p(33)
        return float(np.degrees(np.arctan2(d[1], d[0])))

    # --- zones -------------------------------------------------------------------------
    @cached_property
    def eyes(self) -> np.ndarray:
        return np.maximum(self.poly(EYE_R, 0.004), self.poly(EYE_L, 0.004))

    @cached_property
    def iris(self) -> np.ndarray:
        m = self._blank()
        for idx in (IRIS_R, IRIS_L):
            c = self.pts[idx[0]]
            r = float(np.mean(np.linalg.norm(self.pts[idx[1:]] - c, axis=1)))
            cv2.circle(m, (int(c[0] * 4), int(c[1] * 4)), max(1, int(r * 4)), 1.0, -1, cv2.LINE_AA, shift=2)
        return _gauss(m, 0.003 * self.fw) * self.eyes

    @cached_property
    def sclera(self) -> np.ndarray:
        return np.clip(self.eyes - _gauss(self.iris, 0.004 * self.fw) * 1.4, 0, 1)

    @cached_property
    def lips(self) -> np.ndarray:
        return np.clip(self.poly(LIPS_OUT, 0.006) - self.poly(LIPS_IN, 0.003), 0, 1)

    @cached_property
    def mouth(self) -> np.ndarray:
        return self.poly(LIPS_IN, 0.003)

    @cached_property
    def brows(self) -> np.ndarray:
        return np.maximum(self.poly(BROW_R, 0.006, 0.01), self.poly(BROW_L, 0.006, 0.01))

    @cached_property
    def hair(self) -> np.ndarray:
        return self.seg[..., models.HAIR]

    @cached_property
    def skin(self) -> np.ndarray:
        """Peau du visage et du cou, sans yeux, sourcils, bouche ni cheveux."""
        oval = self.poly(FACE_OVAL, 0.0)
        seg_skin = self.seg[..., models.FACE_SKIN] + self.seg[..., models.BODY_SKIN]
        near = _gauss(cv2.dilate(oval, np.ones((3, 3), np.uint8), iterations=max(1, int(0.08 * self.fw))), 0.05 * self.fw)
        skin = np.maximum(oval * np.clip(seg_skin * 1.5 + 0.35, 0, 1), np.clip(seg_skin, 0, 1) * near)
        holes = np.maximum.reduce([
            self.poly(EYE_R, 0.0, 0.025), self.poly(EYE_L, 0.0, 0.025), self.poly(BROW_R, 0.0, 0.015),
            self.poly(BROW_L, 0.0, 0.015), self.poly(LIPS_OUT, 0.0, 0.01),
            # paupière jusqu'au sourcil : zone de maquillage, jamais lissée ni « dé-brillée »
            self._lid(EYE_R_UP, BROW_R, 1.0, 0.02), self._lid(EYE_L_UP, BROW_L, 1.0, 0.02),
        ])
        skin = skin * (1 - holes) * (1 - np.clip(self.hair * 1.3, 0, 1))
        return np.clip(_gauss(skin, 0.008 * self.fw), 0, 1)

    @cached_property
    def nostrils(self) -> np.ndarray:
        """Ailes et narines du nez : des traits du visage, jamais des défauts."""
        return self.poly(NOSE_WINGS, 0.01, 0.03)

    @cached_property
    def neck(self) -> np.ndarray:
        h, _ = self.shape
        chin_y = self.p(152)[1]
        ys = np.arange(h, dtype=np.float32)[:, None]
        band = np.clip((ys - chin_y) / (0.05 * self.fw), 0, 1) * np.clip(1 - (ys - chin_y) / (0.9 * self.fw), 0, 1)
        return np.clip(self.seg[..., models.BODY_SKIN] * band, 0, 1).astype(np.float32)

    def _under(self, low, up_ref, depth: float) -> np.ndarray:
        lid = self.pts[low]
        down = lid + np.array([0, depth * self.fw], np.float32)
        poly = np.concatenate([lid, down[::-1]])
        return self.poly(poly, 0.03)

    @cached_property
    def under_eyes(self) -> np.ndarray:
        m = np.maximum(self._under(EYE_R_LOW, EYE_R_UP, 0.11), self._under(EYE_L_LOW, EYE_L_UP, 0.11))
        return m * (1 - self.eyes) * self.skin

    def _lid(self, up, brow, reach: float = 0.6, grow: float = 0.0) -> np.ndarray:
        lid = self.pts[up]
        b = self.pts[brow]
        top = np.array([lid_p + reach * (b[np.argmin(np.linalg.norm(b - lid_p, axis=1))] - lid_p) for lid_p in lid])
        return self.poly(np.concatenate([lid, top[::-1]]), 0.02, grow)

    @cached_property
    def eyelids(self) -> np.ndarray:
        return np.maximum(self._lid(EYE_R_UP, BROW_R), self._lid(EYE_L_UP, BROW_L)) * (1 - self.eyes)

    @cached_property
    def liner(self) -> np.ndarray:
        m = self._blank()
        for up, outer, sign in ((EYE_R_UP, 33, -1), (EYE_L_UP, 263, 1)):
            pts = self.pts[up]
            wing = self.p(outer) + np.array([sign * 0.035 * self.fw, -0.02 * self.fw], np.float32)
            line = np.concatenate([wing[None], pts]) if sign < 0 else np.concatenate([pts, wing[None]])
            m = np.maximum(m, self.line(line, 0.012, 0.004))
        return m * (1 - self.eyes * 0.8)

    @cached_property
    def wrinkles(self) -> np.ndarray:
        """Front, ride du lion, pattes d'oie."""
        r = self.roll
        fore = self.ellipse(self.p(151), 0.30, 0.10, r, 0.04)
        lion = self.ellipse(self.p(9), 0.06, 0.07, r, 0.02)
        crow = np.maximum(self.ellipse(self.p(33) + (self.p(33) - self.p(133)) * 0.6, 0.06, 0.07, r, 0.02),
                          self.ellipse(self.p(263) + (self.p(263) - self.p(362)) * 0.6, 0.06, 0.07, r, 0.02))
        return np.maximum.reduce([fore, lion, crow]) * self.skin

    @cached_property
    def folds(self) -> np.ndarray:
        """Sillons nasogéniens."""
        m = np.maximum(self.line([self.p(129), self.p(61) + (self.p(61) - self.p(13)) * 0.15], 0.05, 0.02),
                       self.line([self.p(358), self.p(291) + (self.p(291) - self.p(13)) * 0.15], 0.05, 0.02))
        return m * self.skin

    @cached_property
    def blush(self) -> np.ndarray:
        r = self.roll
        return np.maximum(self.ellipse(self.p(50), 0.11, 0.08, r, 0.06), self.ellipse(self.p(280), 0.11, 0.08, r, 0.06)) * self.skin

    @cached_property
    def contour(self) -> np.ndarray:
        """Creux sous les pommettes, ligne de la mâchoire, côtés du nez."""
        cheeks = np.maximum(self.line([self.p(93), (self.p(93) + self.p(61)) / 2], 0.07, 0.05),
                            self.line([self.p(323), (self.p(323) + self.p(291)) / 2], 0.07, 0.05))
        jaw = self.line(self.pts[[132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361]],
                        0.05, 0.04)
        bridge = self.p(1) - self.p(168)
        side = np.array([-bridge[1], bridge[0]], np.float32)
        side = side / (np.linalg.norm(side) + 1e-6) * 0.07 * self.fw
        nose = np.maximum(self.line([self.p(168) + side, self.p(4) + side * 0.8], 0.025, 0.015),
                          self.line([self.p(168) - side, self.p(4) - side * 0.8], 0.025, 0.015))
        return np.clip(np.maximum.reduce([cheeks, jaw * 0.8, nose * 0.7]), 0, 1) * self.skin

    @cached_property
    def highlight(self) -> np.ndarray:
        """Haut des pommettes, arête du nez, arc de Cupidon, menton, centre du front."""
        r = self.roll
        cheek = np.maximum(self.ellipse(self.p(117), 0.08, 0.035, r - 20, 0.03), self.ellipse(self.p(346), 0.08, 0.035, r + 20, 0.03))
        nose = self.line([self.p(168), self.p(4)], 0.025, 0.012)
        cupid = self.ellipse(self.p(0) - (self.p(17) - self.p(0)) * 0.25, 0.03, 0.012, r, 0.01)
        chin = self.ellipse(self.p(152) + (self.p(17) - self.p(152)) * 0.35, 0.05, 0.03, r, 0.02)
        fore = self.ellipse(self.p(151), 0.07, 0.05, r, 0.04)
        return np.clip(np.maximum.reduce([cheek, nose, cupid, chin, fore * 0.7]), 0, 1) * self.skin


def face_crop(face: Face, an: Analysis, h: int, w: int) -> FaceCrop:
    pts = face.px(w, h)
    fw = max(8.0, face.width(w, h))
    x0, y0 = pts.min(0)
    x1, y1 = pts.max(0)
    x0 = int(max(0, x0 - 0.45 * fw))
    x1 = int(min(w, x1 + 0.45 * fw))
    y0 = int(max(0, y0 - 0.55 * fw))
    y1 = int(min(h, y1 + 1.0 * fw))
    seg = np.zeros((y1 - y0, x1 - x0, 6), np.float32)
    if an.seg is not None:
        full = an.seg
        sy, sx = full.shape[0] / h, full.shape[1] / w
        part = full[int(y0 * sy):max(int(y0 * sy) + 1, int(np.ceil(y1 * sy))),
                    int(x0 * sx):max(int(x0 * sx) + 1, int(np.ceil(x1 * sx)))].astype(np.float32) / 255.0
        seg = cv2.resize(part, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
    return FaceCrop(x0, y0, x1, y1, (pts - np.array([x0, y0], np.float32)).astype(np.float32), fw, seg)
