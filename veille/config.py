"""Chargement de config/topics.yaml."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

from .models import Topic

_TOPIC_FIELDS = {f.name for f in fields(Topic)}


@dataclass
class Config:
    settings: dict
    topics: list[Topic]
    source_options: dict = field(default_factory=dict)

    def topic(self, topic_id: str) -> Topic:
        for t in self.topics:
            if t.id == topic_id:
                return t
        raise KeyError(f"Sujet inconnu : {topic_id} (dispo : {[t.id for t in self.topics]})")


def load_config(path: str | Path = "config/topics.yaml") -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    settings = raw.get("settings", {}) or {}
    topics = []
    for t in raw.get("topics", []) or []:
        merged = {k: v for k, v in settings.items() if k in _TOPIC_FIELDS}
        merged.update({k: v for k, v in t.items() if k in _TOPIC_FIELDS})
        merged.setdefault("name", merged["id"])
        merged["boost"] = {str(k): float(v) for k, v in (merged.get("boost") or {}).items()}
        topics.append(Topic(**merged))
    ids = [t.id for t in topics]
    if len(ids) != len(set(ids)):
        raise ValueError("Deux sujets ont le même id dans la config.")
    return Config(settings=settings, topics=topics, source_options=raw.get("sources", {}) or {})
