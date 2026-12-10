"""Socle des connecteurs. Pour ajouter une source : un fichier, une classe, @register("nom")."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import feedparser
import requests

from ..models import Article, Topic

log = logging.getLogger("veille")
REGISTRY: dict[str, type["Source"]] = {}

USER_AGENT = "Mozilla/5.0 (compatible; VeilleBot/1.0; +https://github.com/)"


def register(name: str):
    def deco(cls):
        cls.name = name
        REGISTRY[name] = cls
        return cls

    return deco


def build_source(name: str, options: dict | None = None) -> "Source":
    if name not in REGISTRY:
        raise KeyError(f"Source inconnue : {name} (dispo : {sorted(REGISTRY)})")
    return REGISTRY[name](options or {})


class Source:
    name = "base"
    timeout = 20

    def __init__(self, options: dict):
        self.options = options

    def fetch(self, topic: Topic) -> list[Article]:  # à implémenter
        raise NotImplementedError

    # -- utilitaires partagés -------------------------------------------
    def http_get(self, url: str, params: dict | None = None) -> requests.Response:
        r = requests.get(url, params=params, timeout=self.timeout, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        return r

    def parse_feed(self, content: bytes | str, topic: Topic) -> list[Article]:
        feed = feedparser.parse(content)
        out = []
        for e in feed.entries:
            title = (e.get("title") or "").strip()
            link = e.get("link") or ""
            if not title or not link:
                continue
            published = None
            for key in ("published_parsed", "updated_parsed"):
                if e.get(key):
                    published = datetime(*e[key][:6], tzinfo=timezone.utc)
                    break
            if published is None and e.get("published"):
                try:
                    published = parsedate_to_datetime(e["published"]).astimezone(timezone.utc)
                except (TypeError, ValueError):
                    pass
            publisher = ""
            src = e.get("source")
            if isinstance(src, dict):
                publisher = src.get("title", "")
            if not publisher:
                publisher = feed.feed.get("title", "")
            out.append(
                Article(
                    title=title,
                    url=link,
                    source=self.name,
                    topic_id=topic.id,
                    published=published,
                    summary=_clean_html(e.get("summary", ""))[:500],
                    publisher=publisher,
                )
            )
        return out


def _clean_html(html: str) -> str:
    import re
    from html import unescape

    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html or ""))).strip()
