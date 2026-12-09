"""Démo Phases 3 et 4 sur les 5 photos de référence : planches avant / après dans demo/phase3-4/.

« Avant » = la photo avec ses réglages couleur actuels ; « après » = la même + retouche
(peau, yeux, cheveux, effacement, fond, cadrage). Mêmes réglages de visage pour toutes les photos.
Les originaux ne sont jamais modifiés. Usage : PHOTOAKAD_HOME=../demo/bibliotheque uv run python scripts/demo_phase34.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from photoakad import colormath as cm
from photoakad import faces, imaging, pipeline
from photoakad.catalog import Catalog
from photoakad.config import default_paths
from photoakad.jobs import JobManager
from photoakad.library import Library
from photoakad.settings import EditSettings, Stroke

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "demo" / "phase3-4"
NAMES = ["IMG_0164", "IMG_0960", "IMG_0886", "IMG_0831", "IMG_5649"]

# mêmes réglages de visage pour tout le monde (jamais selon un genre deviné)
RETOUCHE = {
    "portrait": {"everyone": {
        "skin": {"blemishes": 60, "smooth": 50, "shine": 45, "dark_circles": 45, "wrinkles": 30, "folds": 20, "even": 30, "glow": 15},
        "eyes": {"whites": 30, "iris": 30, "teeth": 40},
    }},
    "hair": {"flyaways": 50, "grey": 70, "smooth": 20},
    "background": {"clean": 50},
}
EXTRA = {
    "IMG_0960": {"geometry": {"follow_face": True, "aspect": "4:5", "face_size": 22, "face_y": 0.3}},
    "IMG_5649": {"background": {"clean": 50, "replace": True, "color": "#e6ddd0", "shadows": 70}},
}
# zones à effacer (bandeau noir visible), cherchées automatiquement dans une boîte normalisée
ERASE_BOX = {"IMG_0886": (0.33, 0.56, 0.68, 0.62), "IMG_5649": (0.40, 0.46, 0.52, 0.53)}


def dark_stroke(img: np.ndarray, box) -> Stroke | None:
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    Y = cm.luminance(img[y0:y1, x0:x1])
    pts = []
    for x in range(0, x1 - x0, max(2, (x1 - x0) // 40)):
        ys = np.nonzero(Y[:, x] < 0.02)[0]
        if len(ys) > 2:
            pts.append(((x0 + x) / w, (y0 + float(np.median(ys))) / h))
    return Stroke(points=pts, radius=0.007) if pts else None


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def label(im: Image.Image, text: str) -> Image.Image:
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", max(16, im.width // 28))
    except OSError:
        font = ImageFont.load_default()
    d.rectangle((0, 0, im.width, font.size + 14), fill=(20, 20, 20))
    d.text((10, 6), text, fill=(235, 235, 235), font=font)
    return im


def board(before: np.ndarray, after: np.ndarray, title: str, path: Path, height: int = 1100) -> None:
    a = Image.fromarray(imaging.to_uint8(before, "srgb"))
    b = Image.fromarray(imaging.to_uint8(after, "srgb"))
    a = a.resize((int(height * a.width / a.height), height), Image.LANCZOS)
    b = b.resize((int(height * b.width / b.height), height), Image.LANCZOS)
    im = Image.new("RGB", (a.width + b.width + 12, height), (20, 20, 20))
    im.paste(label(a, f"Avant · {title}"), (0, 0))
    im.paste(label(b, "Après"), (a.width + 12, 0))
    im.save(path, quality=90)


def zoom(img: np.ndarray, an: faces.Analysis, size: float = 0.55) -> np.ndarray:
    """Recadrage sur le premier visage (pour juger la peau à 100 %)."""
    h, w = img.shape[:2]
    f = an.faces[0]
    cx, cy = f.center()
    fw = f.width(w, h)
    r = int(size * fw)
    x, y = int(cx * w), int(cy * h)
    return img[max(0, y - r):y + r, max(0, x - r):x + r]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    paths = default_paths()
    cat = Catalog(paths)
    lib = Library(paths, cat, JobManager())
    photos = {p["filename"].rsplit(".", 1)[0]: p for c in cat.collections() for p in cat.photos(c["id"])}
    report = {}
    for name in NAMES:
        pid = photos[name]["id"]
        src = lib.full_source(pid)
        src = pipeline.Source(imaging.resize_max(src.image, 2048), None, src.kind, src.raw_fit)
        base = cat.settings(pid).model_dump()
        base["erase"] = {"strokes": []}  # « avant » : sans retouche
        for k in ("portrait", "hair", "background", "reshape"):
            base[k] = EditSettings().model_dump()[k]
        # le look « saturation −12 » essayé en Phase 2 grisait la peau : la démo de retouche s'en passe
        base["color"]["saturation"] = max(0.0, base["color"]["saturation"])
        before_s = EditSettings.model_validate(base)
        after_d = merge(merge(base, RETOUCHE), EXTRA.get(name, {}))
        if name in ERASE_BOX and (st := dark_stroke(src.image, ERASE_BOX[name])):
            after_d["erase"] = {"strokes": [st.model_dump()]}
        after_s = EditSettings.model_validate(after_d)
        an = lib.analysis(pid)
        t = time.time()
        before = pipeline.render(lib.attach(pid, src, before_s), before_s)
        after = pipeline.render(lib.attach(pid, src, after_s), after_s)
        dt = time.time() - t
        board(before, after, name, OUT / f"{name}.jpg")
        if an and an.faces and not after_s.geometry.follow_face:
            board(zoom(before, an), zoom(after, an), f"{name} · peau (zoom)", OUT / f"{name}-peau.jpg", 900)
        report[name] = {"visages": len(an.faces) if an else 0, "personnes": len(an.poses) if an else 0,
                        "rendu_2048_s": round(dt / 2, 2), "effacement": bool(after_d.get("erase", {}).get("strokes"))}
        print(name, report[name])
    (OUT / "mesures.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
