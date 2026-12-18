"""
Module Entreprises (France) : données publiques gratuites, sans clé.
- annuaire_entreprise : recherche-entreprises.api.gouv.fr (SIREN, effectif INSEE, dirigeants, CA).
- procedures_collectives : annonces BODACC « Procédures collectives » d'un SIREN.
"""

import json
import re
from typing import Annotated

from pydantic import Field

from core.http import get_json
from core.registry import command

ANNUAIRE_URL = "https://recherche-entreprises.api.gouv.fr/search"
BODACC_URL = ("https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/"
              "datasets/annonces-commerciales/records")

# Codes INSEE des tranches d'effectif salarié
TRANCHES = {
    "00": "0 salarié", "01": "1 ou 2 salariés", "02": "3 à 5 salariés", "03": "6 à 9 salariés",
    "11": "10 à 19 salariés", "12": "20 à 49 salariés", "21": "50 à 99 salariés",
    "22": "100 à 199 salariés", "31": "200 à 249 salariés", "32": "250 à 499 salariés",
    "41": "500 à 999 salariés", "42": "1 000 à 1 999 salariés", "51": "2 000 à 4 999 salariés",
    "52": "5 000 à 9 999 salariés", "53": "10 000 salariés et plus",
}


def _dirigeant(d):
    """Personne physique : « Jean Dupont » (prénom usuel + nom) ; personne morale : sa dénomination."""
    if d.get("type_dirigeant") == "personne morale" or (d.get("denomination") and not d.get("nom")):
        return {"nom": d.get("denomination"), "qualite": d.get("qualite"), "personne": "morale"}
    prenom = (d.get("prenoms") or "").split(" ")[0].strip().title()
    nom = re.sub(r"\s*\(.*?\)", "", d.get("nom") or "").strip()  # « MARRET (MARRET) » : nom d'usage répété
    nom = " ".join("-".join(x.capitalize() for x in p.split("-")) for p in nom.split(" "))
    return {"nom": " ".join(filter(None, [prenom, nom])), "qualite": d.get("qualite"), "personne": "physique"}


def _company(r):
    siege = r.get("siege") or {}
    fin = r.get("finances") or {}
    last = max(fin) if fin else None
    tranche = r.get("tranche_effectif_salarie")
    return {
        "nom": r.get("nom_complet"),
        "siren": r.get("siren"),
        "etat": "active" if r.get("etat_administratif") == "A" else "cessée",
        "effectif": TRANCHES.get(tranche, "non diffusé") + (
            f" (INSEE {r.get('annee_tranche_effectif_salarie')})" if tranche in TRANCHES else ""),
        "tranche_code": tranche,
        "categorie": r.get("categorie_entreprise"),
        "naf": r.get("activite_principale"),
        "siege": f"{siege.get('adresse') or ''}".strip(),
        "departement": siege.get("departement"),
        "date_creation": r.get("date_creation"),
        "nb_etablissements_ouverts": r.get("nombre_etablissements_ouverts"),
        "ca": fin[last].get("ca") if last else None,
        "resultat_net": fin[last].get("resultat_net") if last else None,
        "annee_finances": last,
        "idcc": (r.get("complements") or {}).get("liste_idcc"),
        "dirigeants": [_dirigeant(d) for d in (r.get("dirigeants") or [])[:8]],
    }


@command("annuaire_entreprise", cli_positional=("query",))
def annuaire_entreprise(
    query: Annotated[str, Field(description="Nom de l'entreprise, SIREN ou SIRET")],
    departement: Annotated[str | None, Field(description="Filtrer sur un département (ex. : 69)")] = None,
    limit: Annotated[int, Field(ge=1, le=10, description="Nombre maximal d'entreprises")] = 3,
) -> list[dict]:
    """Fiche publique d'une entreprise française (Annuaire des entreprises, gratuit) : SIREN, état,
    tranche d'effectif INSEE avec son année, catégorie (PME/ETI/GE), code NAF, siège, IDCC,
    dernier CA et résultat net publiés, et dirigeants inscrits (nom et qualité).

    Source à citer pour l'effectif : « Annuaire des entreprises, INSEE <année> ».
    """
    params = {"q": query, "per_page": limit, "departement": departement}
    data = get_json(ANNUAIRE_URL, params=params)
    return [_company(r) for r in data.get("results", [])[:limit]]


@command("procedures_collectives", cli_positional=("siren",))
def procedures_collectives(
    siren: Annotated[str, Field(pattern=r"^\d{3}\s?\d{3}\s?\d{3}$", description="SIREN à 9 chiffres")],
    limit: Annotated[int, Field(ge=1, le=50, description="Nombre maximal d'annonces")] = 10,
) -> dict:
    """Liste les annonces BODACC de procédure collective (sauvegarde, redressement, liquidation, plan,
    clôture) publiées pour un SIREN, de la plus récente à la plus ancienne (gratuit).

    « aucune » à true : aucune annonce trouvée, critère « pas de procédure collective » rempli.
    """
    s = siren.replace(" ", "")
    data = get_json(BODACC_URL, params={
        "where": f'registre="{s}" and familleavis_lib="Procédures collectives"',
        "order_by": "dateparution desc", "limit": limit,
        "select": "dateparution,typeavis_lib,jugement,tribunal",
    })
    annonces = []
    for r in data.get("results", []):
        try:
            j = json.loads(r.get("jugement") or "{}")
        except ValueError:
            j = {}
        annonces.append({"date": r.get("dateparution"), "nature": j.get("nature") or j.get("famille"),
                         "tribunal": r.get("tribunal")})
    return {"siren": s, "aucune": not annonces, "total": data.get("total_count", 0), "annonces": annonces}
