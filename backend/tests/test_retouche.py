"""Phases 3 et 4 : visages, peau, cheveux, effacement, visage et corps, fond, cadrage, tri.

Les tests qui ont besoin de vrais visages utilisent les photos de démo (dossier demo/, jamais
versionné) : ils sont sautés si elles ou les modèles manquent.
"""

from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pytest

from photoakad import background, cull, erase, faces, hair, imaging, models, pipeline, portrait, reshape
from photoakad import colormath as cm
from tests.conftest import wait_job
from photoakad.settings import (
    Background, EditSettings, Erase, EyesTeeth, FaceAdjust, GeometrySettings, Hair, Portrait, Reshape, Skin, Stroke,
)

DEMO = Path(__file__).resolve().parents[2] / "demo" / "photoshoot-studio"
need_models = pytest.mark.skipif(
    not all(models.available(k) for k in ("face", "segment", "pose")), reason="modèles absents"
)


@lru_cache(maxsize=8)
def demo(name: str, size: int = 1024) -> tuple[np.ndarray, faces.Analysis]:
    files = list(DEMO.glob(name + ".*"))
    if not files:
        pytest.skip("photo de démo absente")
    img = imaging.load_image(files[0], size)
    return img, faces.analyze(img)


def face_box(an: faces.Analysis, i: int, h: int, w: int, grow: float = 0.0) -> tuple[slice, slice]:
    x0, y0, x1, y1 = an.faces[i].box()
    dx, dy = (x1 - x0) * grow, (y1 - y0) * grow
    return (slice(max(0, int((y0 - dy) * h)), int((y1 + dy) * h)), slice(max(0, int((x0 - dx) * w)), int((x1 + dx) * w)))


# --- analyse ---------------------------------------------------------------------------
@need_models
def test_visages_trouves_de_gauche_a_droite():
    _, an = demo("IMG_0960")
    assert len(an.faces) == 2
    assert an.faces[0].center()[0] < an.faces[1].center()[0]
    _, an = demo("IMG_0886")
    assert len(an.faces) == 1 and an.faces[0].points.shape == (478, 2)
    assert an.seg is not None and an.seg.shape[2] == 6


@need_models
def test_analyse_serialisee_aller_retour():
    _, an = demo("IMG_0960")
    back = faces.Analysis.from_json(an.to_json(), an.seg)
    assert len(back.faces) == 2
    assert np.allclose(back.faces[1].points, an.faces[1].points, atol=1e-4)


# --- peau, yeux ---------------------------------------------------------------------------
@need_models
def test_retouche_neutre_par_defaut():
    img, an = demo("IMG_0886")
    assert portrait.apply_portrait(img, an, Portrait()) is img


@need_models
def test_lissage_garde_la_texture_et_reste_sur_le_visage():
    img, an = demo("IMG_0886")
    p = Portrait(everyone=FaceAdjust(skin=Skin(smooth=80, blemishes=60)))
    out = portrait.apply_portrait(img, an, p)
    h, w = img.shape[:2]
    # loin du visage : rien ne bouge
    assert np.abs(out[-40:, :40] - img[-40:, :40]).max() < 1e-6
    # sur la joue : la texture fine (grain de peau) est gardée
    f = an.faces[0].px(w, h)
    cx, cy = ((f[50] + f[205]) / 2).astype(int)
    r = max(6, int(0.06 * an.faces[0].width(w, h)))
    a = cm.luminance(img[cy - r:cy + r, cx - r:cx + r])
    b = cm.luminance(out[cy - r:cy + r, cx - r:cx + r])
    fine = lambda y: np.std(y - cv2.GaussianBlur(y, (0, 0), 1.0))  # noqa: E731
    assert fine(b) > 0.6 * fine(a)
    assert np.abs(b - a).mean() > 1e-4  # et il s'est bien passé quelque chose


@need_models
def test_cou_et_corps_suivent_le_visage_sans_griser():
    img, an = demo("IMG_0886")
    h, w = img.shape[:2]
    body = an.mask(models.BODY_SKIN, h, w) > 0.8
    sk = Skin(blemishes=60, smooth=60, even=30)
    p = Portrait(everyone=FaceAdjust(skin=sk))
    out = pipeline.render(pipeline.Source(img, analysis=an), EditSettings(portrait=p))
    assert np.abs(out - img)[body].max(-1).mean() > 2e-4  # le cou et le décolleté sont retouchés
    off = Portrait(everyone=FaceAdjust(skin=sk.model_copy(update={"body": 0})))
    out0 = pipeline.render(pipeline.Source(img, analysis=an), EditSettings(portrait=off))
    assert np.abs(out0 - img)[body].max(-1).mean() < np.abs(out - img)[body].max(-1).mean() / 3  # « Cou et corps » à 0 : le corps n'est presque pas touché

    def sat(x, m):
        lab = cm.p3_to_oklab(np.clip(x, 0, None))[m]
        return float((np.hypot(lab[:, 1], lab[:, 2]) / np.maximum(lab[:, 0], 1e-3)).mean())
    sl = face_box(an, 0, h, w)
    face = np.zeros((h, w), bool); face[sl] = True
    m = face & (an.mask(models.FACE_SKIN, h, w) > 0.8)
    assert sat(out, m) >= sat(img, m) * 0.98  # la peau ne grisaille pas
    assert sat(out, body) >= sat(img, body) * 0.98


@need_models
def test_reglages_par_personne_seulement_si_choisis():
    img, an = demo("IMG_0960")
    h, w = img.shape[:2]
    strong = FaceAdjust(skin=Skin(smooth=100, glow=100), eyes=EyesTeeth(whites=100))
    same = portrait.apply_portrait(img, an, Portrait(everyone=strong))
    for i in range(2):  # par défaut : mêmes réglages pour tous les visages
        assert np.abs(same[face_box(an, i, h, w)] - img[face_box(an, i, h, w)]).mean() > 1e-4
    only2 = Portrait(per_person=True, people={"2": strong})
    out = portrait.apply_portrait(img, an, only2)
    assert np.abs(out[face_box(an, 0, h, w)] - img[face_box(an, 0, h, w)]).max() < 1e-6
    assert np.abs(out[face_box(an, 1, h, w)] - img[face_box(an, 1, h, w)]).mean() > 1e-4


# --- cheveux ------------------------------------------------------------------------------
@need_models
def test_reflets_gris_fonces_sur_perruque_noire():
    img, an = demo("IMG_0831")
    out = hair.apply_hair(img, an, Hair(grey=100))
    m = hair.hair_mask(img, an) > 0.8
    y0, y1 = cm.luminance(img)[m], cm.luminance(out)[m]
    bright = y0 > np.percentile(y0, 95)  # les reflets
    assert y1[bright].mean() < 0.8 * y0[bright].mean()
    dark = y0 < np.percentile(y0, 40)  # le noir des cheveux ne bouge presque pas
    assert np.abs(y1[dark] - y0[dark]).mean() < 0.01


# --- effacement (LaMa) -----------------------------------------------------------------------
def _scene() -> np.ndarray:
    h, w = 384, 512
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.stack([0.55 + 0.1 * x / w, 0.5 + 0.05 * y / h, 0.45 * np.ones_like(x)], axis=2)
    img += np.random.default_rng(0).normal(0, 0.004, img.shape)
    img[180:200, 200:320] = 0.02  # « bretelle » noire
    return cm.decode(np.clip(img, 0, 1)).astype(np.float32)


def test_trait_de_pinceau_en_coordonnees_normalisees():
    s = Erase(strokes=[Stroke(points=[(0.5, 0.5)], radius=0.02)])
    m = erase.stroke_mask(s, 400, 600)
    ys, xs = np.nonzero(m > 0.5)
    assert abs(xs.mean() - 300) < 1.5 and abs(ys.mean() - 200) < 1.5
    assert 10 < xs.max() - xs.min() < 26  # diamètre ≈ 2 × 0,02 × 600


@pytest.mark.skipif(not models.available("lama"), reason="LaMa absent")
def test_effacement_remplit_et_garde_l_original():
    img = _scene()
    before = img.copy()
    s = Erase(strokes=[Stroke(points=[(195 / 512, 190 / 384), (325 / 512, 190 / 384)], radius=0.03)])
    t = time.time()
    out = erase.apply_erase(img, s, key="test-scene")
    first = time.time() - t
    assert np.array_equal(img, before)  # jamais modifié sur place
    hole = cm.encode(out[182:198, 205:315])
    around = cm.encode(img[150:170, 205:315])
    assert np.abs(hole.mean((0, 1)) - around.mean((0, 1))).max() < 0.05  # la bretelle a disparu
    assert np.abs(out[:100, :100] - img[:100, :100]).max() < 1e-6  # le reste ne bouge pas
    t = time.time()
    again = erase.apply_erase(img, s, key="test-scene")
    assert time.time() - t < first / 3 and np.allclose(again, out, atol=1e-6)  # cache


# --- visage et corps -------------------------------------------------------------------------
@need_models
def test_deformation_locale_et_neutre_par_defaut():
    img, an = demo("IMG_5649")
    assert reshape.apply_reshape(img, an, Reshape()) is img
    out = reshape.apply_reshape(img, an, Reshape(eyes=60, waist=-60))
    h, w = img.shape[:2]
    assert np.abs(out[:30, :30] - img[:30, :30]).max() < 1e-3  # coins intacts
    assert np.abs(out[face_box(an, 0, h, w)] - img[face_box(an, 0, h, w)]).mean() > 1e-3


# --- fond ------------------------------------------------------------------------------------
@need_models
def test_fond_remplace_sans_toucher_le_visage():
    img, an = demo("IMG_5649")
    out = background.apply_background(img, an, Background(replace=True, color="#c8b49b", shadows=0))
    h, w = img.shape[:2]
    m = background.background_mask(img, an) > 0.98
    target = cm.p3_to_oklab(cm.decode(portrait._hex("#c8b49b")[None, None]))[0, 0]
    got = cm.p3_to_oklab(out[m]).mean(0)
    assert np.abs(got - target).max() < 0.03
    fb = face_box(an, 0, h, w, grow=-0.2)
    assert np.abs(out[fb] - img[fb]).mean() < 0.002


# --- cadrage qui suit le visage ----------------------------------------------------------------
def test_point_oriente_comme_l_image():
    h, w = 120, 200
    img = np.zeros((h, w), np.float32)
    img[30, 50] = 1.0
    for g in (GeometrySettings(quarter_turns=1), GeometrySettings(quarter_turns=3, flip_h=True),
              GeometrySettings(angle=9, flip_h=True)):
        out = pipeline.orient(cv2.GaussianBlur(img, (0, 0), 2)[..., None].repeat(3, 2), g)[..., 0]
        py, px = np.unravel_index(np.argmax(out), out.shape)
        ex, ey, W, H = pipeline.oriented_point(50.5 / w, 30.5 / h, g, w, h)
        assert (W, H) == (out.shape[1], out.shape[0])
        assert abs(px - ex) < 2.5 and abs(py - ey) < 2.5


@need_models
def test_cadrage_place_les_yeux_au_bon_endroit():
    img, an = demo("IMG_0886")
    h, w = img.shape[:2]
    # cadre serré : il tient dans la photo, donc rien ne vient le décaler
    g = GeometrySettings(follow_face=True, aspect="4:5", face_size=70, face_y=0.4, face_x=0.5)
    r = pipeline.follow_face(g, an, w, h).crop
    assert abs((r.w * w) / (r.h * h) - 0.8) < 0.01
    eyes = (an.faces[0].points[33] + an.faces[0].points[263]) / 2
    assert abs((eyes[1] - r.y) / r.h - 0.4) < 0.02
    assert abs((eyes[0] - r.x) / r.w - 0.5) < 0.02


@need_models
def test_cadrage_garde_tous_les_visages():
    img, an = demo("IMG_0960")
    h, w = img.shape[:2]
    r = pipeline.follow_face(GeometrySettings(follow_face=True, aspect="4:5", face_size=40), an, w, h).crop
    for f in an.faces:
        x0, _, x1, _ = f.box()
        assert r.x <= x0 and x1 <= r.x + r.w


# --- tri -------------------------------------------------------------------------------------
def test_tri_floues_et_doublons():
    rng = np.random.default_rng(1)
    base = cm.decode(np.clip(rng.uniform(0.2, 0.8, (24, 32, 3)), 0, 1)).astype(np.float32)
    sharp = cv2.resize(base, (640, 480), interpolation=cv2.INTER_NEAREST)
    other = sharp[::-1, ::-1].copy()
    scores = [
        cull.score("a", sharp, None),
        cull.score("b", np.clip(sharp + rng.normal(0, 0.003, sharp.shape).astype(np.float32), 0, 1), None),
        cull.score("c", cv2.GaussianBlur(sharp, (0, 0), 6), None),
        cull.score("d", other, None),
        cull.score("e", np.roll(other, 3, axis=1), None),
    ]
    res = {s.pid: s for s in cull.cull(scores)}
    assert "floue" in res["c"].reasons and "floue" not in res["a"].reasons
    assert res["a"].group == res["b"].group >= 0  # même photo, bruit différent
    assert res["d"].group != res["a"].group
    assert sum(res[k].best for k in "ab") == 1


# --- chaîne de rendu & API ----------------------------------------------------------------------
def test_pas_d_analyse_sans_reglage_qui_en_a_besoin():
    s = EditSettings()
    assert not pipeline.needs_analysis(s)
    for upd in ({"hair": {"grey": 10}}, {"background": {"clean": 5}}, {"geometry": {"follow_face": True}},
                {"portrait": {"everyone": {"skin": {"smooth": 1}}}}, {"reshape": {"legs": 3}}):
        assert pipeline.needs_analysis(EditSettings.model_validate(upd))


def _ids(imported) -> list[str]:
    return [p["id"] for p in imported[1].values() if p["status"] == "prete"]


def test_reglages_v3_aller_retour(client, imported):
    pid = _ids(imported)[0]
    s = EditSettings.model_validate({
        "portrait": {"per_person": True, "people": {"2": {"skin": {"smooth": 40}}}},
        "erase": {"strokes": [{"points": [[0.1, 0.2], [0.3, 0.2]], "radius": 0.02}]},
        "geometry": {"follow_face": True, "aspect": "4:5"},
        "background": {"replace": True, "color": "#ddccbb"},
    })
    r = client.put(f"/api/photos/{pid}/reglages", json={"settings": s.model_dump(), "label": "Test"})
    assert r.status_code == 200
    back = client.get(f"/api/photos/{pid}").json()["settings"]
    assert back["portrait"]["people"]["2"]["skin"]["smooth"] == 40
    assert back["erase"]["strokes"][0]["radius"] == 0.02
    # aperçu : sans visage sur l'image de test, rien ne casse
    r = client.post(f"/api/photos/{pid}/apercu", json={"settings": s.model_dump(), "size": 256})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_api_visages_et_tri(client, imported):
    ids = _ids(imported)
    pid = ids[0]
    f = client.get(f"/api/photos/{pid}/visages").json()
    assert set(f) == {"available", "faces", "people"}
    job = client.post("/api/tri", json={"photo_ids": ids}).json()
    done = wait_job(client, job["id"])
    assert done["status"] == "termine"
    assert {p["pid"] for p in done["result"]["photos"]} == set(ids)


# --- invariants CIE Lab de la retouche peau -----------------------------------------------
def test_lab_conversion_conserve_forme_et_couleur():
    rng = np.random.default_rng(42)
    rgb = rng.uniform(0.08, 0.72, (24, 32, 3)).astype(np.float32)
    linear = cm.decode(rgb)
    lab = cm.p3_to_lab(linear)
    back = cm.lab_to_p3(lab)
    assert back.shape == linear.shape
    assert np.max(np.abs(back - linear)) < 2e-5


def test_retouche_peau_ne_change_pas_a_ni_b():
    rng = np.random.default_rng(7)
    encoded = rng.uniform(0.18, 0.68, (80, 80, 3)).astype(np.float32)
    skin = np.ones((80, 80), np.float32)
    settings = Skin(smooth=75, texture=0, blemishes=0, shine=0, glow=0, even=0)
    out = portrait.skin_core(encoded, skin, skin, 80.0, settings)
    before = cm.p3_to_lab(cm.decode(encoded))
    after = cm.p3_to_lab(cm.decode(out))
    assert np.max(np.abs(after[..., 1] - before[..., 1])) < 2e-3
    assert np.max(np.abs(after[..., 2] - before[..., 2])) < 2e-3
    assert np.mean(np.abs(after[..., 0] - before[..., 0])) > 1e-4


def test_decomposition_trois_bandes_reconstruit_l_original():
    rng = np.random.default_rng(11)
    L = rng.uniform(25, 75, (64, 64)).astype(np.float32)
    hard = np.ones_like(L)
    low, middle, fine = portrait._bands(L, hard, 64.0)
    reconstructed = low + middle + fine
    assert np.allclose(reconstructed, L, atol=1e-5)
    # La bande fine est conservée à l'identique par le principe de recomposition.
    assert np.std(fine) > 0
