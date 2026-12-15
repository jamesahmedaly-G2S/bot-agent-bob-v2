"""Une panne DNS ne doit jamais faire passer une adresse pour invalide."""

import dns.exception
import dns.resolver
import pytest

from core.email_status import INCONNU, INVALIDE
from modules import email_check as ec


class _MX:
    preference = 0
    exchange = "mx.exemple.fr."


def _dns(monkeypatch, *reponses):
    """Simule le DNS : une réponse (liste ou exception) par appel."""
    appels = iter(reponses)

    def resolve(*args, **kwargs):
        r = next(appels)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(ec.dns.resolver, "resolve", resolve)


@pytest.mark.parametrize("erreur", [dns.exception.Timeout, dns.resolver.NoNameservers])
def test_panne_dns_donne_inconnu(monkeypatch, erreur):
    _dns(monkeypatch, erreur(), erreur())
    [ligne] = ec.email_check(["jean.dupont@exemple.fr"])
    assert ligne["statut"] == INCONNU
    assert "DNS" in ligne["message"]


def test_panne_dns_passagere_est_reessayee(monkeypatch):
    _dns(monkeypatch, dns.exception.Timeout(), [_MX()])
    assert ec._mx_hosts("exemple.fr") == ["mx.exemple.fr"]


def test_domaine_inexistant_reste_invalide(monkeypatch):
    _dns(monkeypatch, dns.resolver.NXDOMAIN())
    [ligne] = ec.email_check(["jean.dupont@exemple.fr"])
    assert ligne["statut"] == INVALIDE


def test_sans_mx_on_tente_le_domaine(monkeypatch):
    _dns(monkeypatch, dns.resolver.NoAnswer())
    assert ec._mx_hosts("exemple.fr") == ["exemple.fr"]


@pytest.mark.parametrize("message, attendu", [
    (b"5.4.1 Recipient address rejected: Access denied. For more information see ...", INVALIDE),
    (b"5.4.1 Relay access denied", INCONNU),
    (b"5.7.1 Service unavailable, client host blocked", INCONNU),
])
def test_refus_microsoft_365_distingue_du_blocage_ip(message, attendu):
    assert ec._classify(550, message) == attendu
