"""Configuration centralisée : toutes les clés et réglages au même endroit."""

import os
from dataclasses import dataclass


def _load_dotenv(path=".env"):
    """Charge un fichier .env simple (CLE=valeur) sans dépendance externe."""
    if not os.path.exists(path):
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


settings = Settings()
