"""GDELT DOC 2.0 : base mondiale d'actualités, gratuite et sans clé.

Limite : environ 1 requête toutes les 5 s, d'où la pause entre deux requêtes.
"""
import time
from datetime import datetime, timezone

from ..models import Article, Topic
from .base import Source, log, register

URL = "https://api.gdeltproject.org/api/v2/doc/doc"


def _gdelt_query(q: str) -> str:
    # GDELT exige des parenthèses autour des OR et des guillemets pour les expressions
    if " OR " in q:
        return f"({q})"
    if " " in q and not q.startswith('"'):
        return f'"{q}"'
    return q


@register("gdelt")
class GdeltSource(Source):
    pause = 5.5

    def fetch(self, topic: Topic) -> list[Article]:
        out: list[Article] = []
        lang = self.options.get("sourcelang")
        for i, q in enumerate(topic.queries):
            if i:
                time.sleep(self.pause)
            query = _gdelt_query(q) + (f" sourcelang:{lang}" if lang else "")
            params = {
                "query": query,
                "mode": "ArtList",
                "format": "json",
                "sort": "DateDesc",
                "maxrecords": self.options.get("max_records", 50),
                "timespan": self.options.get("timespan", "1d"),
            }
            try:
                data = self.http_get(URL, params).json()
            except Exception as exc:  # GDELT renvoie parfois du texte au lieu de JSON
                log.warning("GDELT '%s' : %s", q, exc)
                continue
            for item in data.get("articles", []):
                published = None
                if item.get("seendate"):
                    try:
                        published = datetime.strptime(item["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                    except ValueError:
                        pass
                out.append(
                    Article(
                        title=item.get("title", "").strip(),
                        url=item.get("url", ""),
                        source=self.name,
                        topic_id=topic.id,
                        published=published,
                        publisher=item.get("domain", ""),
                        extra={"query": q, "lang": item.get("language")},
                    )
                )
        return [a for a in out if a.title and a.url]
