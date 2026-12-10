"""Structures de données communes + utilitaires de normalisation."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PREFIXES = ("utm_", "mc_", "pk_")
_TRACKING_KEYS = {"fbclid", "gclid", "ref", "xtor", "cmpid", "at_medium", "at_campaign", "oc"}

_STOPWORDS = set(
    """le la les l de des du d un une et en à a au aux pour par sur dans avec sans ce cette ces
    qui que quoi est sont été être son sa ses leur leurs plus moins pas ne se s il elle ils elles
    on nous vous the of to in and for on with is are was were be by at as an it its from this that
    after over new how why what""".split()
)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def norm_text(text: str) -> str:
    """minuscules, sans accents, espaces simples — pour les comparaisons de mots-clés."""
    return " " + re.sub(r"\s+", " ", strip_accents(text or "").lower()).strip() + " "


def tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", strip_accents(text or "").lower())
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def normalize_url(url: str) -> str:
    parts = urlsplit((url or "").strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PREFIXES) and k.lower() not in _TRACKING_KEYS
    ]
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return urlunsplit(("https", netloc, parts.path.rstrip("/"), urlencode(query), ""))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Topic:
    id: str
    name: str
    queries: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    rss: list[str] = field(default_factory=list)
    boost: dict[str, float] = field(default_factory=dict)
    must_any: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    lang: str = "fr"
    country: str = "FR"
    max_age_hours: float = 48
    min_score: float = 1.0
    half_life_hours: float = 24


@dataclass
class Article:
    title: str
    url: str
    source: str  # connecteur qui l'a trouvé (google_news, gdelt, ...)
    topic_id: str
    published: datetime | None = None
    summary: str = ""
    publisher: str = ""
    score: float = 0.0
    cluster_size: int = 1  # nb de sources/articles couvrant la même info
    extra: dict = field(default_factory=dict)

    @property
    def uid(self) -> str:
        return hashlib.sha1(normalize_url(self.url).encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {
            "uid": self.uid,
            "topic": self.topic_id,
            "title": self.title,
            "url": self.url,
            "publisher": self.publisher,
            "source": self.source,
            "published": self.published.isoformat() if self.published else None,
            "summary": self.summary,
            "score": round(self.score, 2),
            "cluster_size": self.cluster_size,
        }
