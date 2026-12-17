"""Module Brouillons : crée l'email final, signé, sur le poste. Logique dans core/brouillon.py."""

import base64
from typing import Annotated

from pydantic import Field

from core import brouillon
from core.errors import ToolError
from core.registry import command


@command("generer_brouillon", read_only=False, cost="Gratuit (local)")
def generer_brouillon(
    destinataire: Annotated[str, Field(description="Adresse email du destinataire")],
    sujet: Annotated[str, Field(description="Sujet de l'email, variables déjà remplacées")],
    corps_brut: Annotated[str, Field(
        description="Corps en texte simple, SANS formule de politesse, SANS signature et SANS HTML. "
                    "Ligne vide = nouveau paragraphe.")],
    signature_code: Annotated[str | None, Field(
        description="Laisser vide : la signature du poste est utilisée. À préciser seulement si "
                    "l'utilisateur demande une autre signature.")] = None,
    cci: Annotated[list[str] | None, Field(description="Adresses en copie cachée")] = None,
    deposer_gmail: Annotated[bool, Field(
        description="true si l'utilisateur veut le brouillon dans sa boîte Gmail : Bob l'y dépose "
                    "lui-même et contrôle le résultat.")] = False,
    pour_gmail: Annotated[bool, Field(
        description="Solution de secours, seulement si deposer_gmail échoue et que l'utilisateur est "
                    "d'accord : ajoute le champ gmail (volumineux) pour un connecteur Gmail.")] = False,
) -> dict:
    """Crée le brouillon d'email final, avec la signature officielle et le logo, sur le poste.

    À appeler en dernière étape pour tout email. N'envoie rien. Le fichier n'est créé que si tout
    est correct (signature, logo, variables, adresses) ; sinon une erreur dit quoi corriger.
    Renvoie fichier_eml (à ouvrir dans la messagerie), apercu_html (à montrer à l'utilisateur),
    sujet, signature (nom affiché) et signature_retiree (signature écrite dans le corps et
    remplacée, ou null). Avec deposer_gmail, renvoie aussi gmail_depot (compte et lien), ou
    gmail_erreur si le dépôt a échoué : le fichier_eml reste alors valable. Avec pour_gmail, gmail contient to, subject, bcc, htmlBody et attachments :
    les transmettre tels quels, sans rien réécrire, à l'outil de création de brouillon du connecteur.
    """
    signature = brouillon.choisir_signature(signature_code)
    logo = brouillon.lire_logo(signature)
    msg, sujet, html, retiree = brouillon.composer(
        destinataire, sujet, corps_brut, signature, logo, cci)
    eml, apercu = brouillon.enregistrer(msg, sujet, html, logo)
    resultat = {"fichier_eml": eml, "apercu_html": apercu, "sujet": sujet,
                "signature": signature.nom_complet, "signature_retiree": retiree or None}
    if deposer_gmail:
        try:
            resultat["gmail_depot"] = brouillon.deposer_gmail(msg, html, logo)
        except ToolError as e:
            resultat["gmail_erreur"] = str(e)
    if pour_gmail:
        resultat["gmail"] = {
            "to": [destinataire.strip()], "bcc": [a.strip() for a in cci or []],
            "subject": sujet, "htmlBody": html,
            "attachments": [{"filename": "logo.png", "mimeType": "image/png", "inline": True,
                             "content": base64.b64encode(logo).decode()}]}
    return resultat
