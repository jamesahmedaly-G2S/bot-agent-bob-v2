"""
Module Prospects : contrôle de doublon dans le fichier maître G2S_Prospects_Charges_Sociales.xlsx.

Règle de comparaison (identique à la tâche quotidienne) : on ignore la casse, les accents,
le mot « Groupe »/« Group », la forme juridique et le texte entre parenthèses. Un nom composé
(« Prismeo, ex-Ghestem Cargo », « Wonderbox – Multipass ») compte pour chacun de ses alias.
"""

import re
import unicodedata
from pathlib import Path
from typing import Annotated

from pydantic import Field

from core.config import PROJECT_ROOT, settings
from core.errors import ToolError
from core.registry import command

DEFAULT_FILE = "G2S_Prospects_Charges_Sociales.xlsx"
# onglet -> en-tête de la colonne qui porte le nom de l'entreprise
SHEETS = {"Prospects": "Entreprise", "Historique complet": "Entreprise",
          "Second rang": "Entreprise", "Comptes concurrence": "Organisation"}

_LEGAL = r"sas|sasu|sa|sarl|eurl|sci|snc|scop|scic|se|sca|gie|sem|spa|gmbh|ltd|inc|holding"
_STOP = re.compile(rf"\b(groupe|group|grupo|{_LEGAL})\b")
_ALIAS_SPLIT = re.compile(r"\s+[–—-]\s+|,|/|\bex[- ]|\bnom commercial\b|\bdba\b")

_cache = {"key": None, "names": {}}


def normalize(name):
    """« Groupe Fauché SAS (Montauban, 82) » -> « fauche »."""
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = s.replace("&", " et ").replace("'", " ").replace("’", " ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = _STOP.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def aliases(name):
    """Toutes les formes normalisées d'un nom (nom complet et chacun de ses alias)."""
    raw = re.sub(r"\([^)]*\)", " ", str(name or ""))
    forms = {normalize(raw)} | {normalize(part) for part in _ALIAS_SPLIT.split(raw)}
    return {f for f in forms if len(f) >= 2}


def _path(fichier):
    p = Path(fichier or settings.prospects_xlsx or PROJECT_ROOT / DEFAULT_FILE)
    if not p.exists():
        raise ToolError(f"Fichier introuvable : {p}")
    return p


def known_names(fichier=None):
    """{forme normalisée: (onglet, nom d'origine)} pour tout le fichier ; relu seulement s'il a changé."""
    import openpyxl  # import local : dépendance chargée seulement si le module sert

    p = _path(fichier)
    key = (str(p), p.stat().st_mtime_ns)
    if _cache["key"] == key:
        return _cache["names"]
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    names = {}
    for sheet, header in SHEETS.items():
        if sheet not in wb.sheetnames:
            continue
        rows = wb[sheet].iter_rows(values_only=True)
        hdr = [str(h or "").strip() for h in next(rows, ())]
        if header not in hdr:
            continue
        col = hdr.index(header)
        for row in rows:
            value = row[col] if col < len(row) else None
            for form in aliases(value):
                names.setdefault(form, (sheet, value))
    wb.close()
    _cache.update(key=key, names=names)
    return names


def find(entreprise, fichier=None):
    """Renvoie (onglet, nom trouvé) si l'entreprise est déjà dans le fichier, sinon None."""
    names = known_names(fichier)
    for form in aliases(entreprise):
        if form in names:
            return names[form]
    return None


@command("prospect_existe", cli_positional=("entreprise",))
def prospect_existe(
    entreprise: Annotated[str, Field(description="Nom de l'entreprise à contrôler (forme libre)")],
    fichier: Annotated[str | None, Field(
        description="Chemin du fichier xlsx ; vide = PROSPECTS_XLSX ou le fichier maître du projet")] = None,
) -> bool:
    """Indique si une entreprise est déjà présente dans le fichier maître des prospects : true ou false.

    Cherche dans les onglets Prospects, Historique complet, Second rang et Comptes concurrence
    (une entreprise suivie par un concurrent ne doit jamais être ajoutée). La comparaison ignore
    la casse, les accents, « Groupe », la forme juridique et le texte entre parenthèses.
    À appeler AVANT toute recherche sur un nouveau prospect.
    """
    return find(entreprise, fichier) is not None
