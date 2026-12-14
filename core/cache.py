"""
Cache local clé/valeur avec durée de validité (SQLite, sans dépendance).

Sert à ne pas payer deux fois le même appel d'API (ex. vérification Hunter).
Fichier : data/cache.sqlite (dossier ignoré par git).
"""

import json
import sqlite3
import time

from core.config import PROJECT_ROOT

_DB_PATH = PROJECT_ROOT / "data" / "cache.sqlite"


def _connect():
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS cache ("
                 "namespace TEXT, key TEXT, value TEXT, expires_at REAL, "
                 "PRIMARY KEY (namespace, key))")
    return conn


def get(namespace, key):
    """Valeur en cache, ou None si absente ou expirée."""
    with _connect() as conn:
        row = conn.execute("SELECT value, expires_at FROM cache WHERE namespace=? AND key=?",
                           (namespace, key)).fetchone()
    if row is None or row[1] < time.time():
        return None
    return json.loads(row[0])


def set(namespace, key, value, ttl_days):
    with _connect() as conn:
        conn.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?)",
                     (namespace, key, json.dumps(value, ensure_ascii=False),
                      time.time() + ttl_days * 86400))
