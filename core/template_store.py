"""
Stockage des modèles d'emails (templates).

Interface unique `TemplateStore`, plusieurs implémentations interchangeables :
  - JsonTemplateStore   : fichier JSON (défaut, versionné dans templates/) ;
  - SQLiteTemplateStore : base SQLite.
Pour MySQL / PostgreSQL : écrire une classe avec les mêmes méthodes
(`all()` suffit, le filtrage est commun) et l'ajouter dans get_store().

Le choix se fait dans le .env :
    TEMPLATES_BACKEND=json | sqlite
    TEMPLATES_PATH=chemin du fichier (facultatif)
"""

import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Protocol

from core.config import PROJECT_ROOT, settings
from core.errors import ToolError

# Variables {{nom}} : minuscules, chiffres et _, sans accents.
VARIABLE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
VARIABLE_NAME_RE = re.compile(r"^[a-z0-9_]+$")

DEFAULT_JSON_PATH = PROJECT_ROOT / "templates" / "email_templates.json"
DEFAULT_SQLITE_PATH = PROJECT_ROOT / "data" / "templates.sqlite"


@dataclass(frozen=True)
class Template:
    code: str
    titre: str
    categorie: str              # prospection, relance_1, relance_2, apres_rdv...
    sujet: str
    corps: str
    variables: list[str] = field(default_factory=list)
    langue: str = "fr"
    secteur: str | None = None  # None = modèle générique, tous secteurs
    ton: str = "pro"
    actif: bool = True

    @classmethod
    def from_dict(cls, data):
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Template {data.get('code')!r} : champs inconnus {sorted(unknown)}")
        return cls(**data)

    def to_dict(self):
        return asdict(self)

    def variables_in_text(self):
        """Variables réellement utilisées dans le sujet et le corps, dans l'ordre d'apparition."""
        return list(dict.fromkeys(VARIABLE_RE.findall(f"{self.sujet}\n{self.corps}")))

    def problems(self):
        """Incohérences du modèle (liste vide si tout va bien)."""
        issues = []
        used, declared = self.variables_in_text(), self.variables
        if missing := [v for v in used if v not in declared]:
            issues.append(f"variables utilisées mais non déclarées : {missing}")
        if unused := [v for v in declared if v not in used]:
            issues.append(f"variables déclarées mais absentes du texte : {unused}")
        if bad := [v for v in used if not VARIABLE_NAME_RE.match(v)]:
            issues.append(f"noms de variables invalides (minuscules, sans accents) : {bad}")
        return issues


class TemplateStore(Protocol):
    def all(self) -> list[Template]:
        """Tous les modèles, actifs ou non."""


def _norm(value):
    """Filtre vide ou espaces -> None ; sinon minuscules sans espaces autour."""
    if value is None:
        return None
    value = value.strip().lower()
    return value or None


def list_templates(store, categorie=None, langue=None, secteur=None):
    """Modèles actifs correspondant aux filtres (comparaison insensible à la casse)."""
    categorie, langue, secteur = _norm(categorie), _norm(langue), _norm(secteur)
    return [
        t for t in store.all()
        if t.actif
        and (categorie is None or t.categorie.lower() == categorie)
        and (langue is None or t.langue.lower() == langue)
        and (secteur is None or (t.secteur or "").lower() == secteur)
    ]


def get_template(store, code):
    """Modèle actif par son code ; ToolError explicite s'il n'existe pas."""
    wanted = (code or "").strip().lower()
    for t in store.all():
        if t.actif and t.code.lower() == wanted:
            return t
    available = ", ".join(sorted(t.code for t in store.all() if t.actif)) or "aucun"
    raise ToolError(f"Aucun modèle actif avec le code {code!r}. "
                    f"Codes disponibles : {available}. Utiliser lister_templates pour les détails.")


# --------------------------------------------------------------------------- #
# Implémentations
# --------------------------------------------------------------------------- #

class JsonTemplateStore:
    """Modèles dans un fichier JSON : une liste d'objets (voir templates/email_templates.json)."""

    def __init__(self, path=DEFAULT_JSON_PATH):
        self.path = Path(path)

    def all(self):
        if not self.path.exists():
            return []
        with open(self.path, encoding="utf-8") as f:
            return [Template.from_dict(d) for d in json.load(f)]


class SQLiteTemplateStore:
    """Modèles dans une base SQLite (table email_templates)."""

    def __init__(self, path=DEFAULT_SQLITE_PATH):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("""
            CREATE TABLE IF NOT EXISTS email_templates (
                code      TEXT PRIMARY KEY,
                titre     TEXT NOT NULL,
                categorie TEXT NOT NULL,
                langue    TEXT NOT NULL DEFAULT 'fr',
                secteur   TEXT,
                ton       TEXT NOT NULL DEFAULT 'pro',
                sujet     TEXT NOT NULL,
                corps     TEXT NOT NULL,
                variables TEXT NOT NULL DEFAULT '[]',   -- liste JSON
                actif     INTEGER NOT NULL DEFAULT 1
            )""")
        return conn

    def all(self):
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM email_templates ORDER BY code").fetchall()
        return [Template.from_dict({**dict(r), "variables": json.loads(r["variables"]),
                                    "actif": bool(r["actif"])}) for r in rows]

    def save(self, templates):
        """Ajoute ou remplace des modèles (ex. import depuis le JSON)."""
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO email_templates VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(t.code, t.titre, t.categorie, t.langue, t.secteur, t.ton, t.sujet, t.corps,
                  json.dumps(t.variables), int(t.actif)) for t in templates])


def get_store():
    """Backend configuré dans le .env (TEMPLATES_BACKEND, TEMPLATES_PATH)."""
    backend = settings.templates_backend.lower()
    path = settings.templates_path or None
    if backend == "json":
        return JsonTemplateStore(path or DEFAULT_JSON_PATH)
    if backend == "sqlite":
        return SQLiteTemplateStore(path or DEFAULT_SQLITE_PATH)
    raise ToolError(f"TEMPLATES_BACKEND inconnu : {backend!r} (attendu : json ou sqlite).")
