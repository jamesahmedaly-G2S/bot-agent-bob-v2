"""
Module Actualités : récupère les dernières news via le flux RSS de Google News.
Aucune clé API requise. Pour passer à NewsAPI, GNews, etc., seul ce fichier change.
"""

import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from core.config import settings
from core.http import get, APIError
from core.registry import command, arg

RSS_URL = "https://news.google.com/rss/search"


@command("news", help="Dernières actualités sur un sujet ou une entreprise",
         args=[arg("query"), arg("--limit", type=int, default=10)])
def search_news(query, limit=10):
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
