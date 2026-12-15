"""Tests des modèles d'emails : stockage, filtrage, récupération, variables.

    python -m pytest
"""

import json

import pytest

from core import template_store
from core.errors import ToolError
from core.template_store import (DEFAULT_JSON_PATH, JsonTemplateStore, SQLiteTemplateStore,
                                 Template)
from modules import email_templates as tools

SAMPLE = [
    {"code": "pro_fr", "titre": "Prospection FR", "categorie": "prospection", "langue": "fr",
     "sujet": "Bonjour {{prenom}}", "corps": "Chez {{entreprise}}...", "variables": ["prenom", "entreprise"]},
    {"code": "pro_fr_saas", "titre": "Prospection SaaS", "categorie": "prospection", "langue": "fr",
     "secteur": "saas", "ton": "direct", "sujet": "{{prenom}}", "corps": "...", "variables": ["prenom"]},
    {"code": "pro_en", "titre": "Outreach EN", "categorie": "prospection", "langue": "en",
     "sujet": "Hi {{prenom}}", "corps": "...", "variables": ["prenom"]},
    {"code": "relance_1_fr", "titre": "Relance", "categorie": "relance_1", "langue": "fr",
     "sujet": "Re : {{sujet_initial}}", "corps": "...", "variables": ["sujet_initial"]},
    {"code": "inactif_fr", "titre": "Désactivé", "categorie": "prospection", "langue": "fr",
     "sujet": "x", "corps": "y", "variables": [], "actif": False},
]


@pytest.fixture(params=["json", "sqlite"])
def store(request, tmp_path):
    """Le même jeu de données, servi par chacun des backends."""
    if request.param == "json":
        path = tmp_path / "templates.json"
        path.write_text(json.dumps(SAMPLE), encoding="utf-8")
        return JsonTemplateStore(path)
    s = SQLiteTemplateStore(tmp_path / "templates.sqlite")
    s.save([Template.from_dict(d) for d in SAMPLE])
    return s


@pytest.fixture
def use_store(store, monkeypatch):
    """Branche les outils MCP sur le store de test."""
    monkeypatch.setattr(template_store, "get_store", lambda: store)
    return store


def codes(items):
    return sorted(t["code"] if isinstance(t, dict) else t.code for t in items)


# --------------------------------------------------------------------------- #
# lister_templates
# --------------------------------------------------------------------------- #

def test_liste_sans_filtre_exclut_les_inactifs(use_store):
    assert codes(tools.lister_templates()) == ["pro_en", "pro_fr", "pro_fr_saas", "relance_1_fr"]


@pytest.mark.parametrize("filtres, attendu", [
    ({"categorie": "prospection"}, ["pro_en", "pro_fr", "pro_fr_saas"]),
    ({"langue": "en"}, ["pro_en"]),
    ({"secteur": "saas"}, ["pro_fr_saas"]),
    ({"categorie": "prospection", "langue": "fr"}, ["pro_fr", "pro_fr_saas"]),
    ({"categorie": " PROSPECTION ", "langue": "FR"}, ["pro_fr", "pro_fr_saas"]),  # casse / espaces
    ({"categorie": "", "langue": "  "}, ["pro_en", "pro_fr", "pro_fr_saas", "relance_1_fr"]),  # vides = pas de filtre
])
def test_filtres(use_store, filtres, attendu):
    assert codes(tools.lister_templates(**filtres)) == attendu


@pytest.mark.parametrize("filtres", [
    {"categorie": "inexistante"}, {"langue": "de"}, {"secteur": "immobilier"},
    {"categorie": "relance_1", "langue": "en"},
])
def test_filtre_sans_resultat_renvoie_liste_vide(use_store, filtres):
    assert tools.lister_templates(**filtres) == []


def test_liste_ne_renvoie_que_les_metadonnees(use_store):
    item = tools.lister_templates(langue="en")[0]
    assert set(item) == {"code", "titre", "categorie", "langue", "secteur", "ton", "variables"}
    assert item["ton"] == "pro" and item["secteur"] is None  # valeurs par défaut


def test_store_vide_renvoie_liste_vide(tmp_path, monkeypatch):
    monkeypatch.setattr(template_store, "get_store", lambda: JsonTemplateStore(tmp_path / "absent.json"))
    assert tools.lister_templates() == []


# --------------------------------------------------------------------------- #
# get_template
# --------------------------------------------------------------------------- #

def test_get_template_renvoie_le_detail(use_store):
    t = tools.get_template("pro_fr")
    assert t == {"code": "pro_fr", "titre": "Prospection FR", "sujet": "Bonjour {{prenom}}",
                 "corps": "Chez {{entreprise}}...", "variables": ["prenom", "entreprise"]}


def test_get_template_insensible_a_la_casse(use_store):
    assert tools.get_template("  PRO_FR ")["code"] == "pro_fr"


@pytest.mark.parametrize("code", ["inconnu", "inactif_fr", ""])
def test_get_template_erreur_claire(use_store, code):
    with pytest.raises(ToolError) as err:
        tools.get_template(code)
    message = str(err.value)
    assert "Aucun modèle actif" in message
    assert "pro_fr" in message and "inactif_fr" not in message.split("disponibles")[1]


# --------------------------------------------------------------------------- #
# verifier_variables_email
# --------------------------------------------------------------------------- #

def test_variables_restantes_sans_doublon():
    r = tools.verifier_variables_email("Bonjour {{prenom}}, {{ entreprise }} et {{prenom}}")
    assert r == {"variables_restantes": ["prenom", "entreprise"], "complet": False}


@pytest.mark.parametrize("texte", ["Bonjour Jean, merci.", "", "Accolades simples {prenom} ou {{ }}"])
def test_texte_complet(texte):
    assert tools.verifier_variables_email(texte) == {"variables_restantes": [], "complet": True}


def test_parcours_complet(use_store):
    """Récupérer un modèle, remplacer les variables, vérifier."""
    t = tools.get_template("pro_fr")
    brouillon = f"{t['sujet']}\n{t['corps']}"
    assert tools.verifier_variables_email(brouillon)["variables_restantes"] == t["variables"]
    final = brouillon.replace("{{prenom}}", "Jean").replace("{{entreprise}}", "Acme")
    assert tools.verifier_variables_email(final)["complet"] is True


# --------------------------------------------------------------------------- #
# Jeu de données livré (templates/email_templates.json)
# --------------------------------------------------------------------------- #

def test_jeu_de_donnees_coherent():
    templates = JsonTemplateStore(DEFAULT_JSON_PATH).all()
    assert len({t.code for t in templates}) == len(templates), "codes en double"
    assert {"fr", "en"} <= {t.langue for t in templates}
    assert {"prospection", "relance_1"} <= {t.categorie for t in templates}
    problemes = {t.code: t.problems() for t in templates if t.problems()}
    assert problemes == {}


def test_champ_inconnu_refuse():
    with pytest.raises(ValueError, match="champs inconnus"):
        Template.from_dict({**SAMPLE[0], "corp": "faute de frappe"})
