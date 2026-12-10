"""Flux RSS/Atom listés dans le champ `rss` du sujet."""
from ..models import Article, Topic
from .base import Source, log, register


@register("rss")
class RSSSource(Source):
    def fetch(self, topic: Topic) -> list[Article]:
        out: list[Article] = []
        for url in topic.rss:
            try:
                out += self.parse_feed(self.http_get(url).content, topic)
            except Exception as exc:  # un flux en panne ne bloque pas les autres
                log.warning("RSS %s : %s", url, exc)
        return out
