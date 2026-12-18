"""
Module Web : recherche sur le web et lecture de pages.

Recherche : via une API de recherche (les moteurs renvoient des résultats faussés ou bloquent
les requêtes de script). Fournisseur choisi par WEB_SEARCH_PROVIDER, clé dans WEB_SEARCH_API_KEY :
  - brave  : https://api.search.brave.com (offre gratuite)
  - tavily : https://tavily.com (1 000 requêtes gratuites par mois)
  - serper : https://serper.dev (résultats Google, 2 500 requêtes gratuites)
Lecture d'une page : gratuite, sans clé.
"""

import html
import re
from typing import Annotated

from pydantic import Field

from core.config import settings
from core.http import get, get_json, APIError
from core.registry import command

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.6",
}
_TAG_RE = re.compile(r"<[^>]+>")


def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub(" ", fragment or ""))).strip()


def _brave(query, limit, key):
    d = get_json("https://api.search.brave.com/res/v1/web/search",
                 params={"q": query, "count": min(limit, 20), "country": "FR", "search_lang": "fr"},
                 headers={"X-Subscription-Token": key, "Accept": "application/json"})
    return [{"titre": _text(r.get("title")), "url": r.get("url"), "extrait": _text(r.get("description"))}
            for r in (d.get("web") or {}).get("results", [])]


def _tavily(query, limit, key):
    d = get_json("https://api.tavily.com/search", method="POST",
                 json={"query": query, "max_results": min(limit, 20), "search_depth": "basic"},
                 headers={"Authorization": f"Bearer {key}"})
    return [{"titre": r.get("title"), "url": r.get("url"), "extrait": _text(r.get("content"))[:400]}
            for r in d.get("results", [])]


def _serper(query, limit, key):
    d = get_json("https://google.serper.dev/search", method="POST",
                 json={"q": query, "num": min(limit, 20), "gl": "fr", "hl": "fr"},
                 headers={"X-API-KEY": key})
    return [{"titre": r.get("title"), "url": r.get("link"), "extrait": r.get("snippet", "")}
            for r in d.get("organic", [])]


PROVIDERS = {"brave": _brave, "tavily": _tavily, "serper": _serper}


@command("web_search", cli_positional=("query",))
def web_search(
    query: Annotated[str, Field(description="Requête, avec les opérateurs habituels : "
                                            "\"expression exacte\", site:linkedin.com/in ...")],
    limit: Annotated[int, Field(ge=1, le=20, description="Nombre maximal de résultats")] = 8,
) -> list[dict]:
    """Recherche sur le web et renvoie titre, url et extrait de chaque résultat.

    Utile pour vérifier une entreprise (presse, site, Pappers), trouver un dirigeant en poste
    (ex. : site:linkedin.com/in "directeur financier" "Nom de l'entreprise") ou une page LinkedIn
    entreprise (site:linkedin.com/company ...). Les extraits suffisent souvent : ne lire une page
    avec web_page que si nécessaire.
    """
    provider = settings.web_search_provider.lower()
    if provider not in PROVIDERS:
        raise APIError(f"WEB_SEARCH_PROVIDER inconnu : {provider!r} (choix : {', '.join(PROVIDERS)}).")
    if not settings.web_search_api_key:
        raise APIError("WEB_SEARCH_API_KEY manquante : créer une clé gratuite chez le fournisseur "
                       f"« {provider} » et l'ajouter au fichier .env.")
    try:
        return PROVIDERS[provider](query, limit, settings.web_search_api_key)[:limit]
    except APIError as e:
        if re.search(r"HTTP (401|403|422)\b", str(e)):
            raise APIError(f"Clé refusée par « {provider} » : vérifier que WEB_SEARCH_API_KEY vient bien de ce "
                           f"fournisseur (WEB_SEARCH_PROVIDER = brave, tavily ou serper). Détail : {e}") from e
        raise


@command("web_page", cli_positional=("url",))
def web_page(
    url: Annotated[str, Field(description="Adresse de la page à lire (http ou https)")],
    max_chars: Annotated[int, Field(ge=200, le=50000, description="Longueur maximale du texte renvoyé")] = 4000,
    contient: Annotated[str | None, Field(
        description="Ne garder que les passages autour de ce mot (insensible à la casse) "
                    "pour économiser du texte")] = None,
) -> dict:
    """Lit une page web (gratuit) et renvoie son titre et son texte brut (sans HTML, scripts ni menus), tronqué.

    Avec « contient », ne renvoie que les passages (±300 caractères) qui contiennent ce mot.
    """
    if not url.startswith(("http://", "https://")):
        raise APIError("L'adresse doit commencer par http:// ou https://")
    resp = get(url, headers=BROWSER_HEADERS, max_retries=2)
    if not resp.ok:
        raise APIError(f"Page HTTP {resp.status_code}")
    if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.apparent_encoding
    raw = resp.text
    title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    body = re.sub(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    text = _text(body)
    if contient:
        spans, low, word = [], text.lower(), contient.lower()
        for m in re.finditer(re.escape(word), low):
            a, b = max(0, m.start() - 300), min(len(text), m.end() + 300)
            if spans and a <= spans[-1][1]:
                spans[-1] = (spans[-1][0], b)
            else:
                spans.append((a, b))
        text = " […] ".join(text[a:b] for a, b in spans) if spans else ""
    return {"url": resp.url, "titre": _text(title.group(1)) if title else "",
            "texte": text[:max_chars], "tronque": len(text) > max_chars}
