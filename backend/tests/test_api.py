"""Parcours complet par l'API : import, réglages, historique, presets, synchro, export."""

import io
import json

import numpy as np
from PIL import Image

from photoakad import imaging, pipeline
from photoakad.settings import EditSettings

from .conftest import tree_hashes, wait_job

REGLAGE = {
    "light": {"exposure": 0.5, "contrast": 20},
    "color": {"saturation": 10},
    "wb": {"temperature": 15, "tint": 0},
}


def settings(**over) -> dict:
    s = EditSettings().model_dump()
    for k, v in over.items():
        s[k].update(v)
    return s


def test_import_ignore_fichiers_caches_et_non_images(imported):
    _, photos = imported
    assert sorted(photos) == ["capteur.dng", "iphone.heic", "portrait.jpg", "studio.png"]
    assert all(p["status"] == "prete" and p["sha256"] for p in photos.values())
    assert photos["portrait.jpg"]["width"] == 400 and photos["portrait.jpg"]["height"] == 600


def test_reimport_ne_cree_pas_de_doublon(client, imported, originals):
    cid, _ = imported
    # nouvel import du même dossier = nouvelle collection, mais pas de doublon dans la première
    assert len(client.get(f"/api/collections/{cid}/photos").json()) == 4


def test_vignettes_et_apercus(client, imported):
    _, photos = imported
    pid = photos["iphone.heic"]["id"]
    for url in (f"/api/photos/{pid}/vignette", f"/api/photos/{pid}/apercu", f"/api/photos/{pid}/apercu?avant=true",
                f"/api/photos/{pid}/apercu?size=0"):
        r = client.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg", url
    live = client.post(f"/api/photos/{pid}/apercu", json={"settings": settings(**REGLAGE), "size": 512})
    with Image.open(io.BytesIO(live.content)) as im:
        assert max(im.size) == 512


def test_reglages_historique_annuler_retablir(client, imported):
    _, photos = imported
    pid = photos["portrait.jpg"]["id"]
    a = client.put(f"/api/photos/{pid}/reglages", json={"settings": settings(light={"exposure": 0.1}), "label": "Exposition"}).json()
    b = client.put(f"/api/photos/{pid}/reglages", json={"settings": settings(light={"exposure": 0.3}), "label": "Exposition"}).json()
    assert [h["label"] for h in b["history"]] == ["Original", "Exposition", "Exposition"]
    undo = client.post(f"/api/photos/{pid}/historique", json={"step": -1}).json()
    assert undo["settings"]["light"]["exposure"] == 0.1 and undo["cursor"] == 1
    redo = client.post(f"/api/photos/{pid}/historique", json={"step": 1}).json()
    assert redo["settings"]["light"]["exposure"] == 0.3
    orig = client.post(f"/api/photos/{pid}/historique", json={"to": 0}).json()
    assert orig["settings"] == EditSettings().model_dump()
    assert a["revision"] < b["revision"]


def test_fichier_de_reglages_rejouable(client, imported, originals):
    _, photos = imported
    pid = photos["studio.png"]["id"]
    client.put(f"/api/photos/{pid}/reglages", json={"settings": settings(**REGLAGE, geometry={"aspect": "4:5"})})
    doc = client.get(f"/api/photos/{pid}/reglages.json").json()
    assert doc["format"] == "photoakad-reglages" and doc["original"]["sha256"] == photos["studio.png"]["sha256"]
    # rejoué sans l'application : original + JSON suffisent
    out = pipeline.render(imaging.load_image(doc["original"]["path"]), EditSettings.model_validate(doc["settings"]))
    assert abs(out.shape[1] / out.shape[0] - 0.8) < 0.01
    # le fichier est bien du JSON lisible sur disque
    lib = client.app_state.catalog.paths.edits / f"{pid}.json"
    assert json.loads(lib.read_text("utf-8"))["settings"]["light"]["exposure"] == 0.5


def test_preset_puis_application_module_par_module(client, imported):
    _, photos = imported
    ref = photos["portrait.jpg"]["id"]
    client.put(f"/api/photos/{ref}/reglages", json={"settings": settings(**REGLAGE, geometry={"aspect": "1:1"})})
    preset = client.post("/api/presets", json={"name": "Studio chaud", "photo_id": ref, "modules": ["light", "color", "wb"]}).json()
    assert sorted(preset["modules"]) == ["color", "light", "wb"]
    assert [p["name"] for p in client.get("/api/presets").json()] == ["Blanc cassé chaud studio", "Studio chaud"]

    others = [photos[n]["id"] for n in ("iphone.heic", "studio.png")]
    client.put(f"/api/photos/{others[0]}/reglages", json={"settings": settings(geometry={"aspect": "9:16"})})
    res = client.post("/api/appliquer", json={"preset_id": preset["id"], "photo_ids": others}).json()
    assert sorted(res["modules"]) == ["color", "light", "wb"]
    s0 = client.get(f"/api/photos/{others[0]}").json()["settings"]
    assert s0["light"]["exposure"] == 0.5 and s0["geometry"]["aspect"] == "9:16"  # géométrie conservée
    client.delete(f"/api/presets/{preset['id']}")
    assert [p["id"] for p in client.get("/api/presets").json()] == ["blanc-casse-chaud-studio"]
    assert client.delete("/api/presets/blanc-casse-chaud-studio").status_code == 400  # fourni, non supprimable


def test_synchro_depuis_une_photo_de_reference(client, imported):
    _, photos = imported
    ref = photos["portrait.jpg"]["id"]
    client.put(f"/api/photos/{ref}/reglages", json={"settings": settings(**REGLAGE, geometry={"aspect": "4:5"})})
    targets = [p["id"] for p in photos.values()]
    res = client.post("/api/appliquer", json={"source_id": ref, "photo_ids": targets, "modules": ["geometry"]}).json()
    assert ref not in res["updated"] and len(res["updated"]) == 3
    for pid in res["updated"]:
        d = client.get(f"/api/photos/{pid}").json()
        assert d["settings"]["geometry"]["aspect"] == "4:5" and d["settings"]["light"]["exposure"] == 0
        assert d["history"][-1]["label"].startswith("Synchronisé depuis portrait.jpg")


def test_export_formats_reseaux_et_originaux_intacts(client, imported, originals, tmp_path):
    avant = tree_hashes(originals)
    _, photos = imported
    ids = [p["id"] for p in photos.values()]
    for pid in ids:
        client.put(f"/api/photos/{pid}/reglages", json={"settings": settings(**REGLAGE)})
    dest = tmp_path / "export"
    opts = {"dest": str(dest), "format": "jpeg", "quality": 90, "social": "4:5", "long_edge": 300,
            "template": "{collection}_{n}_{nom}"}
    job = wait_job(client, client.post("/api/export", json={"photo_ids": ids, "options": opts}).json()["id"])
    assert job["status"] == "termine" and job["failed"] == 0, job
    files = sorted(dest.iterdir())
    assert len(files) == 4 and all(f.suffix == ".jpg" for f in files)
    assert files[0].name.startswith(originals.name + "_")
    for f in files:
        with Image.open(f) as im:
            assert max(im.size) <= 300 and abs(im.size[0] / im.size[1] - 0.8) < 0.01
            assert im.info.get("icc_profile")

    # second export : rien n'est écrasé, un suffixe est ajouté
    job2 = wait_job(client, client.post("/api/export", json={"photo_ids": ids, "options": opts}).json()["id"])
    assert len(list(dest.iterdir())) == 8 and any(f.stem.endswith("-2") for f in dest.iterdir())

    # export dans le dossier des originaux, même nom : l'original n'est jamais remplacé
    pj = photos["portrait.jpg"]["id"]
    job3 = wait_job(client, client.post("/api/export", json={
        "photo_ids": [pj], "options": {"dest": str(originals), "template": "{nom}"}}).json()["id"])
    out = job3["result"]["files"][0]
    assert out.endswith("portrait-2.jpg")
    (originals / "portrait-2.jpg").unlink()

    assert tree_hashes(originals) == avant, "un original a été modifié !"
    assert job2["status"] == "termine"


def test_export_png_16_bits(client, imported, tmp_path):
    _, photos = imported
    pid = photos["studio.png"]["id"]
    dest = tmp_path / "png"
    job = wait_job(client, client.post("/api/export", json={
        "photo_ids": [pid], "options": {"dest": str(dest), "format": "png", "png_bits": 16}}).json()["id"])
    import cv2

    data = cv2.imread(job["result"]["files"][0], cv2.IMREAD_UNCHANGED)
    assert data.dtype == np.uint16 and data.shape[:2] == (700, 500)


def test_notes_et_drapeaux(client, imported):
    _, photos = imported
    pid = photos["iphone.heic"]["id"]
    p = client.patch(f"/api/photos/{pid}", json={"rating": 4, "flag": 1}).json()
    assert p["rating"] == 4 and p["flag"] == 1
    assert client.patch(f"/api/photos/{pid}", json={"rating": 9}).status_code == 422


def test_erreurs_claires(client):
    assert client.post("/api/collections/import", json={"path": "/nexiste/pas"}).status_code == 400
    assert client.get("/api/photos/inconnue").status_code == 404
    assert client.post("/api/appliquer", json={"photo_ids": []}).status_code == 400
