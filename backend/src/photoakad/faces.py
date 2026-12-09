"""Analyse d'une photo : visages (478 points), segmentation (cheveux, peau, vêtements, fond), corps (33 points).

Calculée une fois sur l'aperçu de travail, dans l'orientation de l'original (avant recadrage),
puis gardée en cache. Les coordonnées sont normalisées (0..1) : valables à toute résolution.
Aucune déduction de genre, d'âge ou d'identité : seulement des positions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from . import colormath as cm
from . import models

SEG_SIZE = 512  # grand côté de la segmentation gardée en cache

# --- indices du maillage MediaPipe (478 points) ------------------------------------------
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
             152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
LIPS_OUT = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185]
LIPS_IN = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 415, 310, 311, 312, 13, 82, 81, 80, 191]
EYE_R = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]  # œil droit du sujet
EYE_L = [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466]
EYE_R_LOW = [33, 7, 163, 144, 145, 153, 154, 155, 133]
EYE_L_LOW = [263, 249, 390, 373, 374, 380, 381, 382, 362]
EYE_R_UP = [33, 246, 161, 160, 159, 158, 157, 173, 133]
EYE_L_UP = [263, 466, 388, 387, 386, 385, 384, 398, 362]
BROW_R = [70, 63, 105, 66, 107, 55, 65, 52, 53, 46]
BROW_L = [300, 293, 334, 296, 336, 285, 295, 282, 283, 276]
IRIS_R = list(range(468, 473))
IRIS_L = list(range(473, 478))
NOSE_WINGS = [129, 98, 97, 2, 326, 327, 358]


@dataclass
class Face:
    points: np.ndarray  # (478, 2), normalisés
    blink: tuple[float, float] = (0.0, 0.0)  # fermeture des paupières (0 ouvert .. 1 fermé)

    def px(self, w: int, h: int) -> np.ndarray:
        return self.points * np.array([w, h], np.float32)

    def width(self, w: int, h: int) -> float:
        p = self.px(w, h)
        return float(np.linalg.norm(p[234] - p[454]))

    def box(self) -> tuple[float, float, float, float]:
        x0, y0 = self.points.min(0)
        x1, y1 = self.points.max(0)
        return float(x0), float(y0), float(x1), float(y1)

    def center(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box()
        return (x0 + x1) / 2, (y0 + y1) / 2


@dataclass
class Analysis:
    width: int
    height: int
    faces: list[Face] = field(default_factory=list)
    seg: np.ndarray | None = None  # (h, w, 6) uint8, confiance 0..255, grand côté SEG_SIZE
    poses: list[np.ndarray] = field(default_factory=list)  # (33, 3) : x, y normalisés + visibilité

    def to_json(self) -> dict:
        return {
            "width": self.width, "height": self.height,
            "faces": [{"points": np.round(f.points, 5).tolist(), "blink": list(f.blink)} for f in self.faces],
            "poses": [np.round(p, 4).tolist() for p in self.poses],
        }

    @classmethod
    def from_json(cls, d: dict, seg: np.ndarray | None) -> "Analysis":
        return cls(
            d["width"], d["height"],
            [Face(np.asarray(f["points"], np.float32), tuple(f.get("blink", (0, 0)))) for f in d["faces"]],
            seg, [np.asarray(p, np.float32) for p in d.get("poses", [])],
        )

    def mask(self, cls_ids: int | tuple[int, ...], h: int, w: int) -> np.ndarray:
        """Confiance (0..1, float32) d'une ou plusieurs classes, à la taille demandée."""
        if self.seg is None:
            return np.zeros((h, w), np.float32)
        ids = (cls_ids,) if isinstance(cls_ids, int) else cls_ids
        m = self.seg[..., list(ids)].astype(np.float32).sum(-1) / 255.0
        return np.clip(cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR), 0, 1)


def _to8(img: np.ndarray) -> np.ndarray:
    srgb = cm.mat(np.clip(img, 0, 1), cm.P3_TO_SRGB)
    return (np.clip(cm.encode(np.clip(srgb, 0, 1)), 0, 1) * 255 + 0.5).astype(np.uint8)


def _detect(rgb8: np.ndarray, max_faces: int) -> list[Face]:
    with models.LOCKS["face"]:
        res = models.face_landmarker(6).detect(models.mp_image(rgb8))
    faces = []
    for i, lms in enumerate(res.face_landmarks[:max_faces]):
        pts = np.array([[q.x, q.y] for q in lms], np.float32)
        blink = (0.0, 0.0)
        if res.face_blendshapes and i < len(res.face_blendshapes):
            bs = {b.category_name: b.score for b in res.face_blendshapes[i]}
            blink = (round(float(bs.get("eyeBlinkLeft", 0)), 3), round(float(bs.get("eyeBlinkRight", 0)), 3))
        faces.append(Face(pts, blink))
    return faces


def _segment(rgb8: np.ndarray) -> np.ndarray:
    with models.LOCKS["segment"]:
        res = models.segmenter().segment(models.mp_image(rgb8))
    h, w = rgb8.shape[:2]
    s = SEG_SIZE / max(h, w)
    size = (max(1, round(w * s)), max(1, round(h * s)))
    planes = [cv2.resize(m.numpy_view().squeeze(), size, interpolation=cv2.INTER_AREA) for m in res.confidence_masks]
    return (np.clip(np.stack(planes, -1), 0, 1) * 255 + 0.5).astype(np.uint8)


def _poses(rgb8: np.ndarray) -> list[np.ndarray]:
    if not models.available("pose"):
        return []
    with models.LOCKS["pose"]:
        res = models.pose_landmarker().detect(models.mp_image(rgb8))
    return [np.array([[q.x, q.y, q.visibility] for q in p], np.float32) for p in res.pose_landmarks]


def _covered(faces: list[Face], x: float, y: float) -> bool:
    for f in faces:
        x0, y0, x1, y1 = f.box()
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def _detect_in_crop(rgb8: np.ndarray, cx: float, cy: float, side: float) -> Face | None:
    h, w = rgb8.shape[:2]
    x0 = int(np.clip(cx - side / 2, 0, max(0, w - side)))
    y0 = int(np.clip(cy - side / 2, 0, max(0, h - side)))
    crop = rgb8[y0:int(min(h, y0 + side)), x0:int(min(w, x0 + side))]
    if min(crop.shape[:2]) < 24:
        return None
    scale = 512 / max(crop.shape[:2])
    big = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    found = _detect(big, 1)
    if not found:
        return None
    f = found[0]
    pts = f.points * np.array([big.shape[1], big.shape[0]], np.float32) / scale + np.array([x0, y0], np.float32)
    return Face((pts / np.array([w, h], np.float32)).astype(np.float32), f.blink)


def analyze(img: np.ndarray, max_faces: int = 6) -> Analysis:
    """`img` : P3 linéaire (aperçu de travail)."""
    h, w = img.shape[:2]
    rgb8 = _to8(img)
    seg = _segment(rgb8)
    faces = _detect(rgb8, max_faces)

    # visages petits (plan en pied) : on repère la peau du visage, puis on détecte sur un recadrage agrandi
    face_skin = seg[..., models.FACE_SKIN] > 128
    sh, sw = face_skin.shape
    n, labels, stats, cents = cv2.connectedComponentsWithStats(face_skin.astype(np.uint8))
    order = np.argsort(-stats[1:, cv2.CC_STAT_AREA]) + 1 if n > 1 else []
    for k in order[: max_faces * 2]:
        if len(faces) >= max_faces or stats[k, cv2.CC_STAT_AREA] < 12:
            continue
        cx, cy = cents[k][0] / sw, cents[k][1] / sh
        if _covered(faces, cx, cy):
            continue
        bw, bh = stats[k, cv2.CC_STAT_WIDTH] / sw * w, stats[k, cv2.CC_STAT_HEIGHT] / sh * h
        for mult in (2.0, 2.8, 1.6):  # la détection dépend du cadrage : plusieurs essais
            found = _detect_in_crop(rgb8, cx * w, cy * h, max(bw, bh) * mult)
            if found is not None and not _covered(faces, *found.center()):
                faces.append(found)
                break
    faces.sort(key=lambda f: f.center()[0])  # personne 1, 2… de gauche à droite
    return Analysis(w, h, faces, seg, _poses(rgb8))
