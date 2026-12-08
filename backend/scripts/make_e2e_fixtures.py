"""Crée un petit dossier de photos d'essai (JPEG, PNG, HEIC) pour le test de bout en bout."""

import shutil
import sys
from pathlib import Path

import numpy as np
import pillow_heif
from PIL import Image

pillow_heif.register_heif_opener()


def portrait(w: int, h: int, hue: float) -> Image.Image:
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    bg = np.stack([0.85 + 0 * x, 0.83 + 0 * x, 0.8 + 0 * x], axis=2)
    cx, cy = w / 2, h * 0.45
    body = ((x - cx) / (w * 0.22)) ** 2 + ((y - cy) / (h * 0.38)) ** 2 < 1
    color = np.array([0.45 + hue, 0.32, 0.25 - hue / 2], np.float32)
    img = np.where(body[..., None], color, bg)
    img += (np.random.default_rng(1).random(img.shape) - 0.5) * 0.04  # grain
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))


def main(dest: str) -> None:
    d = Path(dest)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    portrait(900, 1200, 0.0).save(d / "seance_01.jpg", quality=92)
    portrait(900, 1200, 0.1).save(d / "seance_02.png")
    portrait(1200, 900, 0.2).save(d / "seance_03.heic", quality=90)


if __name__ == "__main__":
    main(sys.argv[1])
