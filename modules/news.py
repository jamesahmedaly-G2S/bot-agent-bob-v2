"""
Module Actualités : récupère les dernières news via le flux RSS de Google News.
Aucune clé API requise. Pour passer à NewsAPI, GNews, etc., seul ce fichier change.
"""

import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Annotated

from pydantic import Field

from core.config import settings
from core.http import get, APIError
from core.registry import command

RSS_URL = "https://news.google.com/rss/search"


@command("news")
def search_news(
    query: Annotated[str, Field(description="Sujet ou nom d'entreprise à rechercher. Ex. : Stripe")],
    limit: Annotated[int, Field(ge=1, le=100, description="Nombre maximal d'articles à renvoyer")] = 10,
) -> list[dict]:
    """Recherche les dernières actualités sur un sujet ou une entreprise (Google News, gratuit).

    À utiliser pour la veille ou pour préparer un contact commercial.
    Renvoie pour chaque article : titre, source, date (AAAA-MM-JJ HH:MM) et lien.
    La langue et le pays de recherche sont fixés dans la configuration (NEWS_LANG, NEWS_COUNTRY).
    """
    lang, country = settings.news_lang, settings.news_country
    resp = get(RSS_URL, params={"q": query, "hl": lang, "gl": country,
                                "ceid": f"{country}:{lang}"})
    if not resp.ok:
        raise APIError(f"Google News HTTP {resp.status_code}")

    root = ET.fromstring(resp.content)
    results = []
    for item in root.iter("item"):
        pub = item.findtext("pubDate")
        results.append({
            "titre": item.findtext("title"),
            "source": item.findtext("source"),
            "date": parsedate_to_datetime(pub).strftime("%Y-%m-%d %H:%M") if pub else None,
            "lien": item.findtext("link"),
        })
        if len(results) >= limit:
            break
    return results
