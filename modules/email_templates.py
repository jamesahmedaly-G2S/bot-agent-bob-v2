"""
Module Modèles d'emails : permet à l'IA de choisir un modèle, de le récupérer,
puis de vérifier qu'elle a bien remplacé toutes les variables {{...}}.

Parcours type de l'IA :
  1. lister_templates(...)          -> choisir un code (métadonnées seulement, léger)
  2. get_template(code)             -> sujet + corps avec les variables {{...}}
  3. rédiger en remplaçant les variables
  4. verifier_variables_email(texte) -> s'assurer qu'il ne reste aucune {{variable}}

Le stockage (JSON, SQLite...) est géré par core/template_store.py.
"""

from typing import Annotated

from pydantic import Field

from core import template_store
from core.registry import command
from core.template_store import VARIABLE_RE


@command("lister_templates", cost="Gratuit (local)")
def lister_templates(
    categorie: Annotated[str | None, Field(
        description="Type d'email : prospection, relance_1, relance_2, apres_rdv... "
                    "Laisser vide pour toutes les catégories.")] = None,
    langue: Annotated[str | None, Field(
        description="Code langue : fr, en... Laisser vide pour toutes les langues.")] = None,
    secteur: Annotated[str | None, Field(
        description="Secteur d'activité visé (ex. saas). Laisser vide pour tous ; "
                    "les modèles génériques ont un secteur null.")] = None,
) -> list[dict]:
    """Liste les modèles d'emails disponibles (actifs), avec leurs métadonnées seulement.

    À appeler en premier pour choisir un modèle avant de rédiger un email de prospection,
    de relance ou de suivi. Ne renvoie pas le texte des modèles (pour économiser le contexte) :
    utiliser ensuite get_template avec le code choisi.
    Renvoie pour chaque modèle : code, titre, categorie, langue, secteur, ton, variables.
    Renvoie une liste vide si aucun modèle ne correspond aux filtres.
    """
    keys = ("code", "titre", "categorie", "langue", "secteur", "ton", "variables")
    templates = template_store.list_templates(template_store.get_store(), categorie, langue, secteur)
    return [{k: getattr(t, k) for k in keys} for t in templates]


@command("get_template", cost="Gratuit (local)")
def get_template(
    code: Annotated[str, Field(description="Code du modèle, tel que renvoyé par lister_templates")],
) -> dict:
    """Récupère le contenu complet d'un modèle d'email : sujet et corps.

    Le sujet et le corps contiennent des variables {{nom_variable}} à remplacer par les
    vraies valeurs (nom du contact, entreprise...). La liste "variables" les énumère.
    Une fois l'email rédigé, appeler verifier_variables_email pour s'assurer qu'il
    ne reste aucune variable non remplacée.
    Renvoie une erreur listant les codes disponibles si le code n'existe pas.
    """
    t = template_store.get_template(template_store.get_store(), code)
    return {"code": t.code, "titre": t.titre, "sujet": t.sujet, "corps": t.corps,
            "variables": t.variables}


@command("verifier_variables_email", cost="Gratuit (local)")
def verifier_variables_email(
    texte: Annotated[str, Field(description="Sujet ou corps de l'email rédigé (ou les deux)")],
) -> dict:
    """Vérifie qu'un email rédigé à partir d'un modèle ne contient plus de variable {{...}}.

    À appeler avant de présenter ou d'envoyer un email issu de get_template.
    Renvoie "variables_restantes" (noms des {{variables}} encore présentes, sans doublon)
    et "complet" (true s'il n'en reste aucune). Si complet est false, remplacer ces
    variables, ou demander les informations manquantes à l'utilisateur.
    """
    restantes = list(dict.fromkeys(VARIABLE_RE.findall(texte or "")))
    return {"variables_restantes": restantes, "complet": not restantes}
