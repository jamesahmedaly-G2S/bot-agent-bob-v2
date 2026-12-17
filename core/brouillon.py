"""
Brouillons d'emails : fichier .eml complet (texte + HTML + logo joint), créé sur le poste.

Tout ou rien : un brouillon incomplet ou mal signé n'est jamais écrit. Les contrôles portent
sur les données d'entrée, puis sur le fichier lui-même, relu avant d'être mis en place.
Le logo est joint au message (cid:) et non hébergé : il s'affiche sans téléchargement.
"""

import base64
import ctypes
import os
import re
import sys
import unicodedata
import uuid
from dataclasses import replace
from datetime import datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

from core import gmail
from core import signature as sig
from core.config import settings
from core.errors import ToolError
from core.template_store import VARIABLE_RE

LOGO_CID = "att0"  # nom imposé par le connecteur Gmail pour la première pièce jointe
_PNG = b"\x89PNG\r\n\x1a\n"
_EMAIL_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def _documents():
    """Dossier Documents réel de l'utilisateur (Windows peut l'avoir redirigé vers OneDrive)."""
    if sys.platform == "win32":
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Documents"


def dossier_brouillons():
    if settings.brouillons_dir:
        return Path(os.path.expandvars(settings.brouillons_dir)).expanduser()
    return _documents() / "Agent Bob" / "Brouillons"


def choisir_signature(code=None):
    """Signature demandée, sinon celle du poste (SIGNATURE_DEFAUT), sinon l'unique signature.

    S'il y a un doute, erreur : on ne devine jamais qui signe.
    """
    store = sig.get_store()
    if code := (code or settings.signature_defaut).strip():
        return sig.get_signature(store, code)
    signatures = store.all()
    if len(signatures) == 1:
        return signatures[0]
    codes = ", ".join(s.code for s in signatures) or "aucune"
    raise ToolError(f"Signature à préciser (disponibles : {codes}). Indiquer signature_code, "
                    "ou définir SIGNATURE_DEFAUT dans le fichier .env de ce poste.")


def lire_logo(signature):
    if not signature.logo_fichier:
        raise ToolError(f"La signature {signature.code!r} n'a pas de logo_fichier dans signatures.json.")
    base = Path(settings.signatures_path or sig.DEFAULT_PATH).resolve().parent
    path = (base / signature.logo_fichier).resolve()
    if not path.is_relative_to(base):
        raise ToolError("logo_fichier doit rester dans le dossier de signatures.json.")
    try:
        data = path.read_bytes()
    except OSError:
        raise ToolError(f"Logo introuvable : {path}")
    if not data.startswith(_PNG):
        raise ToolError(f"Le logo n'est pas un fichier PNG : {path}")
    return data


def _adresses(valeurs, champ):
    propres = [v.strip() for v in valeurs or []]
    for v in propres:
        if not _EMAIL_RE.fullmatch(v):
            raise ToolError(f"Adresse invalide dans {champ} : {v!r}")
    return propres


def composer(destinataire, sujet, corps_brut, signature, logo, cci=None):
    """Compose et contrôle l'email. Renvoie (message, sujet, corps_html, signature_retiree)."""
    (to,), bcc = _adresses([destinataire], "destinataire"), _adresses(cci, "cci")
    if problemes := sig.check(signature):
        raise ToolError("Signature à corriger dans signatures.json : " + " ".join(problemes))
    sujet = " ".join((sujet or "").split())
    corps, texte, html, retiree = sig.assemble(
        corps_brut or "", replace(signature, logo_url=f"cid:{LOGO_CID}"))
    if not sujet or not corps:
        raise ToolError("Le sujet et le corps de l'email sont obligatoires.")
    if restantes := list(dict.fromkeys(VARIABLE_RE.findall(f"{sujet}\n{texte}"))):
        raise ToolError(f"Variables à remplacer avant de créer le brouillon : {', '.join(restantes)}")

    msg = EmailMessage(policy=policy.SMTP)
    msg["To"] = to
    if bcc:
        msg["Bcc"] = ", ".join(bcc)
    msg["Subject"] = sujet
    msg["X-Unsent"] = "1"  # Outlook : ouvrir en mode rédaction
    msg.set_content(texte)
    msg.add_alternative(html, subtype="html")
    msg.get_payload()[1].add_related(logo, "image", "png", cid=f"<{LOGO_CID}>",
                                     filename="logo.png", disposition="inline")
    return msg, sujet, html, retiree


def verifier(octets, html, logo):
    """Relit le fichier produit : HTML et logo doivent être ceux attendus, à l'octet près."""
    msg = message_from_bytes(octets, policy=policy.default)
    partie = msg.get_body(("html",))
    images = [p for p in msg.walk() if p.get_content_type() == "image/png"]
    if (partie is None or partie.get_content().replace("\r\n", "\n").rstrip("\n") != html
            or len(images) != 1 or images[0]["Content-ID"] != f"<{LOGO_CID}>"
            or images[0].get_content() != logo or html.count(f'src="cid:{LOGO_CID}"') != 1):
        raise ToolError("Contrôle du brouillon échoué : signature, logo ou texte différent de l'attendu.")


def deposer_gmail(msg, html, logo):
    """Dépose l'email dans les brouillons Gmail, puis contrôle la version enregistrée par Gmail."""
    def controle(octets):
        verifier(octets, html, logo)
        relu = message_from_bytes(octets, policy=policy.default)
        for champ in ("To", "Bcc", "Subject"):
            if str(relu[champ] or "") != str(msg[champ] or ""):
                raise ToolError(f"champ {champ} différent")
    return gmail.deposer(msg.as_bytes(), controle)


def _nom(destinataire, sujet):
    """« 2026-12-15_143005_exemple-fr_sujet-de-l-email »"""
    def slug(texte, n):
        ascii_ = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "-", ascii_.lower())[:n].strip("-")
    return "_".join(filter(None, (f"{datetime.now():%Y-%m-%d_%H%M%S}",
                                  slug(destinataire.rsplit("@", 1)[1], 30), slug(sujet, 40))))


def enregistrer(msg, sujet, html, logo):
    """Écrit le .eml et son aperçu .html. Renvoie leurs chemins."""
    octets = msg.as_bytes()
    verifier(octets, html, logo)
    data_uri = "data:image/png;base64," + base64.b64encode(logo).decode()
    apercu = ('<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Aperçu</title><body>'
              + html.replace(f"cid:{LOGO_CID}", data_uri) + "</body></html>")
    dossier = dossier_brouillons()
    nom = _nom(str(msg["To"]), sujet)
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        if (dossier / f"{nom}.eml").exists():  # deux brouillons dans la même seconde
            nom += f"_{uuid.uuid4().hex[:6]}"
        chemins = []
        for ext, contenu in ((".html", apercu.encode("utf-8")), (".eml", octets)):
            final, temp = dossier / f"{nom}{ext}", dossier / f"{nom}{ext}.tmp"
            temp.write_bytes(contenu)
            os.replace(temp, final)  # jamais de fichier à moitié écrit
            chemins.append(str(final))
    except OSError as e:
        raise ToolError(f"Impossible d'écrire dans {dossier} : {e}")
    return chemins[1], chemins[0]
