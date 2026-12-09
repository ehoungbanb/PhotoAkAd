"""Démo de la Phase 2 (couleur) sur les copies de démo, sans toucher au catalogue ni aux originaux.

1. HEIC d'iPhone : rendu PhotoAKAD comparé au rendu Apple (Core Image, le moteur de Photos),
   en SDR (ΔE2000) et en HDR (marge au-dessus du blanc) ; exports HDR à carte de gain.
2. RAW : écart au JPEG de l'appareil (rendu Phase 1, profil Standard, profil Auto).
3. Preset « Blanc cassé chaud studio » + harmonisation sur toute la série studio.
4. Temps de rendu.
Sorties : demo/phase2/ (planches, exports, comparaison.html à ouvrir dans Safari, rapport.json).
Usage : PHOTOAKAD_HOME=../demo/bibliotheque uv run python scripts/demo_phase2.py
"""

from __future__ import annotations

import html
import json
import time
from pathlib import Path

import cv2
import numpy as np
import rawpy
from PIL import Image, ImageDraw, ImageFont, ImageOps

from photoakad import apple, autocolor, imaging, pipeline, rawprofile
from photoakad import colormath as cm
from photoakad.catalog import Catalog
from photoakad.config import default_paths
from photoakad.jobs import JobManager
from photoakad.library import Library
from photoakad.luts import Luts
from photoakad.presets import BUILTIN
from photoakad.settings import Detail, EditSettings, Grain

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "demo" / "phase2"
PRESET = BUILTIN[0]


def font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", size)
    except OSError:
        return ImageFont.load_default()


def tag(img: Image.Image, text: str, right: bool = False) -> Image.Image:
    img = img.copy()
    d = ImageDraw.Draw(img)
    size = max(18, img.height // 30)
    f = font(size)
    w = d.textlength(text, font=f)
    pad = size // 2
    x = img.width - w - 3 * pad if right else pad
    d.rounded_rectangle((x, pad, x + w + 2 * pad, pad + size + pad), radius=6, fill=(0, 0, 0, 170))
    d.text((x + pad, pad + pad // 3), text, fill="white", font=f)
    return img


def to_pil(img: np.ndarray) -> Image.Image:
    """P3 linéaire -> sRGB 8 bits (les planches sont des JPEG sRGB, lisibles partout)."""
    return Image.fromarray(imaging.to_uint8(img, "srgb"))


def board(panels: list[tuple[np.ndarray, str]], out: Path, height: int = 1000) -> None:
    ims = [tag(ImageOps.contain(to_pil(a), (10_000, height)), t, right=i > 0) for i, (a, t) in enumerate(panels)]
    gap = 20
    canvas = Image.new("RGB", (sum(i.width for i in ims) + gap * (len(ims) - 1), height), (22, 22, 22))
    x = 0
    for im in ims:
        canvas.paste(im, (x, (height - im.height) // 2))
        x += im.width + gap
    canvas.save(out, quality=88)


def preset_settings() -> EditSettings:
    return EditSettings.model_validate({**EditSettings().model_dump(), **PRESET["modules"]})


def lab_stats(a: np.ndarray, b: np.ndarray) -> dict:
    de = cm.delta_e2000(cm.p3_to_lab(np.clip(a, 0, 1)), cm.p3_to_lab(np.clip(b, 0, 1)))
    return {"de_moyen": round(float(de.mean()), 2), "de_p95": round(float(np.percentile(de, 95)), 2)}


def headroom(sdr: np.ndarray, gain: np.ndarray | None) -> float:
    """Marge HDR : luminance au 99,5e centile, rapportée au blanc SDR (1,0)."""
    y = cm.luminance(sdr if gain is None else sdr * gain[..., None])
    return round(float(np.percentile(y, 99.5)), 3)


def pick(photos: list[dict], n: int, pred=lambda p: True) -> list[dict]:
    cand = [p for p in photos if pred(p)]
    if len(cand) <= n:
        return cand
    idx = np.linspace(0, len(cand) - 1, n).round().astype(int)
    return [cand[i] for i in idx]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "exports").mkdir(exist_ok=True)
    paths = default_paths()
    catalog = Catalog(paths)
    lib = Library(paths, catalog, JobManager())
    pipeline.set_lut_provider(Luts(paths.luts).table)
    cols = {c["name"]: c["id"] for c in catalog.collections()}
    report: dict = {"preset": PRESET["name"]}

    # --- 1. HEIC d'iPhone et rendu Apple ------------------------------------------------
    perso = catalog.photos(cols["dossier-sans-titre"])
    studio = catalog.photos(cols["photoshoot-studio"])
    heics = pick(perso, 5, lambda p: p["filename"].lower().endswith(".heic") and lib.meta(p["id"]).get("hdr"))
    studio5 = pick(studio, 5)
    rows, html_rows = [], []
    for p in heics + studio5:
        path = Path(p["path"])
        t0 = time.time()
        ref = apple.decode(path, 2048, want_hdr=True)  # ce que montre Photos (même moteur Apple)
        src = lib.source(p["id"])
        ours = pipeline.render_full(src, EditSettings())
        h, w = ours.image.shape[:2]
        ref_img = cv2.resize(ref.image, (w, h), interpolation=cv2.INTER_AREA)
        ref_gain = None if ref.gain is None else cv2.resize(ref.gain, (w, h), interpolation=cv2.INTER_LINEAR)
        row = {"photo": p["filename"], **lab_stats(ours.image, ref_img),
               "marge_hdr_photos": headroom(ref_img, ref_gain), "marge_hdr_photoakad": headroom(ours.image, ours.gain)}
        # export HDR pleine définition, sans retouche puis avec le preset
        stem = path.stem
        styled = preset_settings()
        out, _, _ = autocolor.match_background(
            autocolor.small(src.image), styled, np.asarray(PRESET["target"]["background_lab"]),
            _renderer(src), tuple(PRESET["target"]["keys"]))
        full = lib.full_source(p["id"])
        for name, st in (("brut", EditSettings()), ("preset", out)):
            r = pipeline.render_full(full, st)
            data = (apple.encode(r.image, r.hdr(), "jpeg", 92, "p3") if r.gain is not None
                    else imaging.encode_jpeg(r.image, 92, None, "p3"))
            dest = OUT / "exports" / f"{stem}-{name}.jpg"
            dest.write_bytes(data)
            row[f"export_{name}_carte_de_gain"] = apple.has_gain_map(dest)
        back = apple.decode(OUT / "exports" / f"{stem}-brut.jpg", 2048, want_hdr=True)
        bi = cv2.resize(back.image, (w, h), interpolation=cv2.INTER_AREA)
        bg = None if back.gain is None else cv2.resize(back.gain, (w, h), interpolation=cv2.INTER_LINEAR)
        row["marge_hdr_export"] = headroom(bi, bg)
        row["secondes"] = round(time.time() - t0, 1)
        rows.append(row)
        print(row, flush=True)
        if len(html_rows) < 5 + 5:
            board([(ref_img, "Photos (Apple)"), (ours.image, "PhotoAKAD sans retouche"),
                   (pipeline.render(src, out), "PhotoAKAD + preset")], OUT / f"heic-{stem}.jpg", 900)
            rel = lambda f: html.escape(Path("..").joinpath(*Path(f).relative_to(ROOT / "demo").parts).as_posix())  # noqa: E731
            html_rows.append(
                f"<tr><th colspan=3>{html.escape(p['filename'])} — ΔE moyen {row['de_moyen']} · marge HDR "
                f"Photos {row['marge_hdr_photos']} / PhotoAKAD {row['marge_hdr_export']}</th></tr>"
                f"<tr><td><img src='{rel(path)}'></td><td><img src='exports/{html.escape(stem)}-brut.jpg'></td>"
                f"<td><img src='exports/{html.escape(stem)}-preset.jpg'></td></tr>")
    report["comparaison_photos"] = rows
    (OUT / "comparaison.html").write_text(
        "<!doctype html><meta charset=utf-8><title>PhotoAKAD — comparaison avec Photos</title>"
        "<style>body{background:#111;color:#ddd;font:14px -apple-system}img{width:100%}td{width:33%;vertical-align:top}"
        "th{text-align:left;padding:18px 0 6px;font-weight:600}</style>"
        "<h1>Original (rendu Apple, HDR) · PhotoAKAD sans retouche (HDR) · PhotoAKAD + « Blanc cassé chaud studio »</h1>"
        "<p>À ouvrir dans Safari sur l'écran du Mac : les photos HDR s'affichent avec leur éclat, comme dans Photos.</p>"
        "<table>" + "".join(html_rows) + "</table>", "utf-8")

    # --- 2. RAW --------------------------------------------------------------------------
    raws = []
    for p in catalog.photos(cols["raw-test"]):
        meta = lib.meta(p["id"])
        fit = meta.get("raw_fit") or {}
        jpeg = rawprofile.embedded_preview(Path(p["path"]))
        with rawpy.imread(p["path"]) as raw:  # rendu de la Phase 1 : réglages par défaut de rawpy
            old = raw.postprocess(use_camera_wb=True, half_size=True, output_bps=8)
        old = cm.mat(cm.decode(old.astype(np.float32) / 255), cm.SRGB_TO_P3)
        small = cv2.resize(old, None, fx=320 / max(old.shape[:2]), fy=320 / max(old.shape[:2]), interpolation=cv2.INTER_AREA)
        jp = rawprofile._align(small, jpeg) if jpeg is not None else None
        de_p1 = None
        if jp is not None:
            de_p1 = round(float(cm.delta_e2000(cm.p3_to_lab(np.clip(cv2.GaussianBlur(small, (0, 0), 1.2), 0, 1)),
                                               cm.p3_to_lab(np.clip(cv2.GaussianBlur(jp, (0, 0), 1.2), 0, 1))).mean()), 2)
        src = lib.source(p["id"])
        if jpeg is not None:
            jpg_view = jpeg if (jpeg.shape[0] > jpeg.shape[1]) == (src.image.shape[0] > src.image.shape[1]) else np.rot90(jpeg)
            panels = [(np.ascontiguousarray(jpg_view), "JPEG de l'appareil")]
        else:
            panels = []
        st = EditSettings()
        st.light.profile = "standard"
        panels += [(pipeline.render(src, st), "Profil Standard"), (pipeline.render(src, EditSettings()), "Profil Auto")]
        board(panels, OUT / f"raw-{Path(p['path']).stem}.jpg", 800)
        raws.append({"photo": p["filename"], "de_phase1": de_p1,
                     "de_standard": round(fit.get("de_standard", float("nan")), 2),
                     "de_auto": round(fit.get("de_auto", float("nan")), 2)})
        print(raws[-1], flush=True)
    report["raw"] = raws

    # --- 3. Preset + harmonisation sur la série studio -------------------------------------
    target = np.asarray(PRESET["target"]["background_lab"])
    keys = tuple(PRESET["target"]["keys"])
    styled = preset_settings()
    before, plain, matched, doubtful, colored = [], [], [], [], []
    boards = 0
    t0 = time.time()
    for p in studio:
        src = lib.source(p["id"])
        small = autocolor.small(src.image)
        render = _renderer(src)
        bg = autocolor.find_background(small)
        if not bg.reliable:
            doubtful.append(p["filename"])
            continue
        lab0 = autocolor.bg_lab(render(small, EditSettings()), bg)
        lab1 = autocolor.bg_lab(render(small, styled), bg)
        out, de, _ = autocolor.match_background(small, styled, target, render, keys, bg=bg)
        if not bg.compatible:
            colored.append(p["filename"])
            continue
        lab2 = autocolor.bg_lab(render(small, out), bg)
        before.append(lab0)
        plain.append(lab1)
        matched.append(lab2)
        if boards < 6 and p["filename"] in {x["filename"] for x in pick(studio, 6)}:
            board([(pipeline.render(src, EditSettings()), "Avant"), (pipeline.render(src, out), "Blanc cassé chaud studio")],
                  OUT / f"preset-{Path(p['path']).stem}.jpg")
            boards += 1

    def spread(labs: list[np.ndarray]) -> dict:
        a = np.array(labs)
        de = cm.delta_e2000(a, np.broadcast_to(target, a.shape))
        return {"ecart_moyen_a_la_cible": round(float(de.mean()), 2), "ecart_max": round(float(de.max()), 2),
                "L_min": round(float(a[:, 0].min()), 1), "L_max": round(float(a[:, 0].max()), 1)}

    report["serie_studio"] = {
        "photos": len(studio), "fond_peu_visible": doubtful, "fond_colore_laisse_tel_quel": colored, "secondes": round(time.time() - t0, 1),
        "originaux": spread(before), "preset_sans_calage": spread(plain), "preset_cale": spread(matched),
    }
    print(report["serie_studio"], flush=True)
    # planche de série : 12 vignettes avant / après
    sel = pick(studio, 12)
    tiles = []
    for p in sel:
        src = lib.source(p["id"])
        small = imaging.resize_max(src.image, 400)
        out, _, _ = autocolor.match_background(autocolor.small(src.image), styled, target, _renderer(src), keys)
        tiles.append((pipeline.render(small, EditSettings()), pipeline.render(small, out)))
    _grid(tiles, OUT / "serie-studio-avant-apres.jpg")

    # --- 4. Temps de rendu ---------------------------------------------------------------
    src = lib.source(heics[0]["id"])
    heavy = preset_settings()
    heavy.detail = Detail(sharpen=60, noise=30, color_noise=30)
    heavy.grain = Grain(amount=20)
    heavy.curves.rgb = [(0, 0), (0.25, 0.22), (0.75, 0.8), (1, 1)]
    times = {}
    for label, img in (("2048 px (aperçu net)", src), ("1024 px (pendant un glissement)",
                       pipeline.Source(imaging.resize_max(src.image, 1024), None, src.kind, src.raw_fit))):
        pipeline.render_full(img, heavy)
        t = time.time()
        for _ in range(3):
            pipeline.render_full(img, heavy)
        times[label] = round((time.time() - t) / 3, 2)
    report["temps_rendu_s"] = times
    print(times)
    (OUT / "rapport.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print("→", OUT)


def _renderer(src: pipeline.Source):
    def render(im: np.ndarray, st: EditSettings) -> np.ndarray:
        st = st.model_copy(update={"detail": Detail(), "grain": Grain()})
        return np.clip(pipeline.apply_color_modules(im, st, src.kind, src.raw_fit), 0, 1)
    return render


def _grid(tiles: list[tuple[np.ndarray, np.ndarray]], out: Path, cell: int = 300) -> None:
    cols = 6
    rows = (len(tiles) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * cell + 20, rows * 2 * (cell + 8) + 60), (22, 22, 22))
    d = ImageDraw.Draw(canvas)
    d.text((10, 8), "Série studio — ligne du haut : originaux · ligne du bas : « Blanc cassé chaud studio » calé",
           fill="white", font=font(22))
    for i, (a, b) in enumerate(tiles):
        r, c = divmod(i, cols)
        for k, img in enumerate((a, b)):
            im = ImageOps.pad(to_pil(img), (cell - 6, cell - 6), color=(22, 22, 22))
            canvas.paste(im, (10 + c * cell, 50 + (2 * r + k) * (cell + 8)))
    canvas.save(out, quality=88)


if __name__ == "__main__":
    main()
