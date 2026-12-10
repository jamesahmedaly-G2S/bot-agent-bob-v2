"""Filtrage, score de pertinence et regroupement des doublons (même info, plusieurs médias)."""
from __future__ import annotations

from datetime import datetime

from .models import Article, Topic, norm_text, tokens, utcnow

SIMILARITY = 0.55  # seuil Jaccard sur les mots du titre pour considérer 2 articles identiques


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def relevance(article: Article, topic: Topic) -> float | None:
    """Score brut (sans l'âge). None = article rejeté."""
    title = norm_text(article.title)
    text = norm_text(f"{article.title} {article.summary}")
    if any(norm_text(x).strip() in text for x in topic.exclude):
        return None
    if topic.must_any and not any(norm_text(x).strip() in text for x in topic.must_any):
        return None
    score = 1.0
    for kw, weight in topic.boost.items():
        k = norm_text(kw)  # entouré d'espaces => mot entier
        if k in title:
            score += 2 * weight
        elif k in text:
            score += weight
    return score


def recency_factor(published: datetime | None, half_life_hours: float, now: datetime) -> float:
    if published is None:
        return 0.5
    age_h = max(0.0, (now - published).total_seconds() / 3600)
    return max(0.2, 0.5 ** (age_h / half_life_hours))


def score_and_filter(articles: list[Article], topic: Topic, now: datetime | None = None) -> list[Article]:
    now = now or utcnow()
    kept = []
    for a in articles:
        if a.published and (now - a.published).total_seconds() > topic.max_age_hours * 3600:
            continue
        rel = relevance(a, topic)
        if rel is None or rel < topic.min_score:
            continue
        a.extra["relevance"] = rel
        a.score = rel * recency_factor(a.published, topic.half_life_hours, now)
        kept.append(a)
    return kept


def cluster(articles: list[Article]) -> list[Article]:
    """Regroupe les articles qui parlent de la même chose et garde le meilleur.

    Plus une info est reprise par de médias différents, plus son score monte.
    """
    groups: list[list[Article]] = []
    sigs: list[set[str]] = []
    seen_uids: set[str] = set()
    for a in sorted(articles, key=lambda x: x.score, reverse=True):
        if a.uid in seen_uids:
            continue
        seen_uids.add(a.uid)
        t = tokens(a.title)
        for i, sig in enumerate(sigs):
            if jaccard(t, sig) >= SIMILARITY:
                groups[i].append(a)
                break
        else:
            groups.append([a])
            sigs.append(t)
    out = []
    for g in groups:
        best = g[0]
        publishers = {x.publisher or x.source for x in g}
        best.cluster_size = len(publishers)
        best.score += 0.5 * (best.cluster_size - 1)
        best.extra["also"] = [x.url for x in g[1:]][:5]
        out.append(best)
    return sorted(out, key=lambda x: x.score, reverse=True)
