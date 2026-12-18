"""Configuration centralisée : toutes les clés et réglages au même endroit."""

import os
from dataclasses import dataclass
from pathlib import Path

# Racine du projet, indépendante du dossier courant (un client MCP lance le
# serveur depuis son propre dossier, pas depuis celui du projet).
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path=PROJECT_ROOT / ".env"):
    """Charge un fichier .env simple (CLE=valeur) sans dépendance externe."""
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_dotenv()


@dataclass(frozen=True)
class Settings:
    hunter_api_key: str = os.getenv("HUNTER_API_KEY", "")
    http_timeout: int = int(os.getenv("HTTP_TIMEOUT", "15"))
    news_lang: str = os.getenv("NEWS_LANG", "fr")
    news_country: str = os.getenv("NEWS_COUNTRY", "FR")
    # Vérification SMTP (modules/email_check.py)
    smtp_helo_host: str = os.getenv("SMTP_HELO_HOST", "")  # vide = nom de la machine
    smtp_from: str = os.getenv("SMTP_FROM", "")            # vide = expéditeur nul <>
    smtp_timeout: int = int(os.getenv("SMTP_TIMEOUT", "8"))  # secondes, par serveur et par commande
    # Modèles d'emails (core/template_store.py)
    templates_backend: str = os.getenv("TEMPLATES_BACKEND", "json")  # json | sqlite
    templates_path: str = os.getenv("TEMPLATES_PATH", "")             # vide = emplacement par défaut
    signatures_path: str = os.getenv("SIGNATURES_PATH", "")           # vide = templates/signatures.json
    # Brouillons (core/brouillon.py), propres à chaque poste
    signature_defaut: str = os.getenv("SIGNATURE_DEFAUT", "")         # code de la signature de l'utilisateur
    brouillons_dir: str = os.getenv("BROUILLONS_DIR", "")             # vide = Documents\Agent Bob\Brouillons
    # Recherche web (modules/web.py) : brave | tavily | serper
    web_search_provider: str = os.getenv("WEB_SEARCH_PROVIDER", "brave")
    web_search_api_key: str = os.getenv("WEB_SEARCH_API_KEY", "")
    # Fichier maître des prospects (modules/prospects.py)
    prospects_xlsx: str = os.getenv("PROSPECTS_XLSX", "")             # vide = G2S_Prospects_Charges_Sociales.xlsx du projet


settings = Settings()
