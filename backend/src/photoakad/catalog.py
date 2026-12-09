"""Catalogue SQLite + fichiers de réglages JSON (un par photo).

Le catalogue ne contient que des références vers les originaux. Les réglages
sont des fichiers JSON autonomes et rejouables (chemin + empreinte de
l'original + réglages + historique), rangés dans la bibliothèque.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Paths
from .settings import SCHEMA_VERSION, EditSettings

HISTORY_LIMIT = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    source_path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
    id TEXT PRIMARY KEY,
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    filename TEXT NOT NULL,
    kind TEXT NOT NULL,
    width INTEGER, height INTEGER,
    taken_at TEXT, camera TEXT,
    sha256 TEXT, size_bytes INTEGER,
    rating INTEGER NOT NULL DEFAULT 0,
    flag INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'en_attente',
    error TEXT,
    edited INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(collection_id, path)
);
CREATE INDEX IF NOT EXISTS photos_collection ON photos(collection_id, filename);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:  # lecture seule
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Catalog:
    def __init__(self, paths: Paths):
        self.paths = paths
        self._lock = threading.RLock()
        self._db = sqlite3.connect(paths.catalog, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)

    # --- requêtes -----------------------------------------------------------
    def _q(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur.lastrowid or 0

    # --- collections --------------------------------------------------------
    def create_collection(self, name: str, source: Path) -> int:
        return self._x(
            "INSERT INTO collections(name, source_path, created_at) VALUES (?,?,?)",
            (name, str(source), now()),
        )

    def collections(self) -> list[dict]:
        return self._q(
            """SELECT c.*, COUNT(p.id) AS count,
                      SUM(CASE WHEN p.status='prete' THEN 1 ELSE 0 END) AS ready
               FROM collections c LEFT JOIN photos p ON p.collection_id = c.id
               GROUP BY c.id ORDER BY c.id DESC"""
        )

    def collection(self, cid: int) -> dict | None:
        rows = self._q("SELECT * FROM collections WHERE id=?", (cid,))
        return rows[0] if rows else None

    def delete_collection(self, cid: int) -> list[str]:
        ids = [r["id"] for r in self._q("SELECT id FROM photos WHERE collection_id=?", (cid,))]
        self._x("DELETE FROM collections WHERE id=?", (cid,))
        return ids

    # --- photos -------------------------------------------------------------
    def add_photo(self, cid: int, path: Path, kind: str) -> str | None:
        pid = uuid.uuid4().hex[:12]
        try:
            self._x(
                "INSERT INTO photos(id, collection_id, path, filename, kind, created_at) VALUES (?,?,?,?,?,?)",
                (pid, cid, str(path), path.name, kind, now()),
            )
        except sqlite3.IntegrityError:
            return None  # déjà importée
        return pid

    def update_photo(self, pid: str, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE photos SET {cols} WHERE id=?", (*fields.values(), pid))

    def photo(self, pid: str) -> dict | None:
        rows = self._q("SELECT * FROM photos WHERE id=?", (pid,))
        return rows[0] if rows else None

    def photos(self, cid: int) -> list[dict]:
        return self._q(
            "SELECT * FROM photos WHERE collection_id=? ORDER BY COALESCE(taken_at, ''), filename",
            (cid,),
        )

    # --- réglages -----------------------------------------------------------
    def _edit_file(self, pid: str) -> Path:
        return self.paths.edits / f"{pid}.json"

    def read_edit_doc(self, pid: str) -> dict:
        f = self._edit_file(pid)
        if f.exists():
            doc = json.loads(f.read_text("utf-8"))
            if doc["settings"].get("version", 1) < SCHEMA_VERSION:  # réglages d'une ancienne version
                doc["settings"] = EditSettings.model_validate(doc["settings"]).model_dump()
                for h in doc["history"]:
                    h["settings"] = EditSettings.model_validate(h["settings"]).model_dump()
            return doc
        photo = self.photo(pid) or {}
        initial = EditSettings().model_dump()
        return {
            "format": "photoakad-reglages",
            "photo_id": pid,
            "original": {"path": photo.get("path"), "sha256": photo.get("sha256")},
            "settings": initial,
            "history": [{"label": "Original", "at": now(), "settings": initial}],
            "cursor": 0,
        }

    def _write_edit_doc(self, pid: str, doc: dict) -> None:
        f = self._edit_file(pid)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(f)  # écriture atomique
        edited = not EditSettings.model_validate(doc["settings"]) == EditSettings()
        with self._lock:
            self._db.execute(
                "UPDATE photos SET edited=?, revision=revision+1 WHERE id=?", (int(edited), pid)
            )
            self._db.commit()

    def settings(self, pid: str) -> EditSettings:
        return EditSettings.model_validate(self.read_edit_doc(pid)["settings"])

    def save_settings(self, pid: str, settings: EditSettings, label: str) -> dict:
        with self._lock:
            doc = self.read_edit_doc(pid)
            data = settings.model_dump()
            if data == doc["settings"]:
                return doc
            hist = doc["history"][: doc["cursor"] + 1]  # on coupe le « rétablir »
            hist.append({"label": label, "at": now(), "settings": data})
            if len(hist) > HISTORY_LIMIT:
                hist = [hist[0], *hist[-(HISTORY_LIMIT - 1):]]
            doc.update(settings=data, history=hist, cursor=len(hist) - 1)
            self._write_edit_doc(pid, doc)
            return doc

    def move_history(self, pid: str, step: int | None = None, to: int | None = None) -> dict:
        with self._lock:
            doc = self.read_edit_doc(pid)
            target = to if to is not None else doc["cursor"] + (step or 0)
            target = max(0, min(target, len(doc["history"]) - 1))
            if target != doc["cursor"]:
                doc["cursor"] = target
                doc["settings"] = doc["history"][target]["settings"]
                self._write_edit_doc(pid, doc)
            return doc
