"""Démo de la Phase 1 sur les vrais dossiers (copies dans demo/), via l'API HTTP.

Importe les dossiers, règle une photo de référence, enregistre un preset,
synchronise tout le lot, exporte, puis fabrique des planches avant/après.
Usage : uv run python scripts/demo_phase1.py  (serveur lancé sur le port 8765)
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps

from photoakad import imaging

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "demo"
API = "http://127.0.0.1:8765/api"
http = httpx.Client(base_url=API, timeout=600)

LOOK = {  # look « éditorial » discret : contraste, couleurs un peu retenues, légèrement chaud
    "base": {"exposure": -4, "contrast": 18, "temperature": 6, "tint": 0, "saturation": -12},
    "geometry": {"angle": 0, "quarter_turns": 0, "flip_h": False, "aspect": "4:5", "crop": None},
}


def wait(job: dict) -> tuple[dict, float]:
    t0 = time.time()
    while job["status"] == "en_cours":
        time.sleep(0.5)
        job = http.get(f"/taches/{job['id']}").json()
    return job, time.time() - t0


def import_folder(folder: Path) -> tuple[int, dict[str, dict], float]:
    t0 = time.time()
    res = http.post("/collections/import", json={"path": str(folder)}).json()
    job, _ = wait(res["job"])
    elapsed = time.time() - t0
    photos = {p["filename"]: p for p in http.get(f"/collections/{res['collection_id']}/photos").json()}
    print(f"import {folder.name}: {len(photos)} photos, {job['failed']} échec(s), {elapsed:.1f}s")
    return res["collection_id"], photos, elapsed


def export(ids: list[str], dest: Path, **opts) -> tuple[dict, float]:
    job = http.post("/export", json={"photo_ids": ids, "options": {"dest": str(dest), **opts}}).json()
    job, elapsed = wait(job)
    print(f"export → {dest.name}: {len(job['result'].get('files', []))} fichiers, {job['failed']} échec(s), {elapsed:.1f}s")
    return job, elapsed


def label(img: Image.Image, text: str, right: bool = False) -> Image.Image:
    img = img.copy()
    d = ImageDraw.Draw(img)
    size = max(18, img.height // 28)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", size)
    except OSError:
        font = ImageFont.load_default()
    w = d.textlength(text, font=font)
    pad = size // 2
    x = img.width - w - 3 * pad if right else pad
    d.rounded_rectangle((x, pad, x + w + 2 * pad, pad + size + pad), radius=6, fill=(0, 0, 0, 170))
    d.text((x + pad, pad + pad // 3), text, fill="white", font=font)
    return img


def board(original: Path, exported: Path, out: Path, height: int = 1100) -> None:
    """Planche « Avant / Après » : original complet à gauche, export à droite."""
    before = Image.fromarray(imaging.to_uint8(imaging.load_image(original, height * 2)))
    with Image.open(exported) as im:
        after = ImageOps.exif_transpose(im).convert("RGB")
    before = ImageOps.contain(before, (10_000, height))
    after = ImageOps.contain(after, (10_000, height))
    gap = 24
    canvas = Image.new("RGB", (before.width + after.width + gap, height), (22, 22, 22))
    canvas.paste(label(before, "Avant"), (0, 0))
    canvas.paste(label(after, "Après", right=True), (before.width + gap, 0))
    canvas.save(out, quality=90)


def main() -> None:
    report: dict = {"look": LOOK, "etapes": []}
    exports = DEMO / "exports"
    captures = DEMO / "captures"
    captures.mkdir(parents=True, exist_ok=True)

    # 1. Imports
    studio_id, studio, t = import_folder(DEMO / "photoshoot-studio")
    report["etapes"].append({"etape": "import photoshoot-studio", "photos": len(studio), "secondes": round(t, 1)})
    perso_id, perso, t = import_folder(DEMO / "dossier-sans-titre")
    report["etapes"].append({"etape": "import dossier-sans-titre", "photos": len(perso), "secondes": round(t, 1),
                             "echecs": [p["filename"] for p in perso.values() if p["status"] != "prete"]})
    raw_id, raws, t = import_folder(DEMO / "raw-test")
    report["etapes"].append({"etape": "import raw-test", "photos": len(raws), "secondes": round(t, 1)})

    # 2. Photo de référence + preset
    ref = studio["IMG_0164.png"]["id"]
    http.put(f"/photos/{ref}/reglages", json={"settings": {"version": 1, **LOOK}, "label": "Look éditorial"})
    preset = http.post("/presets", json={"name": "Éditorial studio", "photo_id": ref, "modules": ["base"]}).json()

    # 3. Synchronisation de tout le lot studio (base + cadrage 4:5)
    t0 = time.time()
    res = http.post("/appliquer", json={"source_id": ref, "photo_ids": [p["id"] for p in studio.values()],
                                        "modules": ["base", "geometry"]}).json()
    report["etapes"].append({"etape": "synchro studio (2 modules)", "photos": len(res["updated"]),
                             "secondes": round(time.time() - t0, 1)})

    # 4. Preset (couleur seule) sur le dossier perso et les RAW
    t0 = time.time()
    ids_perso = [p["id"] for p in perso.values() if p["status"] == "prete"]
    http.post("/appliquer", json={"preset_id": preset["id"], "photo_ids": ids_perso})
    http.post("/appliquer", json={"preset_id": preset["id"], "photo_ids": [p["id"] for p in raws.values()]})
    report["etapes"].append({"etape": "preset sur dossier perso + RAW", "photos": len(ids_perso) + len(raws),
                             "secondes": round(time.time() - t0, 1)})

    # 5. Exports
    job, t = export([p["id"] for p in studio.values()], exports / "studio-instagram-4x5",
                    format="jpeg", quality=92, template="{nom}_4x5")
    report["etapes"].append({"etape": "export studio 4:5 pleine résolution", "photos": len(job["result"]["files"]),
                             "secondes": round(t, 1)})
    job9, t = export([p["id"] for p in list(studio.values())[:12]], exports / "studio-tiktok-9x16",
                     format="jpeg", social="9:16", long_edge=1920, template="{nom}_9x16")
    report["etapes"].append({"etape": "export 12 photos TikTok 9:16 (1920 px)", "photos": len(job9["result"]["files"]),
                             "secondes": round(t, 1)})
    jobp, t = export(ids_perso, exports / "dossier-perso-2048", format="jpeg", long_edge=2048)
    report["etapes"].append({"etape": f"export dossier perso ({len(ids_perso)} photos, 2048 px)",
                             "photos": len(jobp["result"]["files"]), "secondes": round(t, 1),
                             "echecs": jobp["errors"]})
    jobr, t = export([p["id"] for p in raws.values()], exports / "raw", format="png", png_bits=16)
    report["etapes"].append({"etape": "export RAW en PNG 16 bits", "photos": len(jobr["result"]["files"]),
                             "secondes": round(t, 1)})

    # 6. Planches avant/après
    picks = [("photoshoot-studio", n) for n in ("IMG_0164.png", "IMG_0647.png", "FullSizeRender.png", "IMG_0158.png")]
    for i, (folder, name) in enumerate(picks, 1):
        out = exports / "studio-instagram-4x5" / f"{Path(name).stem}_4x5.jpg"
        board(DEMO / folder / name, out, captures / f"avant-apres-{i:02d}-{Path(name).stem}.jpg")
    first_heic = sorted(n for n in perso if n.lower().endswith(".heic"))[0]
    board(DEMO / "dossier-sans-titre" / first_heic, exports / "dossier-perso-2048" / f"{Path(first_heic).stem}.jpg",
          captures / f"avant-apres-05-{Path(first_heic).stem}.jpg")
    board(DEMO / "raw-test" / "Sony_ILCE-7M3.ARW", exports / "raw" / "Sony_ILCE-7M3.png",
          captures / "avant-apres-06-raw-sony.jpg")

    (DEMO / "rapport-phase1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(report["etapes"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
