"""
Module Vérification d'emails par SMTP (gratuit, sans API).

Principe : on se connecte au serveur mail du domaine et on simule le début d'un
envoi (EHLO, MAIL FROM, RCPT TO) puis on raccroche : aucun message n'est envoyé.
La réponse au RCPT TO indique si la boîte existe.

Si l'email testé n'existe pas, on génère les variantes probables à partir du
prénom et du nom (prenom.nom, pnom, nom.prenom...) et on les teste toutes.

Limites à connaître :
  - les messageries grand public (Gmail, Outlook, Yahoo...) bloquent ou faussent
    ces tests : elles sont reconnues d'emblée (statut « webmail »), sans test ;
  - certains domaines acceptent toutes les adresses (« accept_all ») : le test
    n'y prouve rien, on le signale au lieu de renvoyer de faux positifs ;
  - certains serveurs répondent « réessayez plus tard » (greylisting) ou
    refusent les connexions d'IP résidentielles : le statut est alors « inconnu » ;
  - le port 25 sortant doit être ouvert sur le réseau qui exécute le code.
"""

import logging
import re
import smtplib
import unicodedata
import uuid
from typing import Annotated

import dns.exception
import dns.resolver
from pydantic import Field

from core.config import settings
from core.email_status import ACCEPT_ALL, AUCUN, INCONNU, INVALIDE, VALIDE, WEBMAIL, WEBMAIL_DOMAINS
from core.registry import command

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# --------------------------------------------------------------------------- #
# Test SMTP
# --------------------------------------------------------------------------- #

_DNS_ATTEMPTS = 2


class _DNSUnavailable(Exception):
    """Le DNS n'a pas répondu : on ne sait rien du domaine."""


def _mx_hosts(domain):
    """Serveurs mail du domaine, par ordre de priorité ([] si le domaine n'existe pas).

    Lève _DNSUnavailable si le DNS ne répond pas (délai dépassé, panne) : ce n'est
    pas une preuve que le domaine n'existe pas.
    """
    for attempt in range(1, _DNS_ATTEMPTS + 1):
        try:
            answers = dns.resolver.resolve(domain, "MX", lifetime=settings.smtp_timeout)
            return [str(r.exchange).rstrip(".") for r in sorted(answers, key=lambda r: r.preference)]
        except dns.resolver.NoAnswer:
            return [domain]  # pas de MX : la norme prévoit de tenter le domaine lui-même
        except dns.resolver.NXDOMAIN:
            return []
        except dns.exception.DNSException as e:
            log.warning("DNS %s, essai %d/%d : %s", domain, attempt, _DNS_ATTEMPTS, e)
            error = e
    raise _DNSUnavailable(str(error)) from error


_UNKNOWN_USER = re.compile(
    r"user unknown|unknown user|no such user|does not exist|doesn't exist|not found|"
    r"invalid recipient|recipient rejected|mailbox unavailable|address rejected|"
    r"n'existe pas|inconnu", re.I)


# Microsoft 365 refuse ainsi les destinataires absents de l'annuaire du domaine.
_M365_UNKNOWN_USER = re.compile(r"5\.4\.1\s+Recipient address rejected: Access denied", re.I)


def _classify(code, msg):
    """Interprète la réponse au RCPT TO.

    Seul un refus qui porte sur la boîte (code étendu 5.1.x, message explicite, ou
    5.4.1 de Microsoft 365) signifie « adresse inexistante ». Un 5.7.x (IP bloquée, anti-spam) ne dit rien
    sur l'adresse : il donne INCONNU, pour ne pas conclure à tort.
    """
    if code in (250, 251):
        return VALIDE
    if 500 <= code < 600:
        text = msg.decode(errors="replace")
        if _M365_UNKNOWN_USER.match(text):
            return INVALIDE
        if re.match(r"5\.1\.\d+", text) or (not re.match(r"5\.\d+\.\d+", text) and _UNKNOWN_USER.search(text)):
            return INVALIDE
    return INCONNU


class _DomainProbe:
    """Session SMTP vers un domaine, réutilisée pour tester plusieurs adresses."""

    def __init__(self, domain):
        self.domain = domain
        self.smtp = None
        self.error = None
        self.no_mail_domain = False
        self._cache = {}
        self._connect()
        # Domaine accept_all ? On teste une adresse qui ne peut pas exister.
        self.accept_all = self.check(f"verif-{uuid.uuid4().hex[:12]}@{domain}") == VALIDE

    def _connect(self):
        try:
            hosts = _mx_hosts(self.domain)
        except _DNSUnavailable:
            self.error = (f"Le DNS n'a pas répondu pour {self.domain} : impossible de conclure, "
                          "réessayer plus tard.")
            return
        if not hosts:
            self.no_mail_domain = True
            self.error = f"Le domaine {self.domain} n'existe pas."
            return
        for host in hosts[:2]:
            try:
                smtp = smtplib.SMTP(host, 25, timeout=settings.smtp_timeout,
                                    local_hostname=settings.smtp_helo_host or None)
                smtp.ehlo_or_helo_if_needed()
                code, msg = smtp.mail(settings.smtp_from)
                if code != 250:
                    smtp.close()
                    raise smtplib.SMTPResponseException(code, msg)
                self.smtp = smtp
                log.info("Connecté à %s pour %s", host, self.domain)
                return
            except (OSError, smtplib.SMTPException) as e:
                log.warning("Échec SMTP %s : %s", host, e)
                self.error = f"Serveur mail de {self.domain} injoignable ou refus de connexion ({e})."

    def check(self, email):
        """Renvoie VALIDE, INVALIDE ou INCONNU pour une adresse du domaine."""
        email = email.lower()
        if email in self._cache:
            return self._cache[email]
        if self.smtp is None:
            return INCONNU
        try:
            code, msg = self.smtp.rcpt(email)
        except (OSError, smtplib.SMTPException) as e:
            log.warning("RCPT %s interrompu : %s", email, e)
            self.smtp = None
            return INCONNU
        status = _classify(code, msg)
        if status == INCONNU and 500 <= code < 600:
            # Refus « politique » (IP sur liste noire, anti-spam...) : inutile d'insister.
            self.error = (f"Le serveur de {self.domain} refuse la vérification depuis cette IP "
                          f"({code} {msg.decode(errors='replace')[:150]}).")
            self.close()
            self.smtp = None
        self._cache[email] = status
        return status

    def close(self):
        if self.smtp is not None:
            try:
                self.smtp.quit()
            except (OSError, smtplib.SMTPException):
                pass


# --------------------------------------------------------------------------- #
# Génération des variantes d'adresse
# --------------------------------------------------------------------------- #

def _normalize(name):
    """« Jean-Édouard » -> « jeanedouard » (sans accents, espaces ni tirets)."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _names_from_local(local):
    """« jean.dupont » -> [("jean", "dupont"), ("dupont", "jean")] ; [] si indéductible."""
    parts = [p for p in re.split(r"[._\-]", local) if p]
    if len(parts) == 2 and all(len(p) > 1 and p.isalpha() for p in parts):
        return [(parts[0], parts[1]), (parts[1], parts[0])]
    return []


def email_patterns(first_name, last_name, domain):
    """Variantes courantes d'adresses professionnelles, des plus fréquentes aux plus rares."""
    f, l = _normalize(first_name), _normalize(last_name)
    if not f or not l:
        return []
    locals_ = [
        f"{f}.{l}", f"{f[0]}{l}", f"{f}{l}", f"{f[0]}.{l}", f"{f}", f"{l}",
        f"{f}_{l}", f"{f}-{l}", f"{l}.{f}", f"{l}{f}", f"{l}{f[0]}", f"{f}{l[0]}",
        f"{l}.{f[0]}", f"{f}.{l[0]}",
    ]
    return [f"{x}@{domain}" for x in dict.fromkeys(locals_)]


# --------------------------------------------------------------------------- #
# Commande
# --------------------------------------------------------------------------- #

def _row(demande, email, statut, methode, message=None):
    return {"email_demande": demande, "email": email, "statut": statut,
            "methode": methode, "message": message}


def _verify_one(email, probe, first_name, last_name):
    domain = email.split("@")[1]
    if probe.no_mail_domain:
        return [_row(email, None, INVALIDE, None, probe.error)]
    if probe.smtp is None and probe.error:
        return [_row(email, None, INCONNU, None, probe.error)]
    if probe.accept_all:
        return [_row(email, email, ACCEPT_ALL, "direct",
                     "Le domaine accepte toutes les adresses : impossible de confirmer l'email.")]

    status = probe.check(email)
    if status == VALIDE:
        return [_row(email, email, VALIDE, "direct")]

    if first_name and last_name:
        name_pairs = [(first_name, last_name)]
    else:
        name_pairs = _names_from_local(email.split("@")[0])
    candidates = list(dict.fromkeys(
        p for f, l in name_pairs for p in email_patterns(f, l, domain) if p != email.lower()))

    found, unknown = [], 0
    for candidate in candidates:
        s = probe.check(candidate)
        if s == VALIDE:
            found.append(_row(email, candidate, VALIDE, "pattern"))
        elif s == INCONNU:
            unknown += 1
    if found:
        return found

    if status == INCONNU or unknown:
        return [_row(email, None, INCONNU, None, probe.error or
                     "Le serveur n'a pas répondu clairement (greylisting ou blocage) : réessayer plus tard.")]
    if not candidates:
        return [_row(email, None, AUCUN, None,
                     "Aucun email n'a été trouvé (prénom et nom non déductibles de l'adresse : "
                     "les fournir pour tester les variantes).")]
    return [_row(email, None, AUCUN, None, "Aucun email n'a été trouvé")]


@command("email_check", cost="Gratuit (test SMTP direct, sans API)")
def email_check(
    emails: Annotated[list[str], Field(min_length=1, max_length=20,
                                       description="Adresses email à vérifier (1 à 20)")],
    first_name: Annotated[str | None, Field(
        description="Prénom de la personne, pour générer les variantes si l'email est invalide. "
                    "Par défaut, déduit de l'adresse (ex. jean.dupont@...). "
                    "À n'utiliser que si toutes les adresses concernent la même personne.")] = None,
    last_name: Annotated[str | None, Field(
        description="Nom de famille de la personne (voir first_name)")] = None,
) -> list[dict]:
    """Vérifie si une ou plusieurs adresses email existent, par un test SMTP sans envoi de message.

    Si une adresse est valide, elle est renvoyée. Sinon, les variantes probables
    (prenom.nom, pnom, nom.prenom...) sont générées à partir du prénom et du nom et testées ;
    les variantes valides sont renvoyées.
    Chaque ligne contient : email_demande, email (trouvé ou null), statut, methode, message.
    Statuts : "valide" ; "aucun" (aucun email n'a été trouvé) ; "accept_all" (le domaine accepte
    toutes les adresses, le test ne prouve rien) ; "webmail" (Gmail, Outlook, Yahoo... : non
    vérifiable par SMTP, aucun test fait) ; "invalide" (syntaxe ou domaine inexistant) ;
    "inconnu" (DNS ou serveur injoignable, IP bloquée ou réponse ambiguë : le message explique,
    ne pas en conclure que l'adresse est fausse).
    Gratuit : à préférer à hunter_verify pour les adresses professionnelles.
    Pour un webmail, seul hunter_verify (payant) peut donner une indication.
    """
    probes, rows = {}, []
    try:
        for raw in emails:
            email = raw.strip()
            if not EMAIL_RE.match(email):
                rows.append(_row(raw, None, INVALIDE, None, "Syntaxe d'adresse email invalide."))
                continue
            domain = email.split("@")[1].lower()
            if domain in WEBMAIL_DOMAINS:
                rows.append(_row(email, None, WEBMAIL, None,
                                 f"{domain} est une messagerie grand public : elle bloque les tests "
                                 "SMTP et ses adresses ne suivent pas de schéma prenom.nom. "
                                 "Non vérifiable gratuitement."))
                continue
            if domain not in probes:
                probes[domain] = _DomainProbe(domain)
            rows += _verify_one(email, probes[domain], first_name, last_name)
    finally:
        for probe in probes.values():
            probe.close()
    return rows
