"""Tests des brouillons : signature et logo toujours présents, ou aucun fichier créé."""

import base64
import json
from dataclasses import replace
from email import message_from_bytes, policy
from pathlib import Path

import pytest

from core import brouillon
from core import signature as sig
from core.errors import ToolError
from modules.brouillons import generer_brouillon

LOGO = sig.DEFAULT_PATH.parent / "logos" / "groupe_social_societal.png"
SIGNATURE = {
    "code": "camille", "formule_politesse": "Bien cordialement", "nom_complet": "Camille Martin",
    "poste": "Chargée de développement chez", "organisation": "Exemple Conseil",
    "logo_url": "https://www.example.com/logo.png", "logo_fichier": "logo.png",
    "logo_alt": "Logo", "logo_height": 100,
}
CORPS = "Bonjour,\n\nL'été à Nîmes : « voilà » – 100 € & <b>plus</b>.\n\n" + "Phrase longue. " * 100


@pytest.fixture
def poste(tmp_path, monkeypatch):
    """Poste isolé : signatures, logo et dossier de brouillons temporaires."""
    class Poste:
        sortie = tmp_path / "Dossier avec é" / "Brouillons"

        def config(self, *signatures, **reglages):
            chemin = tmp_path / "signatures.json"
            chemin.write_text(json.dumps(signatures), encoding="utf-8")
            s = replace(brouillon.settings, **{"signatures_path": str(chemin), "signature_defaut": "",
                                               "brouillons_dir": str(self.sortie), **reglages})
            monkeypatch.setattr(brouillon, "settings", s)
            monkeypatch.setattr(sig, "settings", s)

        def fichiers(self):
            return list(self.sortie.glob("*")) if self.sortie.exists() else []

    (tmp_path / "logo.png").write_bytes(LOGO.read_bytes())
    p = Poste()
    p.config(SIGNATURE)
    return p


def creer(**kw):
    return generer_brouillon(**{"destinataire": "jean@exemple.fr", "sujet": "Été & idées",
                                "corps_brut": CORPS, **kw})


def test_fichier_complet(poste):
    r = creer(cci=["p@exemple.fr"])
    msg = message_from_bytes(Path(r["fichier_eml"]).read_bytes(), policy=policy.default)
    assert (msg["To"], msg["Bcc"], msg["Subject"]) == ("jean@exemple.fr", "p@exemple.fr", "Été & idées")
    html = msg.get_body(("html",)).get_content()
    assert "Camille Martin" in html and 'src="cid:att0"' in html and "https://www.example.com/logo" not in html
    assert "Camille Martin" in msg.get_body(("plain",)).get_content()
    (image,) = [p for p in msg.walk() if p.get_content_type() == "image/png"]
    assert image.get_content() == LOGO.read_bytes() and image["Content-ID"] == "<att0>"
    assert "data:image/png;base64," in Path(r["apercu_html"]).read_text(encoding="utf-8")
    assert Path(r["fichier_eml"]).parent == poste.sortie and len(poste.fichiers()) == 2
    assert "gmail" not in r


def test_deux_brouillons_dans_la_meme_seconde(poste):
    assert len({creer()["fichier_eml"] for _ in range(5)}) == 5


def test_champ_gmail(poste):
    g = creer(pour_gmail=True)["gmail"]
    assert g["htmlBody"].count("cid:att0") == 1 and g["attachments"][0]["inline"] is True
    assert base64.b64decode(g["attachments"][0]["content"]) == LOGO.read_bytes()


@pytest.mark.parametrize("kw, message", [
    ({"corps_brut": "Bonjour {{prenom}}"}, "prenom"),
    ({"sujet": "  "}, "obligatoires"),
    ({"corps_brut": "Cordialement,\nCamille"}, "obligatoires"),
    ({"destinataire": "jean"}, "destinataire"),
    ({"destinataire": "a@exemple.fr\nBcc: b@exemple.fr"}, "destinataire"),
    ({"cci": ["pauline"]}, "cci"),
    ({"signature_code": "absente"}, "Codes disponibles"),
])
def test_refus_sans_fichier(poste, kw, message):
    with pytest.raises(ToolError, match=message):
        creer(**kw)
    assert poste.fichiers() == []


@pytest.mark.parametrize("modif, message", [
    ({"logo_fichier": None}, "logo_fichier"),
    ({"logo_fichier": "absent.png"}, "introuvable"),
    ({"logo_fichier": "../logo.png"}, "rester dans le dossier"),
    ({"logo_fichier": "signatures.json"}, "PNG"),
    ({"accent_color": "orange"}, "accent_color"),
])
def test_signature_mal_configuree_refusee(poste, modif, message):
    poste.config({**SIGNATURE, **modif})
    with pytest.raises(ToolError, match=message):
        creer()
    assert poste.fichiers() == []


def test_choix_de_la_signature(poste):
    autre = {**SIGNATURE, "code": "jean", "nom_complet": "Jean Petit"}
    poste.config(SIGNATURE, autre)
    with pytest.raises(ToolError, match="SIGNATURE_DEFAUT"):  # jamais deviné
        creer()
    poste.config(SIGNATURE, autre, signature_defaut="jean")
    assert creer()["signature"] == "Jean Petit"
    assert creer(signature_code="camille")["signature"] == "Camille Martin"


def test_verifier_detecte_une_alteration(poste):
    s = brouillon.choisir_signature()
    logo = brouillon.lire_logo(s)
    msg, _, html, _ = brouillon.composer("a@exemple.fr", "Sujet", "Corps", s, logo)
    with pytest.raises(ToolError):
        brouillon.verifier(msg.as_bytes(), html, logo + b"x")
    with pytest.raises(ToolError):
        brouillon.verifier(msg.as_bytes(), html.replace("Camille", "Camile"), logo)


def test_signatures_livrees_ont_leur_logo():
    for s in sig.JsonSignatureStore(sig.DEFAULT_PATH).all():
        assert brouillon.lire_logo(s)
