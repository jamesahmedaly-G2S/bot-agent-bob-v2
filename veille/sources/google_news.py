"""Google News via son flux RSS de recherche public (sans clé).

Syntaxe de requête Google : guillemets pour une expression exacte, OR, -exclusion,
when:1d pour limiter à 24 h, site:lemonde.fr, etc.
"""
import re

from ..models import Article, Topic
from .base import Source, log, register

URL = "https://news.google.com/rss/search"


@register("google_news")
class GoogleNewsSource(Source):
    def fetch(self, topic: Topic) -> list[Article]:
        out: list[Article] = []
        when = self.options.get("when", "2d")
        for q in topic.queries:
            params = {
                "q": f"{q} when:{when}" if when and "when:" not in q else q,
                "hl": topic.lang,
                "gl": topic.country,
                "ceid": f"{topic.country}:{topic.lang}",
            }
            try:
                articles = self.parse_feed(self.http_get(URL, params).content, topic)
            except Exception as exc:
                log.warning("Google News '%s' : %s", q, exc)
                continue
            for a in articles:
                # Les titres Google News finissent par " - Nom du média"
                if a.publisher and a.title.endswith(f" - {a.publisher}"):
                    a.title = a.title[: -len(a.publisher) - 3].strip()
                else:
                    a.title = re.sub(r"\s+-\s+[^-]{2,60}$", "", a.title)
                a.summary = ""  # le résumé Google News ne fait que répéter le titre
                a.extra["query"] = q
            out += articles
        return out
