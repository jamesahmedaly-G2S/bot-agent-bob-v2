"""Hacker News via l'API Algolia (gratuite, sans clé)."""
from datetime import datetime, timedelta, timezone

from ..models import Article, Topic, utcnow
from .base import Source, log, register

URL = "https://hn.algolia.com/api/v1/search_by_date"


@register("hackernews")
class HackerNewsSource(Source):
    def fetch(self, topic: Topic) -> list[Article]:
        out: list[Article] = []
        since = int((utcnow() - timedelta(hours=topic.max_age_hours)).timestamp())
        min_points = int(self.options.get("min_points", 0))
        for q in topic.queries:
            params = {
                "query": q.replace(" OR ", " "),
                "tags": "story",
                "numericFilters": f"created_at_i>{since},points>={min_points}",
                "hitsPerPage": 50,
            }
            try:
                hits = self.http_get(URL, params).json().get("hits", [])
            except Exception as exc:
                log.warning("HN '%s' : %s", q, exc)
                continue
            for h in hits:
                item_url = f"https://news.ycombinator.com/item?id={h['objectID']}"
                out.append(
                    Article(
                        title=(h.get("title") or "").strip(),
                        url=h.get("url") or item_url,
                        source=self.name,
                        topic_id=topic.id,
                        published=datetime.fromtimestamp(h["created_at_i"], tz=timezone.utc),
                        publisher="Hacker News",
                        summary=f"{h.get('points', 0)} points, {h.get('num_comments', 0)} commentaires — {item_url}",
                        extra={"query": q, "points": h.get("points", 0)},
                    )
                )
        return [a for a in out if a.title]
