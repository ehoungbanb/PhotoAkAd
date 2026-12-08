import numpy as np
import pytest

from photoakad import imaging, pipeline
from photoakad.settings import BaseSettings, CropRect, EditSettings, GeometrySettings, merge_modules

from .conftest import gradient


@pytest.fixture
def img() -> np.ndarray:
    return imaging.srgb_to_linear(gradient(900, 600).astype(np.float32) / 255.0)


def test_reglages_neutres_ne_changent_rien(img):
    assert np.array_equal(pipeline.render(img, EditSettings()), np.clip(img, 0, 1))


def test_exposition_plus_un_il_double_la_lumiere(img):
    s = EditSettings(base=BaseSettings(exposure=50))
    dark = img * 0.3
    out = pipeline.render(dark, s)
    assert np.allclose(out, np.clip(dark * 2, 0, 1), atol=1e-5)


def test_saturation_zero_donne_du_gris(img):
    out = pipeline.render(img, EditSettings(base=BaseSettings(saturation=-100)))
    assert np.abs(out[..., 0] - out[..., 1]).max() < 1e-4


def test_temperature_rechauffe(img):
    out = pipeline.render(img, EditSettings(base=BaseSettings(temperature=60)))
    assert out[..., 0].mean() > img[..., 0].mean() and out[..., 2].mean() < img[..., 2].mean()


def test_rendu_deterministe(img):
    s = EditSettings(base=BaseSettings(exposure=12, contrast=30, saturation=-20, temperature=-15, tint=8))
    assert np.array_equal(pipeline.render(img, s), pipeline.render(img, s))


@pytest.mark.parametrize("aspect,ratio", [("1:1", 1), ("4:5", 0.8), ("9:16", 9 / 16), ("16:9", 16 / 9)])
def test_formats_imposes(img, aspect, ratio):
    out = pipeline.render(img, EditSettings(geometry=GeometrySettings(aspect=aspect)))
    h, w = out.shape[:2]
    assert abs(w / h - ratio) < 0.01


def test_recadrage_libre(img):
    g = GeometrySettings(aspect="libre", crop=CropRect(x=0.1, y=0.2, w=0.5, h=0.5))
    out = pipeline.render(img, EditSettings(geometry=g))
    assert out.shape[:2] == (300, 450)


def test_redressement_sans_coin_vide():
    flat = np.full((400, 600, 3), 0.5, np.float32)
    out = pipeline.render(flat, EditSettings(geometry=GeometrySettings(angle=12)))
    assert out.shape == flat.shape and out.min() > 0.49


def test_quart_de_tour(img):
    out = pipeline.render(img, EditSettings(geometry=GeometrySettings(quarter_turns=1)))
    assert out.shape[:2] == (900, 600)


def test_apercu_fidele_au_rendu_final(img):
    """L'aperçu réduit et l'export pleine résolution donnent la même image."""
    s = EditSettings(
        base=BaseSettings(exposure=20, contrast=25, saturation=15, temperature=10),
        geometry=GeometrySettings(aspect="4:5", angle=3),
    )
    full = pipeline.render(img, s)
    small = pipeline.render(imaging.resize_max(img, 300), s)
    full_small = imaging.resize_max(full, max(small.shape[:2]))
    assert abs(full_small.shape[0] - small.shape[0]) <= 1 and abs(full_small.shape[1] - small.shape[1]) <= 1
    h, w = min(full_small.shape[0], small.shape[0]), min(full_small.shape[1], small.shape[1])
    diff = np.abs(imaging.linear_to_srgb(full_small[:h, :w]) - imaging.linear_to_srgb(small[:h, :w]))
    assert diff.mean() < 0.02


def test_format_reseau_centre(img):
    out = pipeline.social_crop(img, "9:16")
    assert abs(out.shape[1] / out.shape[0] - 9 / 16) < 0.01 and out.shape[0] == 600


def test_synchro_ne_copie_que_les_modules_choisis():
    cible = EditSettings(base=BaseSettings(exposure=-10), geometry=GeometrySettings(aspect="1:1"))
    source = EditSettings(base=BaseSettings(exposure=40, saturation=20), geometry=GeometrySettings(aspect="9:16"))
    out = merge_modules(cible, source, ["base"])
    assert out.base == source.base and out.geometry == cible.geometry
    with pytest.raises(ValueError):
        merge_modules(cible, source, ["inconnu"])
