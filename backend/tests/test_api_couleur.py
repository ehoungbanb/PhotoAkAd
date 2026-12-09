"""Phase 2 : routes de l'API (couleur, HDR, harmonisation, LUT, export)."""

import io
import json

import numpy as np
import pytest
from PIL import Image

from photoakad import apple
from photoakad import colormath as cm

from .conftest import tree_hashes, wait_job
from .test_couleur import _cube


def test_infos_et_dossier_d_export_par_defaut(client, imported):
    info = client.get("/api/info").json()
    assert "light" in info["modules"] and "base" not in info["modules"] and len(info["hues"]) == 8
    coll = client.get("/api/collections").json()[0]
    assert coll["export_dir"].endswith(f"Exports/{coll['name']}")


def test_avant_entier_sans_recadrage(client, imported):
    _, photos = imported
    pid = photos["portrait.jpg"]["id"]  # 400 × 600
    s = client.get(f"/api/photos/{pid}").json()["settings"]
    s["geometry"]["aspect"] = "1:1"
    body = {"settings": s, "size": 600}
    after = Image.open(io.BytesIO(client.post(f"/api/photos/{pid}/apercu", json=body).content))
    before = Image.open(io.BytesIO(client.post(f"/api/photos/{pid}/apercu", json={**body, "avant": True}).content))
    whole = Image.open(io.BytesIO(client.post(
        f"/api/photos/{pid}/apercu", json={**body, "avant": True, "entier": True}).content))
    assert after.size == before.size == (400, 400)  # rideau : même cadre
    assert whole.size == (400, 600)  # côte à côte : la photo d'origine entière
    assert "Display P3" in Image.open(io.BytesIO(client.get(f"/api/photos/{pid}/apercu").content)).info.get(
        "icc_profile", b"").decode("latin-1")


def test_balance_auto_et_pipette(client, imported):
    _, photos = imported
    pid = photos["portrait.jpg"]["id"]
    auto = client.post(f"/api/photos/{pid}/balance-auto").json()
    assert set(auto) == {"temperature", "tint"}
    s = client.get(f"/api/photos/{pid}").json()["settings"]
    pick = client.post(f"/api/photos/{pid}/pipette", json={"settings": s, "x": 0.5, "y": 0.5}).json()
    assert -100 <= pick["temperature"] <= 100 and -100 <= pick["tint"] <= 100


def test_harmoniser_le_lot(client, tmp_path):
    d = tmp_path / "studio"
    d.mkdir()
    rng = np.random.default_rng(1)
    for i, cast in enumerate([(1.0, 0.97, 0.9), (0.92, 0.97, 1.05), (1.05, 1.0, 0.85)]):
        img = np.full((240, 180, 3), 0.82, np.float32)
        img[80:240, 55:125] = (0.45, 0.26, 0.19)
        img = np.clip(img * np.array(cast) + rng.normal(0, 0.004, img.shape), 0, 1)
        Image.fromarray((cm.encode(img) * 255).astype(np.uint8)).save(d / f"pose_{i}.png")
    res = client.post("/api/collections/import", json={"path": str(d)}).json()
    wait_job(client, res["job"]["id"])
    ids = [p["id"] for p in client.get(f"/api/collections/{res['collection_id']}/photos").json()]
    out = client.post("/api/harmoniser", json={"reference_id": ids[0], "photo_ids": ids}).json()
    assert out["reference"]["fiable"] and len(out["results"]) == 2
    assert all(r["ecart"] < 1.0 and r["fiable"] for r in out["results"])
    hist = client.get(f"/api/photos/{ids[1]}").json()["history"]
    assert hist[-1]["label"] == "Harmonisé sur pose_0.png"


def test_preset_blanc_casse_cale_le_fond(client, tmp_path):
    d = tmp_path / "studio2"
    d.mkdir()
    img = np.full((240, 180, 3), 0.9, np.float32) * np.array([0.95, 1.0, 1.08], np.float32)
    img[80:240, 55:125] = (0.45, 0.26, 0.19)
    Image.fromarray((cm.encode(np.clip(img, 0, 1)) * 255).astype(np.uint8)).save(d / "froid.png")
    res = client.post("/api/collections/import", json={"path": str(d)}).json()
    wait_job(client, res["job"]["id"])
    pid = client.get(f"/api/collections/{res['collection_id']}/photos").json()[0]["id"]
    out = client.post("/api/appliquer", json={"preset_id": "blanc-casse-chaud-studio", "photo_ids": [pid]}).json()
    assert out["fond"][0]["ecart"] < 1.5
    s = client.get(f"/api/photos/{pid}").json()["settings"]
    assert s["wb"]["temperature"] > 0  # fond froid réchauffé
    assert s["color"]["hsl"]["rouge"]["sat"] == 20 and s["color"]["hsl"]["vert"]["sat"] == 22


def test_lut_import_et_rendu(client, imported, tmp_path):
    f = tmp_path / "Noir et blanc.cube"
    f.write_text(_cube(9, lambda r, g, b: (0.3 * r + 0.59 * g + 0.11 * b,) * 3))
    lut = client.post("/api/luts", json={"path": str(f)}).json()
    assert [x["name"] for x in client.get("/api/luts").json()] == ["Noir et blanc"]
    _, photos = imported
    pid = photos["iphone.heic"]["id"]
    s = client.get(f"/api/photos/{pid}").json()["settings"]
    s["look"] = {"lut_id": lut["id"], "lut_name": lut["name"], "amount": 100}
    data = client.post(f"/api/photos/{pid}/apercu", json={"settings": s, "size": 256}).content
    arr = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(float)
    assert np.abs(arr[..., 0] - arr[..., 2]).mean() < 4  # devenu gris
    assert client.post("/api/luts", json={"path": str(tmp_path / "rien.cube")}).status_code == 400


def test_export_heic_srgb_et_png16_avec_profil(client, imported, originals, tmp_path):
    avant = tree_hashes(originals)
    _, photos = imported
    ids = [p["id"] for p in photos.values()]
    job = wait_job(client, client.post("/api/export", json={"photo_ids": ids, "options": {
        "dest": str(tmp_path / "heic"), "format": "heic", "space": "srgb", "long_edge": 256}}).json()["id"])
    assert job["status"] == "termine" and job["failed"] == 0, job
    for f in job["result"]["files"]:
        with Image.open(f) as im:
            assert f.endswith(".heic") and max(im.size) <= 256
            assert b"sRGB" in im.info.get("icc_profile", b"")
    job = wait_job(client, client.post("/api/export", json={"photo_ids": [photos["studio.png"]["id"]], "options": {
        "dest": str(tmp_path / "png"), "format": "png", "png_bits": 16}}).json()["id"])
    with Image.open(job["result"]["files"][0]) as im:
        assert b"Display P3" in im.info.get("icc_profile", b"")
    assert tree_hashes(originals) == avant


@pytest.mark.skipif(not apple.available(), reason="Core Image indisponible")
def test_import_et_export_hdr(client, tmp_path):
    d = tmp_path / "iphone"
    d.mkdir()
    sdr = np.full((300, 200, 3), 0.25, np.float32)
    sdr[:100] = 0.95  # ciel
    hdr = sdr.copy()
    hdr[:100] *= 3.0
    (d / "IMG_0001.HEIC").write_bytes(apple.encode(sdr, hdr, "heic", 95))
    res = client.post("/api/collections/import", json={"path": str(d)}).json()
    wait_job(client, res["job"]["id"])
    pid = client.get(f"/api/collections/{res['collection_id']}/photos").json()[0]["id"]
    assert client.get(f"/api/photos/{pid}/source").json()["hdr"] is True
    s = client.get(f"/api/photos/{pid}").json()["settings"]
    preview = client.post(f"/api/photos/{pid}/apercu", json={"settings": s, "size": 300, "hdr": True}).content
    assert len(preview) > 1000
    job = wait_job(client, client.post("/api/export", json={"photo_ids": [pid], "options": {
        "dest": str(tmp_path / "out"), "format": "jpeg", "hdr": True}}).json()["id"])
    from photoakad import imaging

    back = imaging.decode_image(job["result"]["files"][0])
    assert back.gain is not None and back.gain[:80].mean() > 2.0 and back.gain[150:].mean() < 1.3
    sdr_job = wait_job(client, client.post("/api/export", json={"photo_ids": [pid], "options": {
        "dest": str(tmp_path / "sdr"), "format": "jpeg", "hdr": False}}).json()["id"])
    assert imaging.decode_image(sdr_job["result"]["files"][0]).gain is None


def test_reglages_v1_relus_et_migres(client, imported):
    _, photos = imported
    pid = photos["portrait.jpg"]["id"]
    lib = client.app_state.catalog.paths.edits / f"{pid}.json"
    v1 = {"version": 1, "base": {"exposure": 50, "contrast": 0, "temperature": 0, "tint": 0, "saturation": 0},
          "geometry": {"angle": 0, "quarter_turns": 0, "flip_h": False, "aspect": "original", "crop": None}}
    doc = {"format": "photoakad-reglages", "photo_id": pid, "original": {}, "settings": v1,
           "history": [{"label": "Original", "at": "x", "settings": v1}], "cursor": 0}
    lib.write_text(json.dumps(doc))
    s = client.get(f"/api/photos/{pid}").json()["settings"]
    assert s["version"] == 3 and s["light"]["exposure"] == 1.0
