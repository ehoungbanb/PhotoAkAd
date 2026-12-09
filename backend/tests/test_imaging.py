import io

import numpy as np
import pytest
from PIL import Image

from photoakad import colormath as cm
from photoakad import imaging

from .conftest import DEMO_RAW


def test_jpeg_orientation_exif_et_infos(originals):
    img = cm.mat(imaging.load_image(originals / "portrait.jpg"), cm.P3_TO_SRGB)  # repères définis en sRGB
    assert img.shape == (600, 400, 3)  # tourné d'après l'EXIF
    assert img.dtype == np.float32
    # le repère rouge (haut-gauche du fichier) se retrouve en haut à droite
    top_right = img[:40, -40:].mean(axis=(0, 1))
    assert top_right[0] > 0.8 and top_right[1] < 0.05
    info = imaging.read_info(originals / "portrait.jpg")
    assert (info.width, info.height, info.kind) == (400, 600, "jpeg")
    assert info.taken_at == "2026-09-13T17:27:01" and info.camera == "Appareil Test"


def test_png_16_bits_garde_la_precision(originals):
    img = imaging.load_image(originals / "studio.png")
    assert img.shape == (700, 500, 3)
    assert len(np.unique(imaging.linear_to_srgb(img[:, 0, 0]))) > 600  # > 256 niveaux


def test_heic(originals):
    img = imaging.load_image(originals / "iphone.heic")
    assert img.shape == (480, 640, 3)
    assert imaging.read_info(originals / "iphone.heic").kind == "heic"


def test_dng_synthetique(originals):
    img = imaging.load_image(originals / "capteur.dng")
    assert img.shape == (192, 256, 3) and 0 < img.mean() < 1


@pytest.mark.parametrize("name", ["Canon_EOS_R6.CR3", "Sony_ILCE-7M3.ARW"])
def test_vrais_raw(name):
    path = DEMO_RAW / name
    if not path.exists():
        pytest.skip("RAW d'exemple absent (demo/raw-test)")
    img = imaging.load_image(path, 1024)
    assert max(img.shape[:2]) == 1024 and 0.02 < img.mean() < 0.9
    assert imaging.read_info(path).kind == "raw"


def test_apercu_reduit(originals):
    img = imaging.load_image(originals / "iphone.heic", max_size=200)
    assert max(img.shape[:2]) == 200


def test_format_refuse(originals):
    with pytest.raises(imaging.UnsupportedImage):
        imaging.load_image(originals / "notes.txt")


def test_aller_retour_srgb():
    x = np.linspace(0, 1, 1001, dtype=np.float32)
    assert np.abs(imaging.linear_to_srgb(imaging.srgb_to_linear(x)) - x).max() < 1e-5


def test_jpeg_exporte_avec_profil_srgb():
    data = imaging.encode_jpeg(np.full((10, 10, 3), 0.2, np.float32), 90)
    with Image.open(io.BytesIO(data)) as im:
        assert im.info.get("icc_profile")
