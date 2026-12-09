"""Phase 2 : moteur couleur, HDR, RAW, LUT, cohérence du lot."""

import io

import numpy as np
import pytest
from PIL import ImageCms

from photoakad import adjust, apple, autocolor, imaging, luts, pipeline, rawprofile
from photoakad import colormath as cm
from photoakad.settings import (
    Color, Curves, Detail, EditSettings, Grading, Grain, HueAdjust, Light, Tone, WhiteBalance,
)

from .conftest import DEMO_RAW


def patch(rgb, size=(32, 32)) -> np.ndarray:
    return np.full((*size, 3), rgb, np.float32)


def chroma(img) -> float:
    lab = cm.p3_to_oklab(img)
    return float(np.hypot(lab[..., 1], lab[..., 2]).mean())


@pytest.fixture(scope="module")
def scene() -> np.ndarray:
    """Scène de test : dégradé de gris + aplats colorés + texture fine (P3 linéaire)."""
    h, w = 360, 540
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.repeat((x / w)[..., None], 3, axis=2) ** 2.2
    colors = [(0.6, 0.05, 0.04), (0.55, 0.25, 0.12), (0.05, 0.4, 0.06), (0.05, 0.08, 0.5), (0.5, 0.32, 0.24)]
    for i, c in enumerate(colors):
        img[200:280, 20 + i * 100: 100 + i * 100] = c
    img[300:340] += (0.04 * np.sin(x[300:340] * 1.3) * np.sin(y[300:340] * 1.1))[..., None]
    return np.clip(img, 0, 1)


# --- espaces de couleur ------------------------------------------------------------

def test_profil_icc_p3_valide_et_equivalent_a_apple():
    prof = ImageCms.ImageCmsProfile(io.BytesIO(cm.icc_profile("p3")))
    assert "Display P3" in ImageCms.getProfileDescription(prof)
    lin = cm.mat(np.array([[[1, 0, 0]]], np.float32), cm.SRGB_TO_P3)
    assert np.allclose(lin[0, 0], [0.8225, 0.0332, 0.0171], atol=2e-3)  # rouge sRGB vu en P3


def test_courbes_de_transfert_reversibles():
    v = np.linspace(-0.5, 4, 10001).astype(np.float32)
    assert np.abs(cm.decode(cm.encode(v)) - v).max() < 1e-5


def test_hors_gamme_ramene_sans_changer_la_teinte():
    px = np.array([[[1.6, 0.4, 0.1], [-0.05, 0.5, 0.3]]], np.float32)
    out = cm.fit_gamut(px)
    assert out.min() >= 0 and out.max() <= 1
    h_in = np.degrees(np.arctan2(*cm.p3_to_oklab(px)[..., 2:0:-1].transpose(2, 0, 1)))
    h_out = np.degrees(np.arctan2(*cm.p3_to_oklab(out)[..., 2:0:-1].transpose(2, 0, 1)))
    assert np.abs(((h_in - h_out) + 180) % 360 - 180).max() < 6


# --- balance des blancs --------------------------------------------------------------

def test_balance_neutre_est_l_identite():
    assert np.allclose(adjust.wb_matrix(0.0, 0.0), np.eye(3), atol=1e-5)


def test_pipette_neutralise_une_dominante():
    gris_chaud = np.array([0.5, 0.42, 0.3], np.float32)
    t, g = autocolor.neutral_wb(gris_chaud)
    out = adjust.wb_matrix(t, g) @ gris_chaud
    lab = cm.p3_to_lab(out.reshape(1, 3))[0]
    assert t < 0 and abs(lab[1]) < 0.5 and abs(lab[2]) < 0.5


def test_balance_auto_sur_fond_blanc_teinte(scene):
    img = scene.copy()
    img[:150] = 0.85  # fond clair
    cast = img * np.array([1.0, 0.93, 0.78], np.float32)  # lumière chaude
    t, g = autocolor.auto_wb(cast)
    fixed = cm.mat(cast, adjust.wb_matrix(t, g))
    lab = cm.p3_to_lab(fixed[:150].reshape(-1, 3).mean(axis=0).reshape(1, 3))[0]
    assert abs(lab[1]) < 1.5 and abs(lab[2]) < 1.5


# --- lumière ----------------------------------------------------------------------------

def test_hautes_lumieres_et_ombres_sont_selectives(scene):
    dark, bright = scene[:100, 30:60], scene[:100, -60:-30]
    out = pipeline.render(scene, EditSettings(light=Light(highlights=-80)))
    assert out[:100, -60:-30].mean() < bright.mean() * 0.95
    assert abs(out[:100, 30:60].mean() - dark.mean()) < 0.01
    out = pipeline.render(scene, EditSettings(light=Light(shadows=80)))
    assert out[:100, 60:120].mean() > scene[:100, 60:120].mean() * 1.15
    assert abs(out[:100, -40:].mean() - scene[:100, -40:].mean()) < 0.03


def test_contraste_garde_le_gris_moyen():
    gris = patch(cm.decode(np.float32(0.46)))
    out = pipeline.render(gris, EditSettings(light=Light(contrast=80)))
    assert abs(float(cm.encode(out).mean()) - 0.46) < 0.01


def test_noirs_et_blancs():
    ramp = np.repeat(np.linspace(0.001, 1, 256, dtype=np.float32)[None, :, None], 3, axis=2)
    lifted = pipeline.render(ramp, EditSettings(light=Light(blacks=60)))
    assert lifted[0, 5].mean() > ramp[0, 5].mean() and abs(lifted[0, 200].mean() - ramp[0, 200].mean()) < 0.02
    whiter = pipeline.render(ramp, EditSettings(light=Light(whites=60)))
    assert whiter[0, 230].mean() > ramp[0, 230].mean() and abs(whiter[0, 30].mean() - ramp[0, 30].mean()) < 0.005


# --- couleur ---------------------------------------------------------------------------

def test_tsl_ne_touche_que_la_teinte_choisie():
    rouge, bleu = patch((0.6, 0.05, 0.04)), patch((0.05, 0.08, 0.5))
    s = EditSettings(color=Color(hsl={"rouge": HueAdjust(sat=80)}))
    assert chroma(pipeline.render(rouge, s)) > chroma(rouge) * 1.2
    assert abs(chroma(pipeline.render(bleu, s)) - chroma(bleu)) < 1e-3
    gris = patch((0.3, 0.3, 0.3))
    assert np.allclose(pipeline.render(gris, s), gris, atol=1e-4)  # les gris ne bougent pas


def test_vibrance_epargne_la_peau():
    peau, bleu = patch((0.55, 0.3, 0.2)), patch((0.15, 0.2, 0.45))
    s = EditSettings(color=Color(vibrance=80))
    gain_peau = chroma(pipeline.render(peau, s)) / chroma(peau)
    gain_bleu = chroma(pipeline.render(bleu, s)) / chroma(bleu)
    assert gain_bleu > gain_peau > 1.0


def test_courbe_monotone_et_identite(scene):
    lut = adjust.monotone_curve([(0, 0), (0.3, 0.6), (0.35, 0.4), (1, 1)])
    assert np.all(np.diff(lut) >= -1e-6)
    assert np.array_equal(pipeline.render(scene, EditSettings(curves=Curves())), np.clip(scene, 0, 1))
    up = pipeline.render(scene, EditSettings(curves=Curves(rgb=[(0, 0), (0.5, 0.65), (1, 1)])))
    assert up.mean() > scene.mean()


def test_etalonnage_teinte_les_ombres_plus_que_les_lumieres():
    ramp = np.repeat(np.linspace(0.005, 0.9, 256, dtype=np.float32)[None, :, None], 3, axis=2)
    s = EditSettings(grading=Grading(shadows=Tone(hue=220, sat=80)))
    out = pipeline.render(ramp, s)
    b = cm.p3_to_lab(out[0])[..., 2]
    assert b[20] < -3 and abs(b[240]) < abs(b[20]) / 3


# --- LUT ---------------------------------------------------------------------------------

def _cube(n: int, fn) -> str:
    rows = [f"LUT_3D_SIZE {n}"]
    for b in range(n):
        for g in range(n):
            for r in range(n):
                rows.append(" ".join(f"{v:.6f}" for v in fn(r / (n - 1), g / (n - 1), b / (n - 1))))
    return "\n".join(rows)


def test_lut_identite_et_inversion(scene, tmp_path):
    table, lo, hi = luts.parse_cube(_cube(17, lambda r, g, b: (r, g, b)))
    srgb_scene = cm.mat(scene, cm.SRGB_TO_P3)  # dans la gamme sRGB
    out = luts.apply_lut(srgb_scene, table, lo, hi, 100)
    assert np.abs(cm.encode(out) - cm.encode(srgb_scene)).max() < 2e-3
    table, lo, hi = luts.parse_cube(_cube(9, lambda r, g, b: (1 - r, 1 - g, 1 - b)))
    out = luts.apply_lut(patch((1.0, 1.0, 1.0)), table, lo, hi, 100)
    assert out.max() < 0.01
    with pytest.raises(luts.LutError):
        luts.parse_cube("LUT_3D_SIZE 4\n0 0 0\n")
    store = luts.Luts(tmp_path / "luts")
    f = tmp_path / "Mon look.cube"
    f.write_text(_cube(5, lambda r, g, b: (r, g, b)))
    meta = store.add(f)
    assert meta["name"] == "Mon look" and store.table(meta["id"]) is not None and f.exists()


# --- détail et grain : l'aperçu réduit ressemble à l'export --------------------------------

@pytest.mark.parametrize("s", [
    EditSettings(detail=Detail(sharpen=80, masking=30)),
    EditSettings(detail=Detail(noise=60, color_noise=60)),
    EditSettings(light=Light(highlights=-60, shadows=50)),
])
def test_apercu_fidele_pour_les_filtres(scene, s):
    big = cv2_resize(scene, 2)
    full = pipeline.render(big, s)
    small = pipeline.render(scene, s)
    down = cv2_resize(full, 0.5)
    diff = np.abs(cm.encode(down) - cm.encode(small))
    assert diff.mean() < 0.02


def test_grain_meme_aspect_a_l_apercu_et_a_l_export():
    gris = patch((0.18, 0.18, 0.18), (300, 400))
    s = EditSettings(grain=Grain(amount=50, size=40))
    small = cm.encode(pipeline.render(gris, s)) - cm.encode(gris)
    big = cm.encode(pipeline.render(cv2_resize(gris, 2), s)) - cm.encode(cv2_resize(gris, 2))
    ratio = float(np.std(cv2_resize(big, 0.5)) / np.std(small))
    assert 0.7 < ratio < 1.4


def cv2_resize(img, f):
    import cv2

    return cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)


def test_nettete_augmente_le_micro_contraste(scene):
    out = pipeline.render(scene, EditSettings(detail=Detail(sharpen=100)))
    assert np.std(np.diff(cm.encode(out[300:340]), axis=1)) > np.std(np.diff(cm.encode(scene[300:340]), axis=1))


def test_grain_deterministe(scene):
    s = EditSettings(grain=Grain(amount=40))
    assert np.array_equal(pipeline.render(scene, s), pipeline.render(scene, s))


# --- migration ----------------------------------------------------------------------------

def test_migration_des_reglages_phase_1():
    v1 = {"version": 1, "base": {"exposure": -4, "contrast": 18, "temperature": 6, "tint": 2, "saturation": -12},
          "geometry": {"aspect": "4:5"}}
    s = EditSettings.model_validate(v1)
    assert s.version == 3 and s.light.exposure == pytest.approx(-0.08) and s.light.contrast == 18
    assert s.wb == WhiteBalance(temperature=6, tint=2) and s.color.saturation == -12 and s.geometry.aspect == "4:5"


# --- cache et HDR ------------------------------------------------------------------------------

def test_cache_heic_10_bits_fidele(scene):
    back = imaging.decode_proxy(imaging.encode_proxy(scene))
    assert np.abs(cm.encode(back) - cm.encode(scene)).mean() < 2 / 255
    gain = np.exp2(np.linspace(-1, 3, 400, dtype=np.float32)).reshape(20, 20)
    assert np.abs(np.log2(imaging.decode_gain(imaging.encode_gain(gain))) - np.log2(gain)).max() < 0.02


@pytest.fixture(scope="module")
def hdr_file(tmp_path_factory, scene):
    if not apple.available():
        pytest.skip("Core Image indisponible")
    d = tmp_path_factory.mktemp("hdr")
    sdr = np.clip(scene, 0, 1)
    hdr = sdr * (1 + 2.5 * (cm.luminance(sdr) > 0.6))[..., None]  # les clairs brillent 3,5×
    f = d / "hdr.heic"
    f.write_bytes(apple.encode(sdr, hdr, "heic", 95))
    return f


def test_carte_de_gain_lue_puis_conservee_apres_retouche(hdr_file, tmp_path):
    dec = imaging.decode_image(hdr_file)
    assert dec.gain is not None and np.percentile(dec.gain, 99) > 2.5
    out = pipeline.render_full(pipeline.Source(dec.image, dec.gain, "heic"), EditSettings(light=Light(contrast=20)))
    hdr = out.hdr()
    f = tmp_path / "retouche.jpg"
    f.write_bytes(apple.encode(out.image, hdr, "jpeg", 92))
    back = imaging.decode_image(f)
    assert back.gain is not None
    p99_in = np.percentile(cm.luminance(hdr), 99.5)
    p99_out = np.percentile(cm.luminance(back.image * back.gain[..., None]), 99.5)
    assert abs(p99_out / p99_in - 1) < 0.08


# --- RAW -----------------------------------------------------------------------------------------

@pytest.mark.skipif(not DEMO_RAW.is_dir(), reason="RAW de démo absents")
def test_profil_auto_proche_du_jpeg_de_l_appareil():
    for f in sorted(DEMO_RAW.glob("*.[CA]R[3W]")):
        img = rawprofile.decode_raw(f, 1024)
        fit = rawprofile.fit(img, rawprofile.embedded_preview(f))
        assert fit is not None and fit["de_auto"] < 3.5 and fit["de_auto"] < fit["de_standard"]


def test_profils_raw_monotones():
    for name in ("neutre", "standard", "vif", "portrait"):
        ys = [p[1] for p in rawprofile.builtin(name)["curve"]]
        assert all(b >= a for a, b in zip(ys, ys[1:])) and ys[-1] > 0.9


# --- cohérence du lot -------------------------------------------------------------------------------

def studio(cast, subject=(0.45, 0.25, 0.18), expo=1.0):
    img = np.full((200, 150, 3), 0.8, np.float32)
    img[60:200, 45:105] = subject
    return np.clip(img * np.array(cast, np.float32) * expo, 0, 1)


def _render(img, st):
    return np.clip(pipeline.apply_color_modules(img, st), 0, 1)


def test_fond_identique_sur_tout_le_lot():
    ref = studio((1.0, 0.97, 0.9))
    bg = autocolor.find_background(ref)
    assert bg.reliable and 0.6 < bg.coverage < 0.8
    target = autocolor.bg_lab(ref, bg)
    for cast, expo in [((0.9, 0.97, 1.05), 0.8), ((1.05, 1.0, 0.85), 1.1)]:
        other = studio(cast, expo=expo)
        out, de, bg2 = autocolor.match_background(other, EditSettings(), target, _render)
        assert de < 1.0 and bg2.reliable


def test_cible_blanc_casse_chaud():
    from photoakad.presets import BUILTIN

    preset = BUILTIN[0]
    src = studio((0.95, 1.0, 1.08))
    base = EditSettings.model_validate({**EditSettings().model_dump(), **preset["modules"]})
    out, de, _ = autocolor.match_background(
        src, base, preset["target"]["background_lab"], _render, tuple(preset["target"]["keys"])
    )
    lab = autocolor.bg_lab(_render(src, out), autocolor.find_background(src))
    assert de < 1.5 and 94.5 < lab[0] < 97.5 and 2.5 < lab[2] < 5.5


def test_calage_du_fond_respecte_les_bornes_des_curseurs():
    """Fond trop sombre pour la cible : on s'arrête aux bornes, sans erreur."""
    src = studio((1, 1, 1), expo=0.35)
    out, de, _ = autocolor.match_background(src, EditSettings(), [96, 0.6, 4], _render, ("wb.temperature", "wb.tint", "light.whites"))
    assert -100 <= out.light.whites <= 100 and de >= 0


def test_un_fond_colore_n_est_pas_blanchi():
    """Fond rouge : le preset « blanc cassé » ne le recale pas, la photo est signalée."""
    src = studio((1, 1, 1))
    src[:] = np.array([0.6, 0.05, 0.04], np.float32)  # tout le fond rouge
    src[20:40, 20:40] = 0.2
    st = EditSettings()
    out, de, bg = autocolor.match_background(src, st, [96, 0.6, 4], _render, ("wb.temperature", "wb.tint", "light.whites"))
    assert not bg.compatible and not bg.reliable
    assert out == st and de > 25


def test_calage_ne_brule_pas_un_fond_en_degrade():
    """Fond en dégradé (sombre en haut, clair en bas) : le calage s'arrête avant de brûler le bas."""
    img = studio((1, 1, 1))
    ramp = np.linspace(0.45, 0.95, img.shape[0], dtype=np.float32)[:, None, None]
    img = np.where(img == 0.8, ramp * np.ones_like(img), img).astype(np.float32)
    out, _, bg = autocolor.match_background(img, EditSettings(), [96, 0.6, 4], _render, ("wb.temperature", "wb.tint", "light.whites"))
    assert autocolor._blown(_render(autocolor.small(img), out), bg) <= autocolor.BLOWN_MAX + 1e-6


def test_sans_fond_visible_on_ne_touche_a_rien():
    """Gros plan sans fond : les réglages du preset restent tels quels, la photo est signalée."""
    rng = np.random.default_rng(3)
    img = rng.uniform(0.05, 0.5, (200, 150, 3)).astype(np.float32)  # aucune zone claire et unie
    st = EditSettings()
    out, _, bg = autocolor.match_background(img, st, [96, 0.6, 4], _render, ("wb.temperature", "wb.tint", "light.whites"))
    assert not bg.reliable and out == st
