"""Tri automatique : netteté du visage, yeux fermés, doublons (et la meilleure de chaque groupe).

Rien n'est supprimé ni rejeté d'office : le tri propose, l'utilisateur décide (drapeaux et étoiles).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from . import colormath as cm
from .faces import Analysis

BLINK = 0.5  # au-delà : paupière considérée fermée
DUP_CORR = 0.93  # ressemblance minimale (corrélation des miniatures) entre deux doublons


@dataclass
class Score:
    pid: str
    sharpness: float  # netteté relative (1 = la plus nette du lot)
    eyes_closed: bool
    faces: int
    sig: np.ndarray  # miniature normalisée (empreinte de ressemblance)
    group: int = -1  # groupe de doublons (-1 : pas de doublon)
    best: bool = True  # meilleure de son groupe
    reasons: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "pid": self.pid, "sharpness": round(self.sharpness, 3), "eyes_closed": self.eyes_closed,
            "faces": self.faces, "group": self.group, "best": self.best, "reasons": self.reasons,
        }


def signature(img: np.ndarray) -> np.ndarray:
    """Miniature 32x32 de la luminance, centrée et normée : deux photos se ressemblent si leur
    produit scalaire (corrélation) est proche de 1. Insensible aux petits écarts d'exposition."""
    y = cm.encode(np.clip(cm.luminance(img), 0, 1)).astype(np.float32)
    v = cv2.resize(y, (32, 32), interpolation=cv2.INTER_AREA).flatten()
    v = v - v.mean()
    return v / (np.linalg.norm(v) + 1e-6)


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(a @ b)


def raw_sharpness(img: np.ndarray, an: Analysis | None) -> float:
    """Variance du laplacien sur les visages (sinon sur le centre), à échelle de visage constante."""
    y = cm.encode(np.clip(cm.luminance(img), 0, 1)).astype(np.float32)
    h, w = y.shape
    crops = []
    if an is not None and an.faces:
        for f in an.faces:
            x0, y0, x1, y1 = f.box()
            c = y[int(y0 * h):int(y1 * h) + 1, int(x0 * w):int(x1 * w) + 1]
            if c.size > 64:
                crops.append(cv2.resize(c, (160, int(160 * c.shape[0] / max(c.shape[1], 1)) or 1), interpolation=cv2.INTER_AREA))
    if not crops:
        c = y[h // 4:3 * h // 4, w // 4:3 * w // 4]
        crops.append(cv2.resize(c, (320, int(320 * c.shape[0] / c.shape[1])), interpolation=cv2.INTER_AREA))
    return float(max(cv2.Laplacian(c, cv2.CV_32F).var() for c in crops))


def score(pid: str, img: np.ndarray, an: Analysis | None) -> Score:
    closed = bool(an and an.faces and any(max(f.blink) > BLINK for f in an.faces))
    return Score(pid, raw_sharpness(img, an), closed, len(an.faces) if an else 0, signature(img))


def cull(scores: list[Score], blur_ratio: float = 0.35) -> list[Score]:
    """Regroupe les doublons, normalise la netteté, marque la meilleure de chaque groupe."""
    if not scores:
        return scores
    # référence robuste : une seule photo très nette (ou très détaillée) ne doit pas rendre
    # toutes les autres « floues »
    ref = float(np.percentile([s.sharpness for s in scores], 75)) or 1.0
    for s in scores:
        s.sharpness = min(1.0, s.sharpness / ref)
    # doublons : chaque photo rejoint le groupe dont la première photo lui ressemble
    # (pas de chaînage : une série qui évolue lentement ne devient pas un seul groupe)
    leaders: list[int] = []
    group_of = [-1] * len(scores)
    for i, s in enumerate(scores):
        for g, lead in enumerate(leaders[-30:], start=max(0, len(leaders) - 30)):
            if similarity(scores[lead].sig, s.sig) >= DUP_CORR:
                group_of[i] = g
                break
        else:
            group_of[i] = len(leaders)
            leaders.append(i)
    groups: dict[int, list[int]] = {}
    for i, g in enumerate(group_of):
        groups.setdefault(g, []).append(i)
    gid = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        ranked = sorted(members, key=lambda i: (scores[i].eyes_closed, -scores[i].sharpness))
        for k, i in enumerate(ranked):
            scores[i].group = gid
            scores[i].best = k == 0
            if k:
                scores[i].reasons.append("doublon")
        gid += 1
    for s in scores:
        if s.sharpness < blur_ratio:
            s.reasons.append("floue")
        if s.eyes_closed:
            s.reasons.append("yeux fermés")
    return scores
