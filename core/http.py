"""Client HTTP partagé par tous les modules (session, timeout, retries)."""

import time
import requests

from core.config import settings
from core.errors import ToolError

_session = requests.Session()
_session.headers["User-Agent"] = "veille-app/1.0"


class APIError(ToolError):
    """Erreur d'appel à un service externe."""


def get(url, params=None, headers=None, max_retries=3, retry_on=(429, 500, 502, 503)):
    """GET avec nouvelles tentatives ; renvoie l'objet Response."""
    params = {k: v for k, v in (params or {}).items() if v is not None}
    for attempt in range(1, max_retries + 1):
        try:
            resp = _session.get(url, params=params, headers=headers, timeout=settings.http_timeout)
        except requests.RequestException as e:
            if attempt == max_retries:
                raise APIError(f"Erreur réseau : {e}") from e
            time.sleep(2 ** attempt)
            continue
        if resp.status_code in retry_on and attempt < max_retries:
            time.sleep(2 ** attempt)
            continue
        return resp
    raise APIError("Nombre maximal de tentatives atteint.")


def post(url, json=None, data=None, headers=None, max_retries=3, retry_on=(429, 500, 502, 503)):
    """POST avec nouvelles tentatives ; renvoie l'objet Response."""
    for attempt in range(1, max_retries + 1):
        try:
            resp = _session.post(url, json=json, data=data, headers=headers, timeout=settings.http_timeout)
        except requests.RequestException as e:
            if attempt == max_retries:
                raise APIError(f"Erreur réseau : {e}") from e
            time.sleep(2 ** attempt)
            continue
        if resp.status_code in retry_on and attempt < max_retries:
            time.sleep(2 ** attempt)
            continue
        return resp
    raise APIError("Nombre maximal de tentatives atteint.")


def get_json(url, method="GET", **kwargs):
    resp = post(url, **kwargs) if method == "POST" else get(url, **kwargs)
    try:
        payload = resp.json()
    except ValueError:
        raise APIError(f"Réponse non JSON (HTTP {resp.status_code})")
    if not resp.ok:
        raise APIError(f"HTTP {resp.status_code} : {payload}")
    return payload
