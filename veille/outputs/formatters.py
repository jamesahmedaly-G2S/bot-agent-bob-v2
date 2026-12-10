"""Mise en forme : texte compact pour un LLM, Markdown pour un humain, JSON pour une machine."""
from __future__ import annotations

import json

from ..models import Article


def _date(a: Article) -> str:
    return a.published.strftime("%Y-%m-%d %H:%M") if a.published else "date ?"


def to_agent_context(by_topic: dict[str, list[Article]], max_chars: int = 6000, names: dict | None = None) -> str:
    """Bloc texte dense, pensé pour être collé dans le prompt d'un agent (économe en tokens)."""
    names = names or {}
    lines = []
    for tid, arts in by_topic.items():
        if not arts:
            continue
        lines.append(f"## {names.get(tid, tid)} ({len(arts)} articles)")
        for i, a in enumerate(arts, 1):
            reach = f" | repris par {a.cluster_size} sources" if a.cluster_size > 1 else ""
            line = f"{i}. [{_date(a)}] {a.title} — {a.publisher or a.source}{reach} | {a.url}"
            if a.summary and a.source != "hackernews":
                line += f"\n   {a.summary[:200]}"
            lines.append(line)
        lines.append("")
    text = "\n".join(lines).strip() or "Aucune nouveauté."
    return text if len(text) <= max_chars else text[: max_chars - 20] + "\n…(tronqué)"


def to_markdown(by_topic: dict[str, list[Article]], names: dict | None = None) -> str:
    names = names or {}
    out = []
    for tid, arts in by_topic.items():
        if not arts:
            continue
        out.append(f"### {names.get(tid, tid)}")
        for a in arts:
            reach = f" · {a.cluster_size} sources" if a.cluster_size > 1 else ""
            out.append(f"- [{a.title}]({a.url}) — *{a.publisher or a.source}*, {_date(a)}{reach}")
        out.append("")
    return "\n".join(out).strip() or "Aucune nouveauté."


def to_json(by_topic: dict[str, list[Article]]) -> str:
    return json.dumps({t: [a.to_dict() for a in arts] for t, arts in by_topic.items()}, ensure_ascii=False, indent=2)
