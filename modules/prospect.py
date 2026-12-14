"""
Module combiné : montre comment un module peut réutiliser les autres.
Pour une entreprise : ses contacts (Hunter) + ses dernières actualités.
"""

from typing import Annotated

from pydantic import Field

from core.registry import command
from modules.hunter import Domain, domain_search
from modules.news import search_news


@command("prospect", cost="Crédits Hunter, comme hunter_domain (1 crédit par tranche de 10 contacts)")
def prospect(
    domain: Domain,
    company: Annotated[str | None, Field(
        description="Nom de l'entreprise pour la recherche d'actualités "
                    "(par défaut : le domaine sans extension)")] = None,
    limit: Annotated[int, Field(ge=1, le=100, description="Nombre maximal de contacts et d'articles")] = 5,
) -> list[dict]:
    """Construit une fiche prospect : contacts de l'entreprise (Hunter.io) et dernières actualités (Google News).

    À utiliser pour préparer une prise de contact avec une entreprise.
    Chaque ligne a un champ "type" : "contact" (email, nom, poste...) ou "actu" (titre, source, date, lien).
    """
    name = company or domain.split(".")[0]
    rows = [{"type": "contact", **c} for c in domain_search(domain, limit=limit)]
    rows += [{"type": "actu", **n} for n in search_news(name, limit=limit)]
    return rows
