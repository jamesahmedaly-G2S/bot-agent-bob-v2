"""Tests des modules de prospection : prospect_existe, web, entreprises, hunter_discover."""

import openpyxl
import pytest

from core.errors import ToolError
from modules import entreprises, hunter, prospects, web


@pytest.fixture
def fichier(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Prospects"
    ws.append(["Score", "Entreprise", "Effectif"])
    ws.append([12, "Groupe Fauché (Montauban, 82)", "3 635"])
    ws.append([14, "Prismeo, ex-Ghestem Cargo (Houplines, 59)", "850"])
    ws.append([13, "Wonderbox – Multipass (Paris, 75)", "446"])
    sr = wb.create_sheet("Second rang")
    sr.append(["Entreprise", "Secteur"])
    sr.append(["ED Trans (Le Mans, 72)", "Transport"])
    cc = wb.create_sheet("Comptes concurrence")
    cc.append(["Organisation", "Concurrent"])
    cc.append(["Bureau Veritas", "GAC Group"])
    path = tmp_path / "prospects.xlsx"
    wb.save(path)
    return str(path)


@pytest.mark.parametrize("nom", [
    "groupe fauche", "FAUCHÉ SAS", "Fauché (Tarn-et-Garonne)",      # casse, accents, forme, parenthèses
    "Ghestem Cargo", "Prismeo", "Multipass", "WONDERBOX",            # alias
    "ED Trans SARL",                                                 # onglet Second rang
    "Bureau Veritas SA",                                             # Comptes concurrence : jamais ajoutée
])
def test_prospect_existe_vrai(fichier, nom):
    assert prospects.prospect_existe(nom, fichier) is True


@pytest.mark.parametrize("nom", ["Transports Dupont", "Fauché Immobilier", "Veritas", "Trans"])
def test_prospect_existe_faux(fichier, nom):
    assert prospects.prospect_existe(nom, fichier) is False


def test_prospect_existe_fichier_absent(tmp_path):
    with pytest.raises(ToolError):
        prospects.prospect_existe("X", str(tmp_path / "absent.xlsx"))


def test_normalize():
    assert prospects.normalize("Groupe Jung Logistique SAS (Sélestat, 67)") == "jung logistique"
    assert prospects.normalize("L'Oréal & Cie") == "l oreal et cie"


def test_web_search_sans_cle(monkeypatch):
    monkeypatch.setattr(web, "settings", type("S", (), {"web_search_provider": "brave", "web_search_api_key": ""})())
    with pytest.raises(ToolError, match="WEB_SEARCH_API_KEY"):
        web.web_search("test")


def test_web_search_brave(monkeypatch):
    monkeypatch.setattr(web, "settings", type("S", (), {"web_search_provider": "brave", "web_search_api_key": "k"})())
    payload = {"web": {"results": [{"title": "<b>Gondrand</b>", "url": "https://gondrand.fr", "description": "Transport &amp; logistique"}]}}
    monkeypatch.setattr(web, "get_json", lambda *a, **k: payload)
    assert web.web_search("gondrand") == [{"titre": "Gondrand", "url": "https://gondrand.fr", "extrait": "Transport & logistique"}]


def test_web_search_cle_refusee(monkeypatch):
    monkeypatch.setattr(web, "settings", type("S", (), {"web_search_provider": "brave", "web_search_api_key": "k"})())

    def refuse(*a, **k):
        raise web.APIError("HTTP 422 : SUBSCRIPTION_TOKEN_INVALID")

    monkeypatch.setattr(web, "get_json", refuse)
    with pytest.raises(ToolError, match="Clé refusée par « brave »"):
        web.web_search("test")


def test_company_mapping():
    r = {"nom_complet": "ACME", "siren": "123456789", "etat_administratif": "A", "tranche_effectif_salarie": "32",
         "annee_tranche_effectif_salarie": "2024", "siege": {"adresse": "1 RUE X 75001 PARIS", "departement": "75"},
         "finances": {"2023": {"ca": 1, "resultat_net": 0}, "2024": {"ca": 2, "resultat_net": 1}},
         "dirigeants": [{"prenoms": "JEAN MARIE", "nom": "DUPONT", "qualite": "Président", "type_dirigeant": "personne physique"},
                        {"denomination": "HOLDING X", "qualite": "Directeur Général", "type_dirigeant": "personne morale"}]}
    c = entreprises._company(r)
    assert c["effectif"] == "250 à 499 salariés (INSEE 2024)"
    assert (c["ca"], c["annee_finances"]) == (2, "2024")
    assert c["dirigeants"] == [{"nom": "Jean Dupont", "qualite": "Président", "personne": "physique"},
                               {"nom": "HOLDING X", "qualite": "Directeur Général", "personne": "morale"}]


def test_procedures_collectives(monkeypatch):
    monkeypatch.setattr(entreprises, "get_json", lambda *a, **k: {"total_count": 0, "results": []})
    assert entreprises.procedures_collectives("123 456 789")["aucune"] is True


def test_hunter_discover_body(monkeypatch):
    seen = {}

    def fake(url, method="GET", **kw):
        seen.update(kw["json"])
        return {"meta": {"results": 1}, "data": [{"domain": "a.fr", "organization": "A", "emails_count": {"personal": 3}}]}

    monkeypatch.setattr(hunter, "get_json", fake)
    monkeypatch.setattr(hunter, "settings", type("S", (), {"hunter_api_key": "k"})())
    out = hunter.discover(industries=["Construction"], headcount=["51-200"], city="Lyon")
    assert out == {"total": 1, "entreprises": [{"domaine": "a.fr", "nom": "A", "emails_connus": 3}]}
    assert seen["headquarters_location"] == {"include": [{"country": "FR", "city": "Lyon"}]}
    assert seen["industry"] == {"include": ["Construction"]}
