"""Collecte -> filtre/score -> regroupement -> déduplication historique -> stockage."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .config import Config
from .models import Article, Topic, tokens, utcnow
from .scoring import SIMILARITY, cluster, jaccard, score_and_filter
from .sources import build_source
from .store import Store

log = logging.getLogger("veille")


def collect_topic(topic: Topic, cfg: Config, store: Store) -> list[Article]:
    raw: list[Article] = []
    for name in topic.sources:
        if name == "rss" and not topic.rss:
            continue
        try:
            src = build_source(name, cfg.source_options.get(name))
            found = src.fetch(topic)
            log.info("[%s] %s : %d articles", topic.id, name, len(found))
            raw += found
        except Exception as exc:  # une source en échec ne casse jamais la veille
            log.warning("[%s] source %s en échec : %s", topic.id, name, exc)

    candidates = cluster(score_and_filter(raw, topic))

    # Déduplication avec ce qui a déjà été vu lors des passages précédents
    history = store.query(topic.id, hours=topic.max_age_hours * 1.5, limit=2000)
    history_sigs = [(h, tokens(h.title)) for h in history]
    new: list[Article] = []
    for a in candidates:
        sig = tokens(a.title)
        dup = next((h for h, hs in history_sigs if h.uid == a.uid or jaccard(sig, hs) >= SIMILARITY), None)
        if dup:
            if dup.uid != a.uid:
                store.bump_cluster(dup.uid, topic.id, a.cluster_size)
            continue
        if store.insert(a):
            new.append(a)
            history_sigs.append((a, sig))
    log.info("[%s] %d nouveautés", topic.id, len(new))
    return new


def run(cfg: Config, topic_ids: list[str] | None = None) -> dict[str, list[Article]]:
    store = Store(cfg.settings.get("db_path", "data/veille.db"))
    topics = [cfg.topic(t) for t in topic_ids] if topic_ids else cfg.topics
    results = {t.id: collect_topic(t, cfg, store) for t in topics}

    export = cfg.settings.get("export_path")
    if export:
        Path(export).parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": utcnow().isoformat(),
            "topics": {tid: [a.to_dict() for a in arts] for tid, arts in results.items()},
        }
        Path(export).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    store.purge(days=int(cfg.settings.get("retention_days", 30)))
    return results
