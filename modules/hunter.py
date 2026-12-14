"""Module Hunter.io : recherche et vérification d'emails professionnels."""

from datetime import date
from typing import Annotated

from pydantic import Field

from core import cache
from core.config import settings
from core.email_status import FROM_HUNTER, INCONNU
from core.http import get_json, APIError
from core.registry import command

BASE_URL = "https://api.hunter.io/v2"
VERIFY_CACHE_DAYS = 30

Domain = Annotated[str, Field(description="Nom de domaine de l'entreprise, sans http ni www. Ex. : stripe.com")]


def _call(endpoint, **params):
    if not settings.hunter_api_key:
        raise APIError("HUNTER_API_KEY manquante (variable d'environnement ou fichier .env).")
    payload = get_json(f"{BASE_URL}/{endpoint}", params=params,
                       headers={"X-API-KEY": settings.hunter_api_key})
    return payload.get("data", {})


@command("hunter_credits", cost="Gratuit")
def credits() -> dict:
    """Indique le solde de crédits Hunter.io restant, avant de lancer une recherche payante.

    Renvoie : offre, crédits utilisés / disponibles / restants, date de renouvellement,
    et le coût unitaire d'une recherche et d'une vérification.
    """
    d = _call("account")
    req = d.get("requests", {})
    c = req.get("credits", {})
    return {
        "offre": d.get("plan_name"),
        "credits_restants": c.get("remaining"),
        "credits_utilises": c.get("used"),
        "credits_disponibles": c.get("available"),
        "renouvellement": d.get("reset_date"),
        "cout_recherche": req.get("searches", {}).get("credit_cost"),
        "cout_verification": req.get("verifications", {}).get("credit_cost"),
    }


@command("hunter_domain", cost="1 crédit Hunter par tranche de 10 emails renvoyés")
def domain_search(
    domain: Domain,
    limit: Annotated[int, Field(ge=1, le=100, description="Nombre maximal d'emails à renvoyer")] = 10,
) -> list[dict]:
    """Liste les emails professionnels connus pour un domaine d'entreprise (Hunter.io).

    À utiliser pour trouver des contacts dans une entreprise quand on connaît son site web.
    Renvoie pour chaque contact : email, prénom, nom, poste et score de confiance (0-100).
    """
    data = _call("domain-search", domain=domain, limit=limit)
    return [
        {"email": e["value"], "prenom": e.get("first_name"), "nom": e.get("last_name"),
         "poste": e.get("position"), "confiance": e.get("confidence")}
        for e in data.get("emails", [])
    ]


@command("hunter_find", cost="1 crédit Hunter par email trouvé")
def email_finder(
    domain: Domain,
    first_name: Annotated[str, Field(description="Prénom de la personne")],
    last_name: Annotated[str, Field(description="Nom de famille de la personne")],
) -> dict:
    """Trouve l'adresse email professionnelle d'une personne précise dans une entreprise (Hunter.io).

    À utiliser quand on connaît le nom de la personne et le domaine de son entreprise.
    Renvoie l'email trouvé (ou null), un score de confiance (0-100) et le poste si connu.
    """
    d = _call("email-finder", domain=domain, first_name=first_name, last_name=last_name)
    return {"email": d.get("email"), "confiance": d.get("score"), "poste": d.get("position")}


@command("hunter_verify", cost="0,5 crédit Hunter par vérification (gratuit si déjà vérifiée "
                              f"dans les {VERIFY_CACHE_DAYS} derniers jours : résultat en cache)")
def email_verifier(
    email: Annotated[str, Field(description="Adresse email à vérifier")],
) -> dict:
    """Vérifie une adresse email de façon détaillée (Hunter.io).

    Renvoie : statut (valide, invalide, accept_all, webmail, jetable, inconnu), score (0-100)
    et le détail qui l'explique : syntaxe correcte, serveurs mail présents, réponse SMTP,
    domaine accept_all, webmail, adresse jetable, adresse incohérente (gibberish), bloquée,
    et les pages web où l'adresse a été trouvée (nombre et 3 exemples).
    Le résultat est mis en cache 30 jours (champ "cache" : true si aucun crédit n'a été dépensé).
    Pour une simple vérification gratuite, préférer email_check.
    """
    key = email.strip().lower()
    cached = cache.get("hunter_verify", key)
    if cached is not None:
        return {**cached, "cache": True}

    d = _call("email-verifier", email=key)
    sources = d.get("sources") or []
    result = {
        "email": key,
        "statut": FROM_HUNTER.get(d.get("status"), INCONNU),
        "score": d.get("score"),
        "syntaxe_ok": d.get("regexp"),
        "serveurs_mail": d.get("mx_records"),
        "smtp_serveur": d.get("smtp_server"),
        "smtp_check": d.get("smtp_check"),
        "accept_all": d.get("accept_all"),
        "webmail": d.get("webmail"),
        "jetable": d.get("disposable"),
        "gibberish": d.get("gibberish"),
        "bloque": d.get("block"),
        "nb_sources": len(sources),
        "sources": [{"page": s.get("uri"), "vue_le": s.get("last_seen_on")} for s in sources[:3]],
        "verifie_le": date.today().isoformat(),
    }
    cache.set("hunter_verify", key, result, ttl_days=VERIFY_CACHE_DAYS)
    return {**result, "cache": False}
