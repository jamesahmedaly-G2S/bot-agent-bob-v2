"""
Module Signatures email : rendu d'une signature structurée (texte + HTML compatible
clients mail) et assemblage d'un email complet prêt à envoyer.

Le rendu est fait en Python, de façon déterministe : l'IA n'écrit jamais le HTML
de la signature elle-même. Logique dans core/signature.py.
"""

from typing import Annotated

from pydantic import Field

from core import signature as sig
from core.registry import command
from core.template_store import VARIABLE_RE

Overrides = Annotated[dict[str, str | int | None] | None, Field(
    description="Surcharges ponctuelles, ex. {\"telephone\": null} pour masquer le téléphone, "
                "{\"lien_agenda\": \"https://...\"} pour ajouter un lien de rendez-vous, "
                "{\"poste\": \"...\"} pour remplacer une valeur. Champs masquables (null) : "
                "organisation_url, telephone, lien_agenda.")]


def _render(code, overrides):
    signature = sig.get_signature(sig.get_store(), code).with_overrides(overrides)
    return sig.render(signature)


@command("rendre_signature_email", cost="Gratuit (local)")
def rendre_signature_email(
    code: Annotated[str, Field(description="Code de la signature (ex. signature_exemple)")],
    overrides: Overrides = None,
) -> dict:
    """Génère la signature email enregistrée sous ce code, en texte brut et en HTML.

    Le HTML est la zone signature verrouillée du gabarit : <table> à CSS inline, dans l'ordre
    formule de politesse, identité, téléphone, logo (img : largeur et hauteur fixes).
    Ne jamais réécrire ce HTML : l'utiliser tel quel.
    Renvoie texte_signature, html_signature et avertissements (ex. logo non HTTPS).
    Pour un email complet (corps + signature), utiliser plutôt assembler_email_complet.
    """
    return _render(code, overrides)


@command("assembler_email_complet", cost="Gratuit (local)")
def assembler_email_complet(
    sujet: Annotated[str, Field(description="Sujet de l'email, variables déjà remplacées")],
    corps_brut: Annotated[str, Field(
        description="Corps du message en texte simple, SANS formule de politesse, SANS signature "
                    "et SANS HTML : la mise en page et la signature sont imposées automatiquement. "
                    "Ligne vide = nouveau paragraphe.")],
    signature_code: Annotated[str, Field(description="Code de la signature à ajouter")],
    overrides: Overrides = None,
) -> dict:
    """Assemble l'email final au gabarit officiel : mise en page et signature identiques à chaque fois.

    À appeler en dernière étape. Fournir uniquement le sujet et le corps brut : ne jamais écrire
    soi-même la formule de politesse, la signature ni le HTML. Si le corps se termine par une
    signature (« Cordialement, Nom... »), elle est retirée et remplacée par la signature officielle.
    Renvoie : sujet, corps_texte (disposition texte fixe), corps_html (gabarit HTML figé, à utiliser
    tel quel), variables_restantes (les {{...}} encore présentes), pret_pour_envoi (true si aucune
    variable ne reste et que sujet et corps ne sont pas vides), signature_retiree (texte retiré du
    corps, ou null) et avertissements.
    Si pret_pour_envoi est false, compléter les variables restantes avant de proposer l'envoi.
    """
    signature = sig.get_signature(sig.get_store(), signature_code).with_overrides(overrides)
    sujet = " ".join((sujet or "").split())  # sujet sur une seule ligne, espaces normalisés
    corps, corps_texte, corps_html, retiree = sig.assemble(corps_brut, signature)

    avertissements = sig.check(signature)
    if retiree:
        avertissements.append("Une signature écrite dans le corps a été retirée et remplacée "
                              "par la signature officielle (voir signature_retiree).")
    restantes = list(dict.fromkeys(VARIABLE_RE.findall(f"{sujet}\n{corps_texte}")))
    return {
        "sujet": sujet,
        "corps_texte": corps_texte,
        "corps_html": corps_html,
        "variables_restantes": restantes,
        "pret_pour_envoi": not restantes and bool(sujet) and bool(corps),
        "signature_retiree": retiree or None,
        "avertissements": avertissements,
    }
