"""Module Hunter.io : recherche et vérification d'emails professionnels."""

import time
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
DISCOVER_RETRIES, DISCOVER_WAIT = 3, 20  # limite de débit Hunter : nouvelles tentatives espacées (s)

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


@command("hunter_discover", cost="Gratuit")
def discover(
    query: Annotated[str | None, Field(
        description="Recherche en langage naturel (ex. : « entreprises de propreté en Bretagne »)")] = None,
    industries: Annotated[list[str] | None, Field(
        description="Secteurs Hunter, en anglais (ex. : « Transportation, Logistics, Supply Chain and Storage », "
                    "« Construction », « Food and Beverage Manufacturing », « Hospitality »)")] = None,
    headcount: Annotated[list[str] | None, Field(
        description="Tranches d'effectif : 1-10, 11-50, 51-200, 201-500, 501-1000, 1001-5000, 5001-10000, 10001+")] = None,
    country: Annotated[str, Field(description="Pays du siège, code ISO à 2 lettres")] = "FR",
    city: Annotated[str | None, Field(description="Ville du siège (optionnel)")] = None,
    keywords: Annotated[list[str] | None, Field(description="Mots-clés présents dans la description de l'entreprise")] = None,
    offset: Annotated[int, Field(ge=0, description="Décalage, pour paginer par 100")] = 0,
) -> dict:
    """Trouve des entreprises par critères (Hunter Discover, gratuit, 100 par page) : pays et ville du siège,
    secteur, tranche d'effectif, mots-clés, ou requête en langage naturel.

    Renvoie le nombre total de résultats et, pour chaque entreprise : domaine, nom et nombre d'emails
    connus de Hunter. Suite logique : prospect_existe, puis annuaire_entreprise, puis hunter_domain.
    """
    loc = {"country": country.upper()}
    if city:
        loc["city"] = city
    body = {"headquarters_location": {"include": [loc]}, "limit": 100, "offset": offset}
    if query:
        body["query"] = query
    if industries:
        body["industry"] = {"include": industries}
    if headcount:
        body["headcount"] = headcount
    if keywords:
        body["keywords"] = {"include": keywords, "match": "any"}
    if not settings.hunter_api_key:
        raise APIError("HUNTER_API_KEY manquante (variable d'environnement ou fichier .env).")
    for attempt in range(DISCOVER_RETRIES + 1):
        try:
            payload = get_json(f"{BASE_URL}/discover", method="POST", json=body,
                               headers={"X-API-KEY": settings.hunter_api_key})
            break
        except APIError as e:  # Hunter signale la limite de débit par un HTTP 403 « too_many_requests »
            if "too_many_requests" not in str(e) or attempt == DISCOVER_RETRIES:
                raise
            time.sleep(DISCOVER_WAIT * (attempt + 1))
    return {
        "total": (payload.get("meta") or {}).get("results"),
        "entreprises": [
            {"domaine": c.get("domain"), "nom": c.get("organization"),
             "emails_connus": (c.get("emails_count") or {}).get("personal")}
            for c in payload.get("data") or []
        ],
    }


@command("hunter_entreprise", cost="0,2 crédit Hunter (résultat en cache 30 jours)")
def company(domain: Domain) -> dict:
    """Fiche d'une entreprise à partir de son domaine (Hunter Company Enrichment) : nom, page LinkedIn,
    effectif estimé, secteur, ville, année de création, et nombre de contacts connus par service
    (finance, rh, direction : gratuit) pour savoir si hunter_domain trouvera un DAF ou un DRH.
    """
    key = domain.strip().lower()
    cached = cache.get("hunter_entreprise", key)
    if cached is not None:
        return {**cached, "cache": True}
    d = _call("companies/find", domain=key)
    counts = _call("email-count", domain=key)  # gratuit
    dep = counts.get("department") or {}
    li = (d.get("linkedin") or {}).get("handle")
    metrics, geo, cat = d.get("metrics") or {}, d.get("geo") or {}, d.get("category") or {}
    result = {
        "domaine": key, "nom": d.get("name"),
        "linkedin": f"https://www.linkedin.com/{li}" if li else None,
        "effectif_estime": metrics.get("employeesCount"), "tranche_effectif": metrics.get("employees"),
        "secteur": cat.get("industry"), "ville": geo.get("city"), "pays": geo.get("countryCode"),
        "creation": d.get("foundedYear"),
        "contacts_connus": {"total": counts.get("personal_emails"), "finance": dep.get("finance & accounting"),
                            "rh": dep.get("hr"), "direction": dep.get("executive")},
    }
    cache.set("hunter_entreprise", key, result, ttl_days=VERIFY_CACHE_DAYS)
    return {**result, "cache": False}


@command("hunter_domain", cost="1 crédit Hunter par tranche de 10 emails renvoyés (rien si aucun)")
def domain_search(
    domain: Domain,
    limit: Annotated[int, Field(ge=1, le=100, description="Nombre maximal d'emails à renvoyer")] = 10,
    departments: Annotated[list[str] | None, Field(
        description="Filtrer par service : finance, hr, executive, management, sales, legal, operations...")] = None,
    seniority: Annotated[list[str] | None, Field(
        description="Filtrer par séniorité : junior, senior, executive")] = None,
) -> dict:
    """Liste les contacts professionnels connus pour un domaine d'entreprise (Hunter.io) et les infos
    de l'entreprise (nom, secteur, effectif, ville, page LinkedIn).

    Pour une prospection : departments=["finance","hr","executive"] cible DAF, DRH et direction.
    Renvoie pour chaque contact : email, prénom, nom, poste, service, séniorité, score de confiance
    (0-100), profil LinkedIn et nombre de sources web.
    """
    params = {"domain": domain, "limit": limit, "type": "personal"}
    if departments:
        params["department"] = ",".join(departments)
    if seniority:
        params["seniority"] = ",".join(seniority)
    data = _call("domain-search", **params)
    return {
        "entreprise": {
            "nom": data.get("organization"), "secteur": data.get("industry"),
            "effectif": data.get("headcount"), "ville": data.get("city"), "pays": data.get("country"),
            "linkedin": data.get("linkedin"), "accept_all": data.get("accept_all"),
        },
        "contacts": [
            {"email": e["value"], "prenom": e.get("first_name"), "nom": e.get("last_name"),
             "poste": e.get("position"), "service": e.get("department"), "seniorite": e.get("seniority"),
             "confiance": e.get("confidence"), "linkedin": e.get("linkedin"),
             "nb_sources": len(e.get("sources") or [])}
            for e in data.get("emails", [])
        ],
    }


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
