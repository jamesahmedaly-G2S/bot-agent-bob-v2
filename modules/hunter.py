"""Module Hunter.io : recherche et vérification d'emails professionnels."""

from typing import Annotated

from pydantic import Field

from core.config import settings
from core.http import get_json, APIError
from core.registry import command

BASE_URL = "https://api.hunter.io/v2"

Domain = Annotated[str, Field(description="Nom de domaine de l'entreprise, sans http ni www. Ex. : stripe.com")]


def _call(endpoint, **params):
    if not settings.hunter_api_key:
        raise APIError("HUNTER_API_KEY manquante (variable d'environnement ou fichier .env).")
    payload = get_json(f"{BASE_URL}/{endpoint}", params=params,
                       headers={"X-API-KEY": settings.hunter_api_key})
    return payload.get("data", {})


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
) -> list[dict]:
    """Trouve l'adresse email professionnelle d'une personne précise dans une entreprise (Hunter.io).

    À utiliser quand on connaît le nom de la personne et le domaine de son entreprise.
    Renvoie l'email trouvé, un score de confiance (0-100) et le poste si connu.
    """
    d = _call("email-finder", domain=domain, first_name=first_name, last_name=last_name)
    return [{"email": d.get("email"), "confiance": d.get("score"), "poste": d.get("position")}]


@command("hunter_verify", cost="0,5 crédit Hunter par vérification")
def email_verifier(
    email: Annotated[str, Field(description="Adresse email à vérifier")],
) -> list[dict]:
    """Vérifie si une adresse email existe et peut recevoir des messages (Hunter.io).

    Renvoie un statut (valid, invalid, accept_all, webmail, disposable, unknown) et un score (0-100).
    """
    d = _call("email-verifier", email=email)
    return [{"email": email, "statut": d.get("status"), "score": d.get("score")}]
