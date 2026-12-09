"""Emplacements de travail de PhotoAKAD.

La bibliothèque (catalogue, réglages, cache, presets) vit dans un dossier à part,
jamais à côté des originaux. Par défaut : ~/Pictures/PhotoAKAD, modifiable avec
la variable d'environnement PHOTOAKAD_HOME.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROXY_SIZE = 2048  # grand côté de l'aperçu de travail
THUMB_SIZE = 384  # grand côté des vignettes


@dataclass(frozen=True)
class Paths:
    home: Path

    @property
    def catalog(self) -> Path:
        return self.home / "catalogue.db"

    @property
    def edits(self) -> Path:
        return self.home / "reglages"

    @property
    def presets(self) -> Path:
        return self.home / "presets"

    @property
    def thumbs(self) -> Path:
        return self.home / "cache" / "vignettes"

    @property
    def proxies(self) -> Path:
        return self.home / "cache" / "apercus"

    @property
    def luts(self) -> Path:
        return self.home / "luts"

    @property
    def exports(self) -> Path:
        return self.home / "Exports"

    def ensure(self) -> "Paths":
        for p in (self.home, self.edits, self.presets, self.thumbs, self.proxies, self.luts):
            p.mkdir(parents=True, exist_ok=True)
        return self


def default_paths() -> Paths:
    home = os.environ.get("PHOTOAKAD_HOME") or str(Path.home() / "Pictures" / "PhotoAKAD")
    return Paths(Path(home).expanduser().resolve()).ensure()
