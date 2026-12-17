"""
Signatures et gabarit d'email : stockage et rendu 100 % déterministe (texte + HTML).

Partage des responsabilités :
  - l'IA fournit seulement le sujet et le corps brut (texte simple, sans signature) ;
  - ce module impose seul la structure finale : gabarit figé, signature verrouillée.

Gabarit HTML (identique à chaque exécution) :
  <table> conteneur, largeur max 600 px
    <!-- zone:corps -->      paragraphes <p> tous stylés à l'identique
    <!-- zone:signature -->  formule de politesse (telle quelle)
                             ligne de séparation
                             nom_complet (gras)
                             poste + organisation (lien, mise en forme par segments)
                             téléphone (si non vide)
                             lien de rendez-vous (si non vide)
                             logo (<img> largeur et hauteur fixes, display:block)
Chaque <td> et chaque <img> porte ses styles inline (font-family, font-size,
line-height, margin, padding, color) : aucun style ne dépend du client mail.
Toutes les valeurs sont échappées : ni la signature ni le corps ne peuvent injecter de HTML.

Stockage : templates/signatures.json (chemin modifiable via SIGNATURES_PATH).
"""

import json
import re
from dataclasses import dataclass, fields, replace
from html import escape
from pathlib import Path
from typing import Protocol

from core.config import PROJECT_ROOT, settings
from core.errors import ToolError

DEFAULT_PATH = PROJECT_ROOT / "templates" / "signatures.json"

# --- Charte figée du gabarit ------------------------------------------------
DEFAULT_ACCENT = "#E67E22"
TEXT_COLOR = "#222222"
MUTED_COLOR = "#555555"
LINK_COLOR = "#1155CC"
FONT = "Arial, Helvetica, sans-serif"
MAX_WIDTH = 600
SEPARATOR_WIDTH = 240
TEXT_SEPARATOR = "_" * 30

FONT_SIZE = "16px"
LINE_HEIGHT = "26px"

_BASE = f"font-family:{FONT};font-size:{FONT_SIZE};line-height:{LINE_HEIGHT};color:{TEXT_COLOR};"
STYLE_TABLE = f"width:100%;max-width:{MAX_WIDTH}px;border-collapse:collapse;margin:0;padding:0;"
STYLE_TD = f"{_BASE}margin:0;padding:0;"
STYLE_P = f"{_BASE}margin:0 0 16px 0;padding:0;"
STYLE_TD_FORMULE = f"{_BASE}margin:0;padding:8px 0 12px 0;"
STYLE_TD_SEPARATOR = (f"{_BASE}margin:0;padding:0;font-size:0;line-height:0;height:1px;"
                      f"border-top:1px solid {TEXT_COLOR};")
STYLE_TD_NAME = f"{_BASE}margin:0;padding:22px 0 0 0;"
STYLE_TD_SIG = f"{_BASE}margin:0;padding:0;"
STYLE_TD_LOGO = f"{_BASE}margin:0;padding:100px 0 0 0;"

_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}){1,2}$")


@dataclass(frozen=True)
class Signature:
    code: str
    formule_politesse: str          # ex. « Bien cordialement »
    nom_complet: str
    poste: str
    organisation: str
    logo_url: str                   # HTTPS attendu
    logo_alt: str
    organisation_url: str | None = None
    telephone: str | None = None    # None = non affiché
    lien_agenda: str | None = None  # lien de prise de rendez-vous, None = non affiché
    logo_width: int = 110
    logo_height: int | None = None  # hauteur fixe en px ; None = carré (= logo_width), avec avertissement
    accent_color: str = DEFAULT_ACCENT
    # Mise en forme du nom de l'organisation, mot par mot (facultatif). Ex. :
    # [{"texte": "Groupe "}, {"texte": "Social", "gras": true, "couleur": "accent"}, ...]
    # couleur : "#RRGGBB" ou "accent" (= accent_color). Le texte assemblé doit valoir `organisation`.
    organisation_segments: list[dict] | None = None
    # PNG joint aux brouillons, chemin relatif à signatures.json (voir core/brouillon.py).
    logo_fichier: str | None = None

    @classmethod
    def from_dict(cls, data):
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"Signature {data.get('code')!r} : champs inconnus {sorted(unknown)}")
        return cls(**data)

    def with_overrides(self, overrides):
        """Copie avec des valeurs remplacées ; une valeur null/vide masque un champ facultatif."""
        if not overrides:
            return self
        unknown = set(overrides) - set(OVERRIDABLE_FIELDS)
        if unknown:
            raise ToolError(f"Surcharge(s) inconnue(s) : {sorted(unknown)}. "
                            f"Champs modifiables : {', '.join(OVERRIDABLE_FIELDS)}.")
        changes = {}
        for key, value in overrides.items():
            if isinstance(value, str):
                value = value.strip()
            if value in (None, "") and key not in OPTIONAL_FIELDS:
                raise ToolError(f"Le champ {key!r} est obligatoire : il ne peut pas être masqué.")
            if key in ("logo_width", "logo_height"):
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise ToolError(f"{key} doit être un nombre entier de pixels (reçu {value!r}).")
            changes[key] = (value or None) if key in OPTIONAL_FIELDS else value
        return replace(self, **changes)


OVERRIDABLE_FIELDS = tuple(f.name for f in fields(Signature)
                           if f.name not in ("code", "organisation_segments", "logo_fichier"))
OPTIONAL_FIELDS = ("organisation_url", "telephone", "lien_agenda")


# --------------------------------------------------------------------------- #
# Stockage
# --------------------------------------------------------------------------- #

class SignatureStore(Protocol):
    def all(self) -> list[Signature]: ...


class JsonSignatureStore:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)

    def all(self):
        if not self.path.exists():
            return []
        with open(self.path, encoding="utf-8") as f:
            return [Signature.from_dict(d) for d in json.load(f)]


def get_store():
    return JsonSignatureStore(settings.signatures_path or DEFAULT_PATH)


def get_signature(store, code):
    wanted = (code or "").strip().lower()
    signatures = store.all()
    for s in signatures:
        if s.code.lower() == wanted:
            return s
    available = ", ".join(sorted(s.code for s in signatures)) or "aucune"
    raise ToolError(f"Aucune signature avec le code {code!r}. Codes disponibles : {available}.")


# --------------------------------------------------------------------------- #
# Contrôles
# --------------------------------------------------------------------------- #

def _safe_url(url):
    """URL utilisable dans un lien : http(s) uniquement (pas de javascript:, data:...)."""
    return url if url and re.match(r"^https?://", url, re.I) else None


def _tel_uri(telephone):
    """« +33 6 12 34 56 78 » -> « tel:+33612345678 »."""
    digits = re.sub(r"[^\d+]", "", telephone)
    return f"tel:{digits}" if digits else None


def _formule(signature):
    """Formule de politesse telle qu'enregistrée (aucune ponctuation ajoutée)."""
    return signature.formule_politesse.strip()


def _segments(signature):
    """Segments du nom de l'organisation ; un seul segment simple par défaut.

    Si le texte des segments ne correspond pas à `organisation` (ex. organisation
    remplacée par une surcharge), on revient au texte simple.
    """
    segs = signature.organisation_segments
    if segs and "".join(s.get("texte", "") for s in segs) == signature.organisation:
        return segs
    return [{"texte": signature.organisation}]


def _accent(signature):
    return signature.accent_color if _COLOR_RE.match(signature.accent_color or "") else DEFAULT_ACCENT


def _logo_height(signature):
    return signature.logo_height or signature.logo_width


def check(signature):
    """Avertissements (n'empêchent pas le rendu)."""
    warnings = []
    if not signature.logo_url:
        warnings.append("Aucun logo_url : la signature est rendue sans logo.")
    elif not signature.logo_url.lower().startswith("https://"):
        warnings.append(f"logo_url ne commence pas par https:// ({signature.logo_url}) : "
                        "beaucoup de clients mail bloqueront l'image.")
    if signature.logo_url and not signature.logo_height:
        warnings.append(f"logo_height non renseigné : hauteur fixée à {signature.logo_width} px "
                        "(logo carré), le logo peut être déformé.")
    if not _COLOR_RE.match(signature.accent_color or ""):
        warnings.append(f"accent_color invalide ({signature.accent_color!r}) : "
                        f"couleur par défaut {DEFAULT_ACCENT} utilisée.")
    for key in ("organisation_url", "lien_agenda"):
        value = getattr(signature, key)
        if value and not _safe_url(value):
            warnings.append(f"{key} ignoré : seuls les liens http(s) sont acceptés ({value!r}).")
    for key in ("logo_width", "logo_height"):
        value = getattr(signature, key)
        if value is not None and not 0 < value <= MAX_WIDTH:
            warnings.append(f"{key} inhabituel ({value} px).")
    if segs := signature.organisation_segments:
        if "".join(s.get("texte", "") for s in segs) != signature.organisation:
            warnings.append("organisation_segments ignorés : leur texte assemblé ne correspond pas à "
                            f"organisation ({signature.organisation!r}).")
        for s in segs:
            if unknown := set(s) - {"texte", "gras", "couleur"}:
                warnings.append(f"organisation_segments : clés inconnues {sorted(unknown)}.")
            couleur = s.get("couleur")
            if couleur and couleur != "accent" and not _COLOR_RE.match(couleur):
                warnings.append(f"organisation_segments : couleur invalide {couleur!r} (ignorée).")
    return warnings


# --------------------------------------------------------------------------- #
# Nettoyage du corps fourni par l'IA (anti-doublon de signature)
# --------------------------------------------------------------------------- #

# Formules de fin de message, seules sur leur ligne.
_SIGN_OFF_RE = re.compile(
    r"^(?:(?:bien|très|tres)\s+)?cordialement"
    r"|^bien\s+(?:à|a)\s+vous"
    r"|^(?:sinc[èe]res|meilleures|bonnes|mes)\s+salutations"
    r"|^salutations(?:\s+distingu[ée]es)?"
    r"|^(?:veuillez\s+agr[ée]er|je\s+vous\s+prie\s+d'agr[ée]er)"
    r"|^(?:respectueusement|amicalement|sinc[èe]rement)"
    r"|^(?:(?:best|kind|warm|warmest)\s+)?regards"
    r"|^best(?:\s+wishes)?$|^best,$"
    r"|^(?:sincerely|yours\s+sincerely|yours\s+truly|cheers)"
    r"|^(?:--|—|__+)$",
    re.I)
_MAX_SIGNATURE_LINES = 8  # au-delà, ce qui suit la formule est du contenu, pas une signature


def _normalize_body(text):
    """Fins de ligne Unix, espaces de fin supprimés, au plus une ligne vide d'affilée."""
    lines = [line.rstrip() for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def strip_signature(corps_brut, signature):
    """Retire une signature déjà écrite par l'IA à la fin du corps.

    Renvoie (corps_nettoyé, texte_retiré). On coupe à la dernière formule de fin
    (« Cordialement », « Best regards », « -- »...) ou à la formule de la signature
    officielle, si elle figure dans les dernières lignes et n'est suivie que de
    quelques lignes courtes ; puis on retire les lignes finales qui reprennent un
    champ de la signature (nom, poste, organisation, téléphone).
    """
    lines = _normalize_body(corps_brut).split("\n")
    official = signature.formule_politesse.strip().rstrip(",.!").lower()
    identity = {v.strip().lower() for v in (signature.nom_complet, signature.poste, signature.organisation,
                                             _poste_organisation(signature), signature.telephone or "")
                if v and v.strip()}

    def is_sign_off(line):
        bare = line.strip().rstrip(",.!").strip()
        return bool(bare) and (bare.lower() == official or _SIGN_OFF_RE.match(bare)
                               and len(bare) <= 40)

    cut = None
    for i in range(len(lines) - 1, -1, -1):
        tail = [l for l in lines[i + 1:] if l.strip()]
        if len(tail) > _MAX_SIGNATURE_LINES:
            break
        if is_sign_off(lines[i]):
            cut = i
            break
    if cut is not None:
        # Formules empilées (« Bien cordialement » au-dessus d'un séparateur « ____ ») : tout retirer.
        prev = cut - 1
        while prev >= 0 and (not lines[prev].strip() or is_sign_off(lines[prev])):
            if lines[prev].strip():
                cut = prev
            prev -= 1
    if cut is None:
        cut = len(lines)
        while cut > 0 and (lines[cut - 1].strip().lower() in identity or not lines[cut - 1].strip()):
            cut -= 1

    kept = "\n".join(lines[:cut]).strip()
    removed = "\n".join(lines[cut:]).strip()
    return kept, removed


# --------------------------------------------------------------------------- #
# Rendu
# --------------------------------------------------------------------------- #

def _e(value):
    return escape(str(value), quote=True)


def _poste_organisation(signature):
    """« Lead Data AI at G2S » + « Groupe Social et Sociétal » -> une seule ligne."""
    return " ".join(p for p in (signature.poste.strip(), signature.organisation.strip()) if p)


def render_text(signature):
    """Signature texte, disposition fixe (même ordre que le HTML)."""
    org_url = _safe_url(signature.organisation_url)
    line = _poste_organisation(signature) + (f" ({org_url})" if org_url else "")
    lines = [_formule(signature), TEXT_SEPARATOR, "", signature.nom_complet, line]
    if signature.telephone:
        lines.append(signature.telephone)
    if agenda := _safe_url(signature.lien_agenda):
        lines.append(f"Prendre rendez-vous : {agenda}")
    return "\n".join(lines)


def _row(td_style, content):
    return f'<tr><td style="{td_style}">{content}</td></tr>'


def _organisation_html(signature):
    """Nom de l'organisation (lien souligné), avec la mise en forme de chaque segment."""
    accent = _accent(signature)
    org_url = _safe_url(signature.organisation_url)
    base_color = LINK_COLOR if org_url else TEXT_COLOR
    spans = []
    for seg in _segments(signature):
        couleur = seg.get("couleur")
        couleur = accent if couleur == "accent" else couleur if _COLOR_RE.match(couleur or "") else base_color
        poids = "bold" if seg.get("gras") else "normal"
        spans.append(f'<span style="color:{couleur};font-weight:{poids};">{_e(seg.get("texte", ""))}</span>')
    if not org_url:
        return "".join(spans)
    return (f'<a href="{_e(org_url)}" style="font-family:{FONT};font-size:{FONT_SIZE};line-height:{LINE_HEIGHT};'
            f'color:{LINK_COLOR};text-decoration:underline;">{"".join(spans)}</a>')


def render_html(signature):
    """Zone signature verrouillée : une ligne de tableau par bloc, ordre immuable."""
    link = (f"font-family:{FONT};font-size:{FONT_SIZE};line-height:{LINE_HEIGHT};color:{LINK_COLOR};"
            f"text-decoration:underline;")
    separator = (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
                 f'width="{SEPARATOR_WIDTH}" style="width:{SEPARATOR_WIDTH}px;border-collapse:collapse;'
                 f'margin:0;padding:0;"><tr><td style="{STYLE_TD_SEPARATOR}">&nbsp;</td></tr></table>')
    poste = _e(signature.poste.strip())
    org = _organisation_html(signature)
    rows = [
        _row(STYLE_TD_FORMULE, _e(_formule(signature))),
        _row(STYLE_TD, separator),
        _row(STYLE_TD_NAME, f'<strong style="font-family:{FONT};font-size:{FONT_SIZE};line-height:{LINE_HEIGHT};'
                            f'color:{TEXT_COLOR};font-weight:bold;">{_e(signature.nom_complet)}</strong>'),
        _row(STYLE_TD_SIG, f"{poste} {org}" if poste else org),
    ]
    if signature.telephone:
        rows.append(_row(STYLE_TD_SIG, _e(signature.telephone)))
    if agenda := _safe_url(signature.lien_agenda):
        rows.append(_row(STYLE_TD_SIG, f'<a href="{_e(agenda)}" style="{link}">Prendre rendez-vous</a>'))
    if signature.logo_url:
        w, h = int(signature.logo_width), int(_logo_height(signature))
        rows.append(_row(STYLE_TD_LOGO,
            f'<img src="{_e(signature.logo_url)}" alt="{_e(signature.logo_alt)}" width="{w}" height="{h}" '
            f'style="display:block;width:{w}px;height:{h}px;max-width:{w}px;border:0;outline:none;'
            f'text-decoration:none;margin:0;padding:0;font-family:{FONT};font-size:12px;'
            f'line-height:16px;color:{MUTED_COLOR};" />'))
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
            f'style="{STYLE_TABLE}">{"".join(rows)}</table>')


def render(signature):
    return {"texte_signature": render_text(signature), "html_signature": render_html(signature),
            "avertissements": check(signature)}


def body_to_html(corps):
    """Texte brut -> paragraphes <p> identiques (ligne vide = paragraphe, retour = <br />)."""
    paragraphs = [p for p in _normalize_body(corps).split("\n\n") if p.strip()]
    return "".join(f'<p style="{STYLE_P}">{"<br />".join(_e(l) for l in p.split(chr(10)))}</p>'
                   for p in paragraphs)


def assemble(corps_brut, signature):
    """Email complet au gabarit figé.

    Renvoie (corps_nettoyé, corps_texte, corps_html, signature_retirée).
    """
    corps, removed = strip_signature(corps_brut, signature)
    corps_texte = f"{corps}\n\n{render_text(signature)}" if corps else render_text(signature)
    corps_html = (
        f'<table role="presentation" width="{MAX_WIDTH}" cellpadding="0" cellspacing="0" border="0" '
        f'style="{STYLE_TABLE}">'
        f'<!-- zone:corps --><tr><td style="{STYLE_TD}">{body_to_html(corps)}</td></tr>'
        f'<!-- zone:signature --><tr><td style="{STYLE_TD}">{render_html(signature)}</td></tr>'
        f'</table>')
    return corps, corps_texte, corps_html, removed
