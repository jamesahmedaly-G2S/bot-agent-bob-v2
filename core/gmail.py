"""
Dépôt d'un brouillon dans Gmail (API officielle), sans passer par l'IA.

Connexion, une fois par poste :   python -m core.gmail
Retirer la connexion :            python -m core.gmail --deconnecter

Le fichier .eml est transmis tel quel, puis relu dans Gmail et comparé : s'il diffère, le
brouillon est supprimé. Ce module ne contient volontairement aucune fonction d'envoi, bien que
le droit Google utilisé (gmail.compose, le plus réduit qui permette les brouillons) l'autorise.

Les fichiers sont dans %LOCALAPPDATA%\\agent-bob, hors du projet et de OneDrive :
  gmail_client.json   identifiant de l'application, téléchargé depuis Google Cloud
  gmail_jeton.bin     autorisation de l'utilisateur, chiffrée par Windows (DPAPI)
"""

import base64
import ctypes
import hashlib
import json
import os
import secrets
import sys
import time
import webbrowser
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from core.config import settings
from core.http import APIError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE = "https://www.googleapis.com/auth/gmail.compose"
RECONNECTER = "Lancer « python -m core.gmail » dans le dossier de Bob pour connecter Gmail."


def _dossier():
    return Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "agent-bob"


def _fichier_client():
    return _dossier() / "gmail_client.json"


def _fichier_jeton():
    return _dossier() / "gmail_jeton.bin"


# --- Stockage chiffré du jeton ------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("taille", wintypes.DWORD), ("donnees", ctypes.POINTER(ctypes.c_char))]


def _dpapi(fonction, data):
    """Chiffre / déchiffre pour l'utilisateur Windows courant uniquement."""
    tampon = ctypes.create_string_buffer(data, len(data))
    entree, sortie = _Blob(len(data), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not getattr(ctypes.windll.crypt32, fonction)(
            ctypes.byref(entree), None, None, None, None, 1, ctypes.byref(sortie)):
        raise APIError(f"Autorisation Gmail illisible sur ce poste. {RECONNECTER}")
    try:
        return ctypes.string_at(sortie.donnees, sortie.taille)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(sortie.donnees, ctypes.c_void_p))


def _ecrire_jeton(refresh_token):
    data = refresh_token.encode()
    if sys.platform == "win32":
        data = _dpapi("CryptProtectData", data)
    path = _fichier_jeton()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as f:
        f.write(data)


def _lire_jeton():
    try:
        data = _fichier_jeton().read_bytes()
    except FileNotFoundError:
        raise APIError(f"Gmail n'est pas connecté sur ce poste. {RECONNECTER}")
    return (_dpapi("CryptUnprotectData", data) if sys.platform == "win32" else data).decode()


def _client():
    path = _fichier_client()
    try:
        c = json.loads(path.read_text(encoding="utf-8"))["installed"]
        return {"client_id": c["client_id"], "client_secret": c["client_secret"]}
    except FileNotFoundError:
        raise APIError(f"Fichier d'application Google absent : {path} (voir README, « Connexion à Gmail »).")
    except (ValueError, KeyError, TypeError):
        raise APIError(f"{path} n'est pas un identifiant OAuth de type « Application de bureau ».")


# --- Appels HTTP ----------------------------------------------------------------

def _appel(methode, url, **kw):
    """Un seul essai : répéter une création pourrait produire un brouillon en double."""
    try:
        resp = requests.request(methode, url, timeout=settings.http_timeout, **kw)
    except requests.RequestException as e:
        raise APIError(f"Google injoignable ({type(e).__name__}).") from None
    try:
        corps = resp.json() if resp.content else {}
    except ValueError:
        corps = {}
    if resp.ok:
        return corps
    erreur = corps.get("error")
    if erreur == "invalid_grant":
        raise APIError(f"L'autorisation Gmail a expiré ou a été retirée. {RECONNECTER}")
    detail = erreur.get("message") if isinstance(erreur, dict) else corps.get("error_description") or erreur
    raise APIError(f"Google a refusé la demande (HTTP {resp.status_code}) : {detail or 'sans détail'}")


def _entetes():
    jeton = _appel("POST", TOKEN_URL, data={**_client(), "grant_type": "refresh_token",
                                            "refresh_token": _lire_jeton()})["access_token"]
    return {"Authorization": f"Bearer {jeton}"}


def deposer(octets, controle):
    """Crée le brouillon, le relit et le contrôle. Renvoie {"brouillon_id", "compte", "lien"}.

    controle(octets_relus) doit lever une exception si le contenu n'est pas celui attendu.
    """
    entetes = _entetes()
    compte = _appel("GET", f"{API}/profile", headers=entetes)["emailAddress"]
    brouillon = _appel("POST", f"{API}/drafts", headers=entetes,
                       json={"message": {"raw": base64.urlsafe_b64encode(octets).decode()}})
    url = f"{API}/drafts/{brouillon['id']}"
    try:
        raw = _appel("GET", url, headers=entetes, params={"format": "raw"})["message"]["raw"]
        controle(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    except Exception as e:
        try:
            _appel("DELETE", url, headers=entetes)
            suite = "il a été supprimé."
        except APIError:
            suite = "il n'a pas pu être supprimé : à retirer des Brouillons Gmail."
        raise APIError(f"Brouillon Gmail non conforme ou non vérifiable ({e}) ; {suite}") from e
    return {"brouillon_id": brouillon["id"], "compte": compte,
            "lien": f"https://mail.google.com/mail/?authuser={compte}#drafts"}


# --- Connexion (lancée par l'utilisateur, jamais par l'IA) -------------------------

def _attendre_code(serveur, etat, delai=300):
    """Attend le retour du navigateur sur 127.0.0.1 et renvoie le code d'autorisation."""
    recu = {}

    class Retour(BaseHTTPRequestHandler):
        def do_GET(self):
            q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            valide = secrets.compare_digest(q.get("state", "").encode(), etat.encode())
            if valide:
                recu.update(q)
            ok = valide and "code" in q
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(("Gmail est connecté à Bob. Vous pouvez fermer cet onglet." if ok else
                              "Connexion non aboutie. Revenez au terminal.").encode("utf-8"))

        def log_message(self, *args):  # le code d'autorisation ne doit pas être journalisé
            pass

    serveur.RequestHandlerClass = Retour
    fin = time.monotonic() + delai
    while not recu and (reste := fin - time.monotonic()) > 0:
        serveur.timeout = reste
        serveur.handle_request()
    if "code" not in recu:
        raise APIError(f"Connexion Gmail non aboutie ({recu.get('error', 'délai dépassé')}).")
    return recu["code"]


def connecter(ouvrir=webbrowser.open):
    """Demande l'autorisation dans le navigateur (OAuth + PKCE). Renvoie l'adresse du compte."""
    client = _client()
    verifieur, etat = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
    defi = base64.urlsafe_b64encode(hashlib.sha256(verifieur.encode()).digest()).rstrip(b"=").decode()
    with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as serveur:
        retour = f"http://127.0.0.1:{serveur.server_port}"
        ouvrir(f"{AUTH_URL}?" + urlencode({
            "client_id": client["client_id"], "redirect_uri": retour, "response_type": "code",
            "scope": SCOPE, "state": etat, "code_challenge": defi, "code_challenge_method": "S256",
            "access_type": "offline", "prompt": "consent"}))
        code = _attendre_code(serveur, etat)
    jetons = _appel("POST", TOKEN_URL, data={**client, "code": code, "code_verifier": verifieur,
                                             "redirect_uri": retour, "grant_type": "authorization_code"})
    if SCOPE not in jetons.get("scope", "").split() or "refresh_token" not in jetons:
        raise APIError("Le droit de gérer les brouillons n'a pas été accordé : recommencer la connexion.")
    compte = _appel("GET", f"{API}/profile",
                    headers={"Authorization": f"Bearer {jetons['access_token']}"})["emailAddress"]
    _ecrire_jeton(jetons["refresh_token"])
    return compte


def deconnecter():
    """Retire l'autorisation chez Google, puis du poste."""
    jeton = _lire_jeton()
    try:
        _appel("POST", REVOKE_URL, data={"token": jeton})
    finally:
        _fichier_jeton().unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        if "--deconnecter" in sys.argv[1:]:
            deconnecter()
            print("Gmail est déconnecté de Bob.")
        else:
            print("Votre navigateur va s'ouvrir : choisissez votre compte professionnel.")
            print(f"Gmail est connecté : {connecter()}")
    except APIError as e:
        sys.exit(f"Erreur : {e}")
