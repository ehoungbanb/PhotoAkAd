"""Jeux d'essai générés à la volée : JPEG (EXIF tourné), PNG 16 bits, HEIC, DNG."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import numpy as np
import pillow_heif
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from photoakad.api import create_app
from photoakad.config import Paths

pillow_heif.register_heif_opener()

DEMO_RAW = Path(__file__).resolve().parents[2] / "demo" / "raw-test"


def gradient(w: int, h: int) -> np.ndarray:
    """Dégradé coloré + repère rouge en haut à gauche (pour vérifier l'orientation)."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.stack([x / w, y / h, 0.5 + 0.3 * np.sin(x / 17) * np.cos(y / 23)], axis=2)
    img = (img * 200 + 30).astype(np.uint8)
    img[: h // 8, : w // 8] = (250, 10, 10)
    return img


def make_dng(path_no_ext: Path, w: int = 256, h: int = 192) -> Path:
    from pidng.core import RAW2DNG, DNGTags, Tag
    from pidng.defs import (
        CalibrationIlluminant, CFAPattern, DNGVersion, Orientation,
        PhotometricInterpretation, PreviewColorSpace,
    )

    raw = np.zeros((h, w), np.uint16)
    raw[0::2, 0::2], raw[0::2, 1::2], raw[1::2, 0::2], raw[1::2, 1::2] = 9000, 7000, 7000, 5000
    t = DNGTags()
    for k, v in [
        (Tag.ImageWidth, w), (Tag.ImageLength, h), (Tag.TileWidth, w), (Tag.TileLength, h),
        (Tag.Orientation, Orientation.Horizontal),
        (Tag.PhotometricInterpretation, PhotometricInterpretation.Color_Filter_Array),
        (Tag.SamplesPerPixel, 1), (Tag.BitsPerSample, 16), (Tag.CFARepeatPatternDim, [2, 2]),
        (Tag.CFAPattern, CFAPattern.RGGB), (Tag.BlackLevel, 0), (Tag.WhiteLevel, 65535),
        (Tag.ColorMatrix1, [[1, 1], [0, 1], [0, 1], [0, 1], [1, 1], [0, 1], [0, 1], [0, 1], [1, 1]]),
        (Tag.CalibrationIlluminant1, CalibrationIlluminant.D65),
        (Tag.AsShotNeutral, [[1, 1], [1, 1], [1, 1]]), (Tag.Make, "PhotoAKAD"), (Tag.Model, "Test"),
        (Tag.DNGVersion, DNGVersion.V1_4), (Tag.DNGBackwardVersion, DNGVersion.V1_2),
        (Tag.PreviewColorSpace, PreviewColorSpace.sRGB),
    ]:
        t.set(k, v)
    conv = RAW2DNG()
    conv.options(t, path="", compress=False)
    conv.convert(raw, filename=str(path_no_ext))
    return path_no_ext.with_suffix(".dng")


@pytest.fixture(scope="session")
def originals(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("originaux")
    # JPEG stocké en paysage 600x400, EXIF orientation 6 (affiché en portrait 400x600)
    im = Image.fromarray(gradient(600, 400))
    exif = im.getexif()
    exif[0x0112] = 6
    exif[0x0110] = "Appareil Test"
    exif.get_ifd(0x8769)[0x9003] = "2026:09:13 17:27:01"
    im.save(d / "portrait.jpg", quality=95, exif=exif.tobytes())
    # PNG 16 bits (plus de 256 niveaux)
    y = np.linspace(0, 65535, 700, dtype=np.float64)[:, None]
    png16 = np.repeat(np.repeat(y, 500, axis=1)[..., None], 3, axis=2).astype(np.uint16)
    import cv2

    cv2.imwrite(str(d / "studio.png"), png16)
    # HEIC
    Image.fromarray(gradient(640, 480)).save(d / "iphone.heic", quality=90)
    # RAW (DNG) synthétique
    make_dng(d / "capteur")
    # fichiers à ignorer
    (d / "notes.txt").write_text("pas une image")
    (d / ".cache").mkdir()
    Image.fromarray(gradient(64, 64)).save(d / ".cache" / "cache.jpg")
    return d


def tree_hashes(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*")) if p.is_file()
    }


@pytest.fixture
def client(tmp_path) -> TestClient:
    app = create_app(Paths(tmp_path / "bibliotheque").ensure())
    with TestClient(app) as c:
        c.app_state = app.state
        yield c


def wait_job(client: TestClient, jid: str, timeout: float = 60) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        job = client.get(f"/api/taches/{jid}").json()
        if job["status"] != "en_cours":
            return job
        time.sleep(0.05)
    raise TimeoutError(jid)


@pytest.fixture
def imported(client, originals) -> tuple[int, dict[str, dict]]:
    res = client.post("/api/collections/import", json={"path": str(originals)}).json()
    job = wait_job(client, res["job"]["id"])
    assert job["status"] == "termine", job
    photos = client.get(f"/api/collections/{res['collection_id']}/photos").json()
    return res["collection_id"], {p["filename"]: p for p in photos}
