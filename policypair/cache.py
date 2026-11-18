"""Tiny SQLite key/value cache so repeated runs cost nothing.

Keys are SHA-256 hashes of (namespace, model, payload); values are JSON.
Nothing secret is ever part of a key or value.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from pathlib import Path


def make_key(*parts) -> str:
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class KVCache:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS kv (ns TEXT, k TEXT, v TEXT, PRIMARY KEY (ns, k))")
        self._db.commit()

    def get(self, ns: str, key: str):
        with self._lock:
            row = self._db.execute("SELECT v FROM kv WHERE ns=? AND k=?", (ns, key)).fetchone()
        return json.loads(row[0]) if row else None

    def get_many(self, ns: str, keys: list[str]) -> dict:
        out = {}
        with self._lock:
            for i in range(0, len(keys), 500):
                batch = keys[i:i + 500]
                q = f"SELECT k, v FROM kv WHERE ns=? AND k IN ({','.join('?' * len(batch))})"
                for k, v in self._db.execute(q, (ns, *batch)):
                    out[k] = json.loads(v)
        return out

    def put(self, ns: str, key: str, value) -> None:
        self.put_many(ns, {key: value})

    def put_many(self, ns: str, items: dict) -> None:
        with self._lock:
            self._db.executemany(
                "INSERT OR REPLACE INTO kv (ns, k, v) VALUES (?, ?, ?)",
                [(ns, k, json.dumps(v, ensure_ascii=False)) for k, v in items.items()])
            self._db.commit()

    def count(self, ns: str | None = None) -> int:
        with self._lock:
            if ns:
                return self._db.execute("SELECT COUNT(*) FROM kv WHERE ns=?", (ns,)).fetchone()[0]
            return self._db.execute("SELECT COUNT(*) FROM kv").fetchone()[0]
