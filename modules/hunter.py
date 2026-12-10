"""Module Hunter.io : recherche et vérification d'emails."""

from core.config import settings
from core.http import get_json, APIError
from core.registry import command, arg

BASE_URL = "https://api.hunter.io/v2"


def _call(endpoint, **params):
    if not settings.hunter_api_key:
        raise APIError("HUNTER_API_KEY manquante (variable d'environnement ou fichier .env).")
    payload = get_json(f"{BASE_URL}/{endpoint}", params=params,
                       headers={"X-API-KEY": settings.hunter_api_key})
    return payload.get("data", {})


@command("hunter-domain", help="Emails trouvés pour un domaine",
         args=[arg("domain"), arg("--limit", type=int, default=10)])
def domain_search(domain, limit=10):
    data = _call("domain-search", domain=domain, limit=limit)
    return [
        {"email": e["value"], "prenom": e.get("first_name"), "nom": e.get("last_name"),
         "poste": e.get("position"), "confiance": e.get("confidence")}
        for e in data.get("emails", [])
    ]


@command("hunter-find", help="Trouve l'email d'une personne",
         args=[arg("domain"), arg("first_name"), arg("last_name")])
def email_finder(domain, first_name, last_name):
    d = _call("email-finder", domain=domain, first_name=first_name, last_name=last_name)
    return [{"email": d.get("email"), "confiance": d.get("score"), "poste": d.get("position")}]


@command("hunter-verify", help="Vérifie une adresse email", args=[arg("email")])
def email_verifier(email):
    d = _call("email-verifier", email=email)
    return [{"email": email, "statut": d.get("status"), "score": d.get("score")}]
