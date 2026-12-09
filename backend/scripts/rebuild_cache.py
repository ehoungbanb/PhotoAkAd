"""Reconstruit le cache d'aperçus d'une bibliothèque (après mise à jour du format).

Usage : PHOTOAKAD_HOME=../demo/bibliotheque uv run python scripts/rebuild_cache.py
Les originaux sont seulement lus.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from photoakad.catalog import Catalog
from photoakad.config import default_paths
from photoakad.jobs import JobManager
from photoakad.library import Library


def main() -> None:
    paths = default_paths()
    catalog = Catalog(paths)
    lib = Library(paths, catalog, JobManager())
    ids = [p["id"] for c in catalog.collections() for p in catalog.photos(c["id"])]
    t0 = time.time()
    done = failed = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for ok in pool.map(lambda pid: _one(lib, pid), ids):
            done += 1
            failed += 0 if ok else 1
            if done % 50 == 0:
                print(f"{done}/{len(ids)} en {time.time() - t0:.0f} s", flush=True)
    old = sum(1 for f in paths.proxies.glob("*.png") if not f.name.endswith(".gain.png"))
    size = sum(f.stat().st_size for f in paths.proxies.iterdir()) / 1e9
    print(f"Terminé : {done} photos, {failed} échec(s), {time.time() - t0:.0f} s ; cache {size:.2f} Go, {old} ancien(s) aperçu(s) PNG")


def _one(lib: Library, pid: str) -> bool:
    try:
        lib.prepare(pid)
        lib._proxies.drop(pid)
        return True
    except Exception as exc:  # noqa: BLE001
        print("échec", pid, exc, flush=True)
        return False


if __name__ == "__main__":
    main()
