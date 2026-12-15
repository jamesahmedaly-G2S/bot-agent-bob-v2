"""Tests des signatures et du gabarit d'email : rendu texte et HTML, téléphone absent/masqué,
anti-doublon, et stabilité absolue de la disposition.

    python -m pytest tests/test_signatures.py
"""

import json
import re
from html.parser import HTMLParser

import pytest

from core import signature as sig
from core.errors import ToolError
from modules import signatures as tools

EXEMPLE = {
    "code": "camille",
    "formule_politesse": "Bien cordialement",
    "nom_complet": "Camille Martin",
    "poste": "Chargée de développement",
    "organisation": "Exemple Conseil",
    "organisation_url": "https://www.example.com",
    "telephone": "+33 6 12 34 56 78",
    "logo_url": "https://www.example.com/logo.png",
    "logo_alt": "Logo Exemple Conseil",
    "logo_height": 100,
    "accent_color": "#E67E22",
}
SANS_TEL = {**EXEMPLE, "code": "sans_tel", "telephone": None}
SIGNATURE_TEXTE = ("Bien cordialement\n"
                   "______________________________\n"
                   "\n"
                   "Camille Martin\n"
                   "Chargée de développement Exemple Conseil (https://www.example.com)\n"
                   "+33 6 12 34 56 78")
SEGMENTS = [{"texte": "Exemple "}, {"texte": "Conseil", "gras": True, "couleur": "accent"}]


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    path = tmp_path / "signatures.json"
    path.write_text(json.dumps([EXEMPLE, SANS_TEL]), encoding="utf-8")
    monkeypatch.setattr(sig, "get_store", lambda: sig.JsonSignatureStore(path))


class _Collect(HTMLParser):
    """Balises, attributs et textes du HTML produit, dans l'ordre."""

    def __init__(self, html):
        super().__init__()
        self.tags, self.texts = [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    handle_startendtag = handle_starttag

    def handle_data(self, data):
        if data.strip():
            self.texts.append(data.strip())

    def find(self, tag):
        return [attrs for t, attrs in self.tags if t == tag]


def assembler(corps_brut, **kw):
    return tools.assembler_email_complet("Sujet", corps_brut, "camille", **kw)


def zone_signature(html):
    return html.split("<!-- zone:signature -->", 1)[1]


def squelette(html):
    """Structure HTML sans le texte : balises et attributs seulement."""
    return re.sub(r">[^<]*<", "><", html)


# --------------------------------------------------------------------------- #
# Rendu de la signature seule
# --------------------------------------------------------------------------- #

def test_rendu_texte():
    assert tools.rendre_signature_email("camille")["texte_signature"] == SIGNATURE_TEXTE


@pytest.mark.parametrize("formule", ["Bien cordialement", "Merci !", "Cordialement,"])
def test_formule_rendue_telle_quelle(formule):
    r = tools.rendre_signature_email("camille", {"formule_politesse": formule})
    assert r["texte_signature"].startswith(f"{formule}\n")
    assert f">{formule}</td>" in r["html_signature"]


def test_separateur_sous_la_formule():
    html = tools.rendre_signature_email("camille")["html_signature"]
    assert html.index("Bien cordialement") < html.index("border-top:1px solid") < html.index("Camille Martin")
    sep_table = [t for t in _Collect(html).find("table") if t.get("width") == "240"]
    assert len(sep_table) == 1


def test_poste_et_organisation_sur_une_ligne():
    html = tools.rendre_signature_email("camille")["html_signature"]
    assert re.search(r"Chargée de développement <a href=\"https://www.example.com\"[^>]*>"
                     r"<span[^>]*>Exemple Conseil</span></a></td>", html)


def test_organisation_mise_en_forme_par_segments():
    s = sig.Signature.from_dict({**EXEMPLE, "organisation_segments": SEGMENTS})
    html = sig.render_html(s)
    assert '<span style="color:#1155CC;font-weight:normal;">Exemple </span>' in html
    assert '<span style="color:#E67E22;font-weight:bold;">Conseil</span>' in html
    assert sig.check(s) == []
    assert "Exemple Conseil (https://www.example.com)" in sig.render_text(s)  # texte brut inchangé


def test_segments_incoherents_ignores_avec_avertissement():
    s = sig.Signature.from_dict({**EXEMPLE, "organisation_segments": [{"texte": "Autre nom"}]})
    assert ">Exemple Conseil</span>" in sig.render_html(s)
    assert any("organisation_segments ignorés" in a for a in sig.check(s))
    # Une surcharge de l'organisation désactive proprement les segments.
    s2 = sig.Signature.from_dict({**EXEMPLE, "organisation_segments": SEGMENTS}).with_overrides(
        {"organisation": "Nouvelle Org"})
    assert ">Nouvelle Org</span>" in sig.render_html(s2)


def test_rendu_html_logo_dimensions_fixes():
    html = tools.rendre_signature_email("camille")["html_signature"]
    (img,) = _Collect(html).find("img")
    assert img["src"] == "https://www.example.com/logo.png"
    assert img["alt"] == "Logo Exemple Conseil"
    assert (img["width"], img["height"]) == ("110", "100")
    assert img["style"].startswith("display:block;")
    for prop in ("width:110px", "height:100px", "font-family:", "font-size:", "line-height:",
                 "margin:", "padding:", "color:"):
        assert prop in img["style"]


def test_rendu_html_styles_inline_sur_chaque_td():
    html = assembler("Bonjour,\n\nMerci.")["corps_html"]
    assert "<style" not in html and "class=" not in html
    tds = _Collect(html).find("td")
    assert tds
    for td in tds:
        for prop in ("font-family:", "font-size:", "line-height:", "margin:", "padding:", "color:"):
            assert prop in td["style"], (prop, td)


def test_rendu_html_echappe_les_valeurs():
    html = tools.rendre_signature_email("camille", {"poste": "<script>alert(1)</script> & co"})["html_signature"]
    assert "<script>" not in html and "&lt;script&gt;" in html and "&amp; co" in html


def test_lien_non_http_ignore_avec_avertissement():
    r = tools.rendre_signature_email("camille", {"organisation_url": "javascript:alert(1)"})
    assert "javascript:" not in r["html_signature"]
    assert any("organisation_url ignoré" in a for a in r["avertissements"])


def test_logo_non_https_ou_sans_hauteur_signale():
    assert tools.rendre_signature_email("camille")["avertissements"] == []
    r = tools.rendre_signature_email("camille", {"logo_url": "http://www.example.com/logo.png"})
    assert any("https://" in a for a in r["avertissements"])
    sans_hauteur = sig.Signature.from_dict({k: v for k, v in EXEMPLE.items() if k != "logo_height"})
    assert any("logo_height" in a for a in sig.check(sans_hauteur))


# --------------------------------------------------------------------------- #
# Téléphone absent / masqué, surcharges
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("code, overrides", [
    ("sans_tel", None),                      # absent de la signature
    ("camille", {"telephone": None}),        # masqué par surcharge
    ("camille", {"telephone": "  "}),        # chaîne vide = masqué
])
def test_telephone_absent_ou_masque(code, overrides):
    r = tools.rendre_signature_email(code, overrides)
    assert "+33" not in r["texte_signature"] and "+33" not in r["html_signature"]
    # Pas de ligne vide à la place du téléphone : la ligne poste/organisation termine le texte.
    assert r["texte_signature"].endswith("(https://www.example.com)")


def test_surcharges_remplacement_et_lien_agenda():
    r = tools.rendre_signature_email("camille", {"telephone": "01 23 45 67 89",
                                                 "lien_agenda": "https://cal.example.com/camille"})
    assert "\n01 23 45 67 89\n" in r["texte_signature"]
    assert "Prendre rendez-vous : https://cal.example.com/camille" in r["texte_signature"]
    assert 'href="https://cal.example.com/camille"' in r["html_signature"]


@pytest.mark.parametrize("overrides, message", [
    ({"telefone": "x"}, r"Surcharge\(s\) inconnue\(s\)"),
    ({"nom_complet": None}, "obligatoire"),
    ({"logo_width": "large"}, "logo_width"),
])
def test_surcharges_invalides(overrides, message):
    with pytest.raises(ToolError, match=message):
        tools.rendre_signature_email("camille", overrides)


def test_code_inconnu():
    with pytest.raises(ToolError, match="Codes disponibles : camille, sans_tel"):
        tools.rendre_signature_email("absent")


# --------------------------------------------------------------------------- #
# Gabarit : disposition identique à chaque exécution
# --------------------------------------------------------------------------- #

def test_signature_et_ordre_des_blocs_identiques_quel_que_soit_le_corps():
    """Deux corps différents -> exactement la même zone signature et le même ordre de blocs."""
    a = assembler("Bonjour Jean,\n\nMerci pour votre temps.")["corps_html"]
    b = assembler("Hello,\n\nPremier paragraphe.\nAvec retour à la ligne.\n\nTroisième <b>paragraphe</b>.\n\n\n")["corps_html"]

    assert zone_signature(a) == zone_signature(b)  # signature identique au caractère près
    for html in (a, b):
        assert html.index("<!-- zone:corps -->") < html.index("<!-- zone:signature -->")
        texts = _Collect(zone_signature(html)).texts
        assert texts == ["Bien cordialement", "Camille Martin", "Chargée de développement",
                         "Exemple Conseil", "+33 6 12 34 56 78"]
        sig_zone = zone_signature(html)
        assert sig_zone.index("+33 6 12 34 56 78") < sig_zone.index("<img")  # logo en dernier

    # Même gabarit (balises + attributs) hors contenu du corps : seuls les <p> diffèrent en nombre.
    corps_a = _Collect(a.split("<!-- zone:signature -->")[0]).find("p")
    corps_b = _Collect(b.split("<!-- zone:signature -->")[0]).find("p")
    assert {p["style"] for p in corps_a + corps_b} == {sig.STYLE_P}  # tous les <p> identiques
    assert squelette(a.split("<!-- zone:corps -->")[0]) == squelette(b.split("<!-- zone:corps -->")[0])


def test_gabarit_conteneur_largeur_fixe():
    html = assembler("Bonjour.")["corps_html"]
    table = _Collect(html).find("table")[0]
    assert table["width"] == "600" and "max-width:600px" in table["style"]


def test_appels_identiques_resultats_identiques():
    assert assembler("Bonjour,\n\nMerci.") == assembler("Bonjour,\n\nMerci.")


def test_corps_texte_disposition_fixe():
    r = assembler("Bonjour Jean,   \r\n\r\n\r\n\r\nMerci pour\nvotre temps.  \n\n")
    assert r["corps_texte"] == "Bonjour Jean,\n\nMerci pour\nvotre temps.\n\n" + SIGNATURE_TEXTE


# --------------------------------------------------------------------------- #
# Anti-doublon : signature déjà écrite par l'IA
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("fin", [
    "Cordialement,\nCamille Martin\nExemple Conseil",
    "Bien cordialement,\n\nCamille",
    "Best regards,\n[Votre nom]",
    "-- \nCamille Martin\n+33 6 12 34 56 78",
    "Bien à vous.",
    "Camille Martin\nChargée de développement",  # identité seule, sans formule
    "Camille Martin\nChargée de développement Exemple Conseil",  # ligne poste + organisation
    "Bien cordialement\n______________________________\n\nCamille Martin",  # copie du format officiel
])
def test_signature_ecrite_par_l_ia_retiree(fin):
    r = assembler(f"Bonjour Jean,\n\nMerci pour votre temps.\n\n{fin}")
    attendu = assembler("Bonjour Jean,\n\nMerci pour votre temps.")
    assert r["corps_texte"] == attendu["corps_texte"]
    assert r["corps_html"] == attendu["corps_html"]
    assert r["corps_texte"].count("Camille Martin") == 1
    assert r["signature_retiree"] and any("retirée" in a for a in r["avertissements"])


@pytest.mark.parametrize("corps", [
    "Bonjour,\n\nJe vous écris cordialement pour un premier contact.",  # mot au milieu d'une phrase
    "Cordialement,\n" + "\n".join(f"Ligne de contenu {i}" for i in range(12)),  # trop long : du contenu
])
def test_pas_de_faux_positif(corps):
    r = assembler(corps)
    assert r["signature_retiree"] is None
    assert r["corps_texte"].startswith(sig._normalize_body(corps))


# --------------------------------------------------------------------------- #
# Variables et état « prêt pour envoi »
# --------------------------------------------------------------------------- #

def test_variables_restantes():
    r = tools.assembler_email_complet("Idée pour {{entreprise}}", "Bonjour {{prenom}},\n\n{{ accroche }}",
                                      "camille")
    assert r["variables_restantes"] == ["entreprise", "prenom", "accroche"]
    assert r["pret_pour_envoi"] is False


def test_pret_pour_envoi():
    r = assembler("Bonjour,\n\nMerci.", overrides={"telephone": None})
    assert r["pret_pour_envoi"] is True and r["variables_restantes"] == []
    assert "Tél." not in r["corps_texte"] and "tel:" not in r["corps_html"]


@pytest.mark.parametrize("sujet, corps", [("", "Corps"), ("Sujet", "   "), ("Sujet", "Cordialement,\nCamille")])
def test_sujet_ou_corps_vide_non_pret(sujet, corps):
    assert tools.assembler_email_complet(sujet, corps, "camille")["pret_pour_envoi"] is False


def test_sujet_sur_une_ligne():
    r = tools.assembler_email_complet("  Suite à\n notre   échange ", "Corps", "camille")
    assert r["sujet"] == "Suite à notre échange"


def test_signature_livree_valide():
    """Le fichier templates/signatures.json livré est valide et sans avertissement."""
    signatures = sig.JsonSignatureStore(sig.DEFAULT_PATH).all()
    assert signatures
    assert {s.code: sig.check(s) for s in signatures} == {s.code: [] for s in signatures}
