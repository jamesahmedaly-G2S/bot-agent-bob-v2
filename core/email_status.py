"""
Vocabulaire commun des statuts d'email, partagé par tous les outils
(email_check, hunter_verify...) pour qu'une même situation porte le même nom.
"""

VALIDE = "valide"          # la boîte existe
INVALIDE = "invalide"      # la boîte n'existe pas (ou syntaxe / domaine invalide)
ACCEPT_ALL = "accept_all"  # le domaine accepte toutes les adresses : impossible de confirmer
WEBMAIL = "webmail"        # messagerie grand public (Gmail, Outlook...) : non vérifiable par SMTP
JETABLE = "jetable"        # adresse temporaire / jetable
INCONNU = "inconnu"        # pas de réponse exploitable (blocage, délai dépassé...)
AUCUN = "aucun"            # aucune adresse valide trouvée parmi les variantes testées

# Statuts bruts de l'API Hunter -> vocabulaire commun
FROM_HUNTER = {
    "valid": VALIDE,
    "invalid": INVALIDE,
    "accept_all": ACCEPT_ALL,
    "webmail": WEBMAIL,
    "disposable": JETABLE,
    "unknown": INCONNU,
}

# Messageries grand public : elles bloquent ou faussent les tests SMTP, et leurs
# adresses ne suivent pas de schéma prenom.nom.
WEBMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com",
    "outlook.com", "outlook.fr", "hotmail.com", "hotmail.fr", "live.com", "live.fr", "msn.com",
    "yahoo.com", "yahoo.fr", "ymail.com", "rocketmail.com",
    "icloud.com", "me.com", "mac.com",
    "aol.com", "aol.fr", "gmx.com", "gmx.fr", "gmx.de", "mail.com",
    "orange.fr", "wanadoo.fr", "free.fr", "sfr.fr", "neuf.fr", "laposte.net", "bbox.fr",
    "numericable.fr", "protonmail.com", "proton.me", "yandex.com", "yandex.ru", "zoho.com",
})
