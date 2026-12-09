"""Looks : LUT 3D au format .cube (Adobe / Resolve).

Les LUT créatives du commerce sont conçues pour des images sRGB / Rec.709
encodées : on les applique dans cet espace, puis on revient en P3 linéaire.
Les fichiers importés sont copiés dans la bibliothèque (l'original n'est pas touché).
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
import uuid
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import colormath as cm


class LutError(ValueError):
    pass


def parse_cube(text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Renvoie (table N×N×N×3 indexée [b, g, r], domaine min, domaine max)."""
    size = None
    dmin, dmax = np.zeros(3, np.float32), np.ones(3, np.float32)
    rows: list[list[float]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        key = line.split()[0].upper()
        if key == "LUT_3D_SIZE":
            size = int(line.split()[1])
        elif key == "LUT_1D_SIZE":
            raise LutError("LUT 1D non prise en charge : seules les LUT 3D (.cube) le sont.")
        elif key == "DOMAIN_MIN":
            dmin = np.array([float(v) for v in line.split()[1:4]], np.float32)
        elif key == "DOMAIN_MAX":
            dmax = np.array([float(v) for v in line.split()[1:4]], np.float32)
        elif key in ("TITLE", "LUT_3D_INPUT_RANGE"):
            continue
        elif re.match(r"^[-+0-9.eE]", line):
            vals = [float(v) for v in line.split()[:3]]
            if len(vals) == 3:
                rows.append(vals)
    if not size or size < 2 or size > 129:
        raise LutError("Fichier .cube invalide : taille LUT_3D_SIZE absente ou incorrecte.")
    if len(rows) != size**3:
        raise LutError(f"Fichier .cube incomplet : {len(rows)} valeurs au lieu de {size ** 3}.")
    table = np.array(rows, np.float32).reshape(size, size, size, 3)  # r varie le plus vite
    return table, dmin, dmax


def apply_table(enc: np.ndarray, table: np.ndarray, dmin: np.ndarray, dmax: np.ndarray) -> np.ndarray:
    """Interpolation trilinéaire d'une image encodée (H, W, 3) dans la LUT."""
    n = table.shape[0]
    x = np.clip((enc - dmin) / (dmax - dmin), 0, 1) * (n - 1)
    i0 = np.minimum(np.floor(x).astype(np.int32), n - 2)
    f = (x - i0).astype(np.float32)
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    out = np.zeros(enc.shape, np.float32)
    for db, wb in ((0, 1 - fb), (1, fb)):
        for dg, wg in ((0, 1 - fg), (1, fg)):
            for dr, wr in ((0, 1 - fr), (1, fr)):
                out += table[b0 + db, g0 + dg, r0 + dr] * (wr * wg * wb)
    return out


def apply_lut(img: np.ndarray, table: np.ndarray, dmin, dmax, amount: float) -> np.ndarray:
    if amount <= 0:
        return img
    srgb = cm.mat(img, cm.P3_TO_SRGB)
    enc = cm.encode(np.clip(srgb, 0, 1))
    looked = cm.mat(cm.decode(apply_table(enc, table, dmin, dmax)), cm.SRGB_TO_P3)
    k = np.float32(min(amount, 100.0) / 100.0)
    return (img + (looked - img) * k).astype(np.float32)


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower() or "lut"


class Luts:
    """Dossier `luts/` de la bibliothèque : <id>.cube + <id>.json (nom d'origine)."""

    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def all(self) -> list[dict]:
        items = [json.loads(f.read_text("utf-8")) for f in self.folder.glob("*.json")]
        return sorted(items, key=lambda d: d["name"].lower())

    def add(self, path: Path) -> dict:
        path = Path(path).expanduser()
        if path.suffix.lower() != ".cube" or not path.is_file():
            raise LutError("Choisis un fichier .cube.")
        table, _, _ = parse_cube(path.read_text("utf-8", errors="replace"))
        lid = f"{_slug(path.stem)}-{uuid.uuid4().hex[:6]}"
        shutil.copyfile(path, self.folder / f"{lid}.cube")  # copie : l'original reste intact
        meta = {"id": lid, "name": path.stem, "size": int(table.shape[0])}
        (self.folder / f"{lid}.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
        return meta

    def delete(self, lid: str) -> None:
        for ext in (".cube", ".json"):
            (self.folder / f"{lid}{ext}").unlink(missing_ok=True)
        _load.cache_clear()

    def table(self, lid: str):
        f = self.folder / f"{lid}.cube"
        if not f.exists():
            return None
        return _load(str(f), f.stat().st_mtime)


@lru_cache(maxsize=8)
def _load(path: str, _mtime: float):
    return parse_cube(Path(path).read_text("utf-8", errors="replace"))
