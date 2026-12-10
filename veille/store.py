"""Stockage SQLite : déduplication entre deux passages + historique interrogeable par l'agent."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from .models import Article, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    uid TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    source TEXT,
    publisher TEXT,
    published TEXT,
    summary TEXT,
    score REAL,
    cluster_size INTEGER DEFAULT 1,
    fetched_at TEXT NOT NULL,
    sent INTEGER DEFAULT 0,
    PRIMARY KEY (uid, topic_id)
);
CREATE INDEX IF NOT EXISTS idx_topic_fetched ON articles(topic_id, fetched_at);
"""


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # -- écriture -----------------------------------------------------------
    def insert(self, a: Article) -> bool:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO articles (uid, topic_id, title, url, source, publisher, published,"
            " summary, score, cluster_size, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                a.uid, a.topic_id, a.title, a.url, a.source, a.publisher,
                a.published.isoformat() if a.published else None,
                a.summary, a.score, a.cluster_size, utcnow().isoformat(),
            ),
        )
        self.db.commit()
        return cur.rowcount == 1

    def bump_cluster(self, uid: str, topic_id: str, n: int) -> None:
        self.db.execute(
            "UPDATE articles SET cluster_size = cluster_size + ?, score = score + 0.5 * ? WHERE uid=? AND topic_id=?",
            (n, n, uid, topic_id),
        )
        self.db.commit()

    def mark_sent(self, articles: list[Article]) -> None:
        self.db.executemany(
            "UPDATE articles SET sent=1 WHERE uid=? AND topic_id=?", [(a.uid, a.topic_id) for a in articles]
        )
        self.db.commit()

    def purge(self, days: int = 30) -> int:
        cutoff = (utcnow() - timedelta(days=days)).isoformat()
        n = self.db.execute("DELETE FROM articles WHERE fetched_at < ?", (cutoff,)).rowcount
        self.db.commit()
        return n

    # -- lecture ------------------------------------------------------------
    def query(
        self,
        topic_id: str | None = None,
        hours: float = 24,
        limit: int = 30,
        text: str | None = None,
        unsent_only: bool = False,
    ) -> list[Article]:
        sql = "SELECT * FROM articles WHERE fetched_at >= ?"
        args: list = [(utcnow() - timedelta(hours=hours)).isoformat()]
        if topic_id:
            sql += " AND topic_id = ?"
            args.append(topic_id)
        if text:
            sql += " AND (title LIKE ? OR summary LIKE ?)"
            args += [f"%{text}%", f"%{text}%"]
        if unsent_only:
            sql += " AND sent = 0"
        sql += " ORDER BY score DESC, published DESC LIMIT ?"
        args.append(limit)
        return [self._row(r) for r in self.db.execute(sql, args)]

    @staticmethod
    def _row(r: sqlite3.Row) -> Article:
        return Article(
            title=r["title"], url=r["url"], source=r["source"], topic_id=r["topic_id"],
            published=datetime.fromisoformat(r["published"]) if r["published"] else None,
            summary=r["summary"] or "", publisher=r["publisher"] or "",
            score=r["score"] or 0, cluster_size=r["cluster_size"] or 1,
        )
