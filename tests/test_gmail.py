"""Tests du dépôt Gmail avec un faux Google : aucun appel réseau externe."""

import base64
import json
import re
import threading
import urllib.error
import urllib.request
from email import message_from_bytes, policy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from core import gmail
from core.http import APIError
from modules.brouillons import generer_brouillon
from tests.test_brouillons import CORPS, poste  # noqa: F401 (fixture)


class FauxGoogle:
    """Répond comme Google ; `alterer` modifie ce que Gmail aurait enregistré."""

    def __init__(self):
        self.brouillons, self.appels, self.alterer = {}, [], lambda b: b
        self.scope, self.jeton_valide = gmail.SCOPE, True

    def __call__(self, methode, url, timeout=None, headers=None, params=None, json=None, data=None):
        self.appels.append((methode, url))
        if url == gmail.TOKEN_URL:
            if not self.jeton_valide:
                return self.reponse(400, {"error": "invalid_grant"})
            self.jeton_recu = data
            return self.reponse(200, {"access_token": "acces", "refresh_token": "secret-durable",
                                      "scope": self.scope})
        if url == gmail.REVOKE_URL:
            return self.reponse(200, {})
        assert headers == {"Authorization": "Bearer acces"}
        if url.endswith("/profile"):
            return self.reponse(200, {"emailAddress": "moi@exemple.fr"})
        if methode == "POST":
            self.brouillons["b1"] = base64.urlsafe_b64decode(json["message"]["raw"])
            return self.reponse(200, {"id": "b1"})
        if methode == "DELETE":
            del self.brouillons["b1"]
            return self.reponse(204, None)
        raw = base64.urlsafe_b64encode(self.alterer(self.brouillons["b1"])).decode().rstrip("=")
        return self.reponse(200, {"message": {"raw": raw}})

    @staticmethod
    def reponse(code, corps):
        r = gmail.requests.Response()
        r.status_code, r._content = code, b"" if corps is None else json.dumps(corps).encode()
        return r


@pytest.fixture
def google(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    faux = FauxGoogle()
    monkeypatch.setattr(gmail.requests, "request", faux)
    gmail._dossier().mkdir(parents=True)
    gmail._fichier_client().write_text(
        json.dumps({"installed": {"client_id": "id", "client_secret": "s"}}), encoding="utf-8")
    return faux


def creer():
    return generer_brouillon("jean@exemple.fr", "Été & idées", CORPS, cci=["p@exemple.fr"],
                             deposer_gmail=True)


def test_depot_conforme(poste, google):  # noqa: F811
    gmail._ecrire_jeton("secret-durable")
    r = creer()
    assert r["gmail_depot"]["compte"] == "moi@exemple.fr" and "gmail_erreur" not in r
    assert google.brouillons["b1"] == Path(r["fichier_eml"]).read_bytes()
    assert not any("send" in url for _, url in google.appels)


@pytest.mark.parametrize("alterer", [
    lambda b: b.replace(b"att0", b"att9"),                    # logo détaché du texte
    lambda b: b.replace(b"To: jean@", b"To: paul@"),          # autre destinataire
    lambda b: re.sub(rb"Bcc: [^\r]+\r\n", b"", b),            # copie cachée perdue
    lambda b: b[:len(b) // 2],                                # message tronqué
])
def test_brouillon_altere_supprime(poste, google, alterer):  # noqa: F811
    gmail._ecrire_jeton("secret-durable")
    google.alterer = alterer
    r = creer()
    assert "supprimé" in r["gmail_erreur"] and "gmail_depot" not in r
    assert google.brouillons == {} and Path(r["fichier_eml"]).exists()


def test_non_connecte_ou_autorisation_retiree(poste, google):  # noqa: F811
    assert "n'est pas connecté" in creer()["gmail_erreur"]
    gmail._ecrire_jeton("secret-durable")
    google.jeton_valide = False
    r = creer()
    assert "python -m core.gmail" in r["gmail_erreur"] and "secret-durable" not in r["gmail_erreur"]


def test_jeton_chiffre_sur_le_disque(google):
    gmail._ecrire_jeton("secret-durable")
    assert gmail._lire_jeton() == "secret-durable"
    if gmail.sys.platform == "win32":
        assert b"secret-durable" not in gmail._fichier_jeton().read_bytes()
    gmail.deconnecter()
    assert not gmail._fichier_jeton().exists()
    assert ("POST", gmail.REVOKE_URL) in google.appels


def _navigateur(reponse):
    """Simule le navigateur : tente d'abord un faux retour, puis le vrai."""
    def ouvrir(url):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert q["scope"] == gmail.SCOPE and q["code_challenge_method"] == "S256"

        def visiter():
            for suite in ("code=vole&state=faux", f"{reponse}&state={q['state']}"):
                try:
                    urllib.request.urlopen(f"{q['redirect_uri']}/?{suite}", timeout=10).read()
                except urllib.error.HTTPError:
                    pass
        threading.Thread(target=visiter, daemon=True).start()
    return ouvrir


def test_connexion(google):
    assert gmail.connecter(_navigateur("code=bon")) == "moi@exemple.fr"
    assert google.jeton_recu["code"] == "bon"  # le faux retour a été ignoré
    assert gmail._lire_jeton() == "secret-durable"


def test_connexion_refusee_ou_droit_manquant(google):
    with pytest.raises(APIError, match="access_denied"):
        gmail.connecter(_navigateur("error=access_denied"))
    google.scope = "openid"
    with pytest.raises(APIError, match="pas été accordé"):
        gmail.connecter(_navigateur("code=bon"))
    assert not gmail._fichier_jeton().exists()


def test_fichier_client_absent_ou_incorrect(google):
    gmail._fichier_client().write_text('{"web": {}}', encoding="utf-8")
    with pytest.raises(APIError, match="Application de bureau"):
        gmail.connecter()
    gmail._fichier_client().unlink()
    with pytest.raises(APIError, match="absent"):
        gmail.connecter()


def test_relecture_accepte_les_entetes_ajoutes_par_gmail(poste, google):  # noqa: F811
    gmail._ecrire_jeton("secret-durable")
    google.alterer = lambda b: b"Message-ID: <x@mail.gmail.com>\r\nFrom: moi@exemple.fr\r\n" + b
    assert "gmail_depot" in creer()
    assert message_from_bytes(google.brouillons["b1"], policy=policy.default)["To"] == "jean@exemple.fr"
