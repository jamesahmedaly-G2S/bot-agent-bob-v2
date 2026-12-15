# agent-bob-v2

Outil de veille et de prospection : actualités d'entreprises (Google News) et
recherche d'emails professionnels (Hunter.io). Utilisable en **ligne de commande**
et comme **serveur MCP** (pour Claude Desktop, Claude Code ou tout client MCP).

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install requests pydantic dnspython "mcp>=2.3,<3"
copy .env.example .env   # puis renseigner HUNTER_API_KEY
```

(ou simplement `uv sync` : les dépendances sont déclarées dans `pyproject.toml`)

## Ligne de commande

```powershell
python main.py --help
python main.py news                                   # titres à la une
python main.py news "intelligence artificielle" --limit 5 --since 24h
python main.py news Stripe --include-links            # avec les liens (longs)
python main.py hunter-credits                         # solde Hunter (gratuit)
python main.py hunter-domain stripe.com -o contacts.csv
python main.py prospect stripe.com --company Stripe -o fiche.json
python main.py email-check jean.dupont@acme.fr marie.martin@acme.fr
python main.py email-check contact@acme.fr --first-name Jean --last-name Dupont
```

`email-check` vérifie les adresses par un test SMTP sans envoi (port 25 sortant
requis). Si une adresse n'existe pas, les variantes (prenom.nom, pnom, nom.prenom...)
sont testées. Les messageries grand public (Gmail, Outlook, Yahoo...) ne sont pas
testées : statut `webmail` immédiat. Délai par serveur réglable (`SMTP_TIMEOUT`, 8 s).

`hunter-verify` renvoie le détail de la vérification (SMTP, MX, webmail, jetable,
sources...) et garde le résultat 30 jours en cache (`data/cache.sqlite`) : une
adresse déjà vérifiée ne coûte pas de crédit.

### Modèles d'emails

```powershell
python main.py lister-templates --categorie prospection --langue fr
python main.py get-template relance_1_fr
python main.py verifier-variables-email "Bonjour {{prenom}}"
```

Parcours de l'IA : `lister_templates` (métadonnées seulement) → `get_template` (sujet
et corps avec des `{{variables}}`) → rédaction → `verifier_variables_email` (vérifie
qu'il ne reste aucune `{{variable}}`).

Les modèles sont dans `templates/email_templates.json` (champs : `code`, `titre`,
`categorie`, `langue`, `secteur`, `ton`, `sujet`, `corps`, `variables`, `actif`).
Variables : `{{nom_variable}}` en minuscules, sans accents. Le test
`test_jeu_de_donnees_coherent` vérifie que les variables déclarées correspondent au texte.

Backend interchangeable (`core/template_store.py`) via `TEMPLATES_BACKEND=json|sqlite`.
Pour passer en SQLite à partir du JSON :

```powershell
python -c "from core.template_store import *; SQLiteTemplateStore().save(JsonTemplateStore().all())"
```

Pour MySQL / PostgreSQL : écrire une classe avec une méthode `all()` et l'ajouter à `get_store()`.

### Signatures email

```powershell
python main.py rendre-signature-email signature_exemple
python main.py rendre-signature-email signature_exemple --overrides '{"telephone": null}'
python main.py assembler-email-complet "Sujet" "Bonjour Jean,`n`nMerci." signature_exemple -o email.json
```

Signatures dans `templates/signatures.json` (champs : `code`, `formule_politesse`,
`nom_complet`, `poste`, `organisation`, `organisation_url`, `telephone`, `lien_agenda`,
`logo_url` en HTTPS, `logo_alt`, `logo_width` (110 par défaut), `logo_height`, `accent_color`,
`organisation_segments`). La formule de politesse est affichée telle quelle, suivie d'une
ligne de séparation ; le poste et l'organisation sont sur la même ligne.
`organisation_segments` met en forme le nom de l'organisation mot par mot :
`[{"texte": "Groupe "}, {"texte": "Social", "gras": true, "couleur": "accent"}, ...]`
(`couleur` : `#RRGGBB` ou `accent`). Leur texte assemblé doit être égal à `organisation`.
Le rendu (`core/signature.py`) est déterministe : texte brut + `<table>` à CSS inline
compatible clients mail, valeurs échappées, liens limités à http(s).

`assembler_email_complet(sujet, corps_brut, signature_code)` impose seul la mise en
page : l'IA ne fournit que le sujet et le corps en texte simple. Gabarit HTML figé
(`<table>` de 600 px max, styles inline sur chaque `<td>` et `<img>`), dans un ordre
immuable : corps (paragraphes `<p>` identiques), puis formule de politesse, identité,
téléphone (si renseigné), logo (`width` et `height` fixes). Une signature déjà écrite
par l'IA à la fin du corps est retirée (`signature_retiree`). Renvoie aussi
`variables_restantes` et `pret_pour_envoi`. Parcours complet de l'IA :
`lister_templates` → `get_template` → rédaction → `assembler_email_complet`.

## Tests

```powershell
python -m pip install pytest
python -m pytest
```

### Statuts d'email (communs à tous les outils, `core/email_status.py`)

| Statut | Signification |
|---|---|
| `valide` | la boîte existe |
| `invalide` | la boîte n'existe pas, ou syntaxe / domaine invalide |
| `accept_all` | le domaine accepte toutes les adresses : impossible de confirmer |
| `webmail` | messagerie grand public, non vérifiable par SMTP |
| `jetable` | adresse temporaire (Hunter uniquement) |
| `inconnu` | pas de réponse exploitable (blocage, délai dépassé...) |
| `aucun` | aucune variante valide trouvée (`email_check`) |

## Serveur MCP

```powershell
python mcp_server.py   # transport stdio
```

Exemple de configuration (Claude Desktop, `claude_desktop_config.json`) :

```json
{
  "mcpServers": {
    "agent-bob": {
      "command": "C:\\chemin\\vers\\agent-bob-v2\\.venv\\Scripts\\python.exe",
      "args": ["C:\\chemin\\vers\\agent-bob-v2\\mcp_server.py"]
    }
  }
}
```

Avec Claude Code : `claude mcp add agent-bob -- <chemin python du .venv> <chemin>\mcp_server.py`

Le `.env` est lu à la racine du projet, quel que soit le dossier de lancement.

## Architecture

```
core/
  config.py     réglages et clés (.env)
  http.py       client HTTP partagé (timeout, nouvelles tentatives)
  registry.py   décorateur @command, chargement des modules
modules/        une fonctionnalité par fichier, découverte automatique
main.py         CLI générée depuis le registre
mcp_server.py   serveur MCP généré depuis le registre
```

## Ajouter une fonctionnalité

Créer un fichier dans `modules/`. La signature est la source unique : elle génère
à la fois la sous-commande CLI et l'outil MCP.

```python
from typing import Annotated
from pydantic import Field
from core.registry import command

@command("mon_outil", read_only=True, cost="gratuit")
def mon_outil(
    query: Annotated[str, Field(description="Ce que l'IA doit fournir")],
    limit: Annotated[int, Field(ge=1, le=100)] = 10,
) -> list[dict]:
    """Phrase qui dit ce que fait l'outil (première ligne = aide CLI).

    Quand l'utiliser, ce qu'il renvoie, ses limites. C'est ce texte que l'IA lit
    pour choisir l'outil : il doit être précis.
    """
    return [...]
```

Règles :
- nom en `snake_case` (la CLI l'affiche avec des tirets : `mon-outil`) ;
- docstring obligatoire ;
- **jamais de `print()`** dans un module (cela casse le protocole MCP en stdio) :
  utiliser `logging` ;
- renvoyer des données (`list[dict]`), lever `APIError` en cas d'échec.
