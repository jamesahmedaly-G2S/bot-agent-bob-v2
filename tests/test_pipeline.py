"""Tests hors-ligne : une fausse source remplace le réseau."""
from datetime import timedelta

from veille.config import Config
from veille.models import Article, Topic, normalize_url, utcnow
from veille.outputs import to_agent_context
from veille.pipeline import run
from veille.scoring import cluster, score_and_filter
from veille.sources import REGISTRY, Source, register
from veille.store import Store

NOW = utcnow()

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Flux test</title>
<item><title>Mistral AI lance un nouvel agent open source - Le Monde</title>
<link>https://example.com/a?utm_source=x</link><pubDate>{d}</pubDate>
<source url="https://lemonde.fr">Le Monde</source></item>
</channel></rss>"""


@register("fake")
class FakeSource(Source):
    batch: list = []

    def fetch(self, topic):
        return [Article(topic_id=topic.id, source="fake", **kw) for kw in self.batch]


def topic(**kw):
    base = dict(id="ia", name="IA", queries=["ia"], sources=["fake"], boost={"agent": 2, "open source": 1},
                exclude=["horoscope"], max_age_hours=48)
    base.update(kw)
    return Topic(**base)


def test_normalize_url_strips_tracking():
    assert normalize_url("http://www.x.com/a/?utm_source=t&id=3#top") == "https://x.com/a?id=3"


def test_scoring_and_filters():
    t = topic()
    arts = [
        Article("Un nouvel agent IA", "https://a.fr/1", "fake", "ia", NOW),
        Article("Actu IA générale", "https://a.fr/2", "fake", "ia", NOW),
        Article("Horoscope et IA", "https://a.fr/3", "fake", "ia", NOW),
        Article("Vieille news agent", "https://a.fr/4", "fake", "ia", NOW - timedelta(days=5)),
    ]
    kept = score_and_filter(arts, t, NOW)
    assert [a.url for a in kept] == ["https://a.fr/1", "https://a.fr/2"]
    assert kept[0].score > kept[1].score


def test_must_any_and_accents():
    t = topic(must_any=["régulation"])
    arts = [Article("La regulation de l'IA avance", "https://a.fr/1", "fake", "ia", NOW),
            Article("Rien à voir", "https://a.fr/2", "fake", "ia", NOW)]
    assert len(score_and_filter(arts, t, NOW)) == 1


def test_cluster_merges_same_story():
    t = topic()
    arts = score_and_filter([
        Article("OpenAI dévoile un nouvel agent autonome", "https://a.fr/1", "fake", "ia", NOW, publisher="A"),
        Article("OpenAI dévoile son nouvel agent autonome", "https://b.fr/1", "fake", "ia", NOW, publisher="B"),
        Article("La CNIL publie un guide sur les données", "https://c.fr/1", "fake", "ia", NOW, publisher="C"),
    ], t, NOW)
    out = cluster(arts)
    assert len(out) == 2 and out[0].cluster_size == 2


def test_google_news_title_cleanup():
    from veille.sources.google_news import GoogleNewsSource

    src = GoogleNewsSource({})
    arts = src.parse_feed(RSS.format(d=NOW.strftime("%a, %d %b %Y %H:%M:%S GMT")), topic())
    assert arts[0].publisher == "Le Monde" and arts[0].published is not None


def test_full_run_dedups_across_runs(tmp_path):
    cfg = Config(settings={"db_path": str(tmp_path / "v.db"), "export_path": str(tmp_path / "l.json")},
                 topics=[topic()])
    FakeSource.batch = [dict(title="Anthropic sort un agent open source", url="https://x.fr/1", published=NOW)]
    first = run(cfg)
    assert len(first["ia"]) == 1
    # 2e passage : même info reprise par un autre média -> pas de doublon, mais cluster incrémenté
    FakeSource.batch = [dict(title="Anthropic sort un agent open source !", url="https://y.fr/9", published=NOW,
                             publisher="Autre")]
    second = run(cfg)
    assert second["ia"] == []
    stored = Store(tmp_path / "v.db").query("ia")
    assert len(stored) == 1 and stored[0].cluster_size == 2
    assert "Anthropic" in to_agent_context({"ia": stored})
    assert (tmp_path / "l.json").exists()


def test_registry_has_builtin_sources():
    assert {"rss", "google_news", "gdelt", "hackernews"} <= set(REGISTRY)
