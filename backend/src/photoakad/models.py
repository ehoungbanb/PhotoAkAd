"""Modèles locaux (MediaPipe, LaMa) : chemins, chargement paresseux, un verrou par modèle.

Les fichiers sont partagés par toutes les bibliothèques, hors git :
`~/Library/Application Support/PhotoAKAD/modeles` (ou `PHOTOAKAD_MODELS`).
"""

from __future__ import annotations

import os
import threading
from functools import lru_cache
from pathlib import Path

FILES = {
    "face": "face_landmarker.task",
    "segment": "selfie_multiclass_256x256.tflite",
    "pose": "pose_landmarker_full.task",
    "lama": "lama_fp32.onnx",
}

# classes du segmenteur multiclasse MediaPipe
BACKGROUND, HAIR, BODY_SKIN, FACE_SKIN, CLOTHES, OTHERS = range(6)

LOCKS = {k: threading.Lock() for k in FILES}


class ModelMissing(RuntimeError):
    pass


def folder() -> Path:
    env = os.environ.get("PHOTOAKAD_MODELS")
    return Path(env).expanduser() if env else Path.home() / "Library" / "Application Support" / "PhotoAKAD" / "modeles"


def path(kind: str) -> Path:
    p = folder() / FILES[kind]
    if not p.exists():
        raise ModelMissing(f"Modèle absent : {p.name} (dossier {folder()})")
    return p


def available(kind: str) -> bool:
    return (folder() / FILES[kind]).exists()


@lru_cache(maxsize=None)
def face_landmarker(max_faces: int = 6):
    from mediapipe.tasks.python import BaseOptions, vision

    return vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(path("face"))),
            num_faces=max_faces,
            min_face_detection_confidence=0.4,
            min_face_presence_confidence=0.4,
            output_face_blendshapes=True,
        )
    )


@lru_cache(maxsize=None)
def segmenter():
    from mediapipe.tasks.python import BaseOptions, vision

    return vision.ImageSegmenter.create_from_options(
        vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(path("segment"))), output_confidence_masks=True
        )
    )


@lru_cache(maxsize=None)
def pose_landmarker(max_people: int = 4):
    from mediapipe.tasks.python import BaseOptions, vision

    return vision.PoseLandmarker.create_from_options(
        vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(path("pose"))),
            num_poses=max_people,
            min_pose_detection_confidence=0.4,
        )
    )


@lru_cache(maxsize=None)
def lama():
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    return ort.InferenceSession(str(path("lama")), opts, providers=["CPUExecutionProvider"])


def mp_image(rgb8):
    import mediapipe as mp
    import numpy as np

    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb8))
