"""
Module Actualités : récupère les dernières news via les flux RSS de Google News.
Aucune clé API requise. Pour passer à NewsAPI, GNews, etc., seul ce fichier change.
"""

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Annotated

from pydantic import Field

from core.config import settings
from core.http import get, APIError
from core.registry import command

SEARCH_URL = "https://news.google.com/rss/search"
TOP_URL = "https://news.google.com/rss"  # flux « à la une »

_SINCE_RE = re.compile(r"^(\d+)\s*([hd])$")


def _parse_since(since):
    """« 24h » -> timedelta(hours=24) ; « 7d » -> timedelta(days=7)."""
    m = _SINCE_RE.match(since.strip().lower())
    if not m:
        raise APIError(f"Période invalide : {since!r}. Formats acceptés : 1h, 24h, 7d...")
    n, unit = int(m.group(1)), m.group(2)
    return timedelta(hours=n) if unit == "h" else timedelta(days=n)


def _clean_title(title, source):
    """Retire le suffixe « - Source » que Google News ajoute aux titres."""
    if title and source and title.endswith(f" - {source}"):
        return title[: -len(source) - 3].strip()
    return title


@command("news", cli_positional=("query",))
def search_news(
    query: Annotated[str | None, Field(
        description="Sujet ou nom d'entreprise à rechercher (ex. : Stripe). "
                    "Laisser vide pour obtenir les titres à la une.")] = None,
    limit: Annotated[int, Field(ge=1, le=100, description="Nombre maximal d'articles à renvoyer")] = 10,
    since: Annotated[str | None, Field(
        pattern=r"^\d+\s*[hdHD]$",
        description="Ne garder que les articles plus récents que cette durée : 1h, 24h, 7d...")] = None,
    include_links: Annotated[bool, Field(
        description="Inclure le lien de chaque article (URL longue : à n'activer que si "
                    "l'utilisateur veut lire ou partager les articles)")] = False,
) -> list[dict]:
    """Donne les dernières actualités sur un sujet ou une entreprise, ou les titres à la une (Google News, gratuit).

    Sans query : les titres principaux du moment. Avec query : les articles sur ce sujet.
    Renvoie pour chaque article, du plus récent au plus ancien : titre, source,
    date (ISO 8601 avec fuseau horaire) et, si include_links est vrai, le lien.
    Les doublons (même titre) sont supprimés.
    La langue et le pays sont fixés dans la configuration (NEWS_LANG, NEWS_COUNTRY).
    """
    lang, country = settings.news_lang, settings.news_country
    params = {"hl": lang, "gl": country, "ceid": f"{country}:{lang}"}
    cutoff = datetime.now(timezone.utc) - _parse_since(since) if since else None

    if query:
        q = f"{query} when:{since.strip().lower()}" if since else query
        resp = get(SEARCH_URL, params={"q": q, **params})
    else:
        resp = get(TOP_URL, params=params)
    if not resp.ok:
        raise APIError(f"Google News HTTP {resp.status_code}")

    articles, seen = [], set()
    for item in ET.fromstring(resp.content).iter("item"):
        pub = item.findtext("pubDate")
        dt = parsedate_to_datetime(pub) if pub else None
        if cutoff and (dt is None or dt < cutoff):
            continue
        source = item.findtext("source")
        title = _clean_title(item.findtext("title"), source)
        key = re.sub(r"\W+", " ", (title or "").lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        article = {"titre": title, "source": source, "_dt": dt,
                   "date": dt.astimezone().isoformat(timespec="minutes") if dt else None}
        if include_links:
            article["lien"] = item.findtext("link")
        articles.append(article)

    oldest = datetime.min.replace(tzinfo=timezone.utc)
    articles.sort(key=lambda a: a["_dt"] or oldest, reverse=True)
    return [{k: v for k, v in a.items() if k != "_dt"} for a in articles[:limit]]
