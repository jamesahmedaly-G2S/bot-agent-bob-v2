"""
Module combiné : montre comment un module peut réutiliser les autres.
Pour une entreprise : ses contacts (Hunter) + ses dernières actualités.
"""

from core.registry import command, arg
from modules.hunter import domain_search
from modules.news import search_news


@command("prospect", help="Fiche prospect : contacts + actualités d'une entreprise",
         args=[arg("domain"), arg("--company", help="Nom pour la recherche d'actus"),
               arg("--limit", type=int, default=5)])
def prospect(domain, company=None, limit=5):
    name = company or domain.split(".")[0]
    rows = [{"type": "contact", **c} for c in domain_search(domain, limit=limit)]
    rows += [{"type": "actu", **n} for n in search_news(name, limit=limit)]
    return rows
