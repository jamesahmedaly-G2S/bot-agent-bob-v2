# Veille d'actu modulaire et gratuite → agent IA

Collecte l'actualité sur des sujets définis dans **un seul fichier YAML**, élimine le bruit et les doublons, classe par pertinence, puis la pousse vers un bot (Telegram/Discord), un webhook ou directement un agent IA via **MCP**. Aucune clé API payante.

```
 Sources (plugins)        Traitement                      Sorties
 ─────────────────        ──────────────────────────      ─────────────────────────
 Google News RSS  ┐       filtre (exclude/must_any)       stdout / Telegram / Discord
 GDELT            ├──►    score (mots-clés × fraîcheur) ─► webhook JSON (n8n, ton agent)
 Hacker News      │       regroupement "même info"        data/latest.json
 Flux RSS libres  ┘       dédup historique (SQLite)       serveur MCP (get_news, search…)
```

## Démarrage

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python -m veille topics           # vérifier la config
python -m veille -v run           # un passage, affiche les nouveautés
python -m veille digest -t ia --hours 24 --format md
```

## Changer de sujets

Édite `config/topics.yaml`, rien d'autre. Exemple :

```yaml
  - id: energie
    name: Transition énergétique
    queries: ["nucléaire SMR", "hydrogène vert", "prix électricité"]
    sources: [google_news, gdelt]
    boost: {EDF: 1.5, SMR: 2}
    exclude: [promo]
```

En mode `loop`, la config est rechargée à chaque tour : pas besoin de redémarrer.

**Écrire de bonnes requêtes Google News :** `"expression exacte"`, `A OR B`, `-motexclu`, `site:lemonde.fr`.

## Brancher sur un agent IA

| Besoin | Méthode |
|---|---|
| L'agent interroge la veille à la demande | `python mcp_server.py` (outils `list_topics`, `get_news`, `search_news`, `refresh`). `pip install "mcp[cli]"` |
| Pousser vers un workflow (n8n, Make, FastAPI…) | `notify: [webhook]` + `WEBHOOK_URL` → reçoit `{context, articles}` |
| Injecter dans un prompt | `python -m veille digest --format agent` ou `veille.outputs.to_agent_context()` : texte compact, économe en tokens |
| Lecture fichier | `data/latest.json` (dernier lot de nouveautés) |
| Bot de chat | `notify: [telegram]` ou `[discord]`, secrets dans `.env` (voir `.env.example`) |

En Python :

```python
from veille import load_config, run
from veille.outputs import to_agent_context
cfg = load_config()
nouveautes = run(cfg, ["ia"])
prompt = f"Voici l'actu du jour, fais-moi une synthèse :\n{to_agent_context(nouveautes)}"
```

## Ajouter une source

Un fichier dans `veille/sources/`, puis l'importer dans `veille/sources/__init__.py` :

```python
from .base import Source, register
from ..models import Article

@register("ma_source")
class MaSource(Source):
    def fetch(self, topic):
        data = self.http_get("https://api.exemple.com", {"q": topic.queries[0]}).json()
        return [Article(title=x["title"], url=x["url"], source=self.name, topic_id=topic.id) for x in data]
```

Idées gratuites : Reddit (`/r/xxx/.rss`), YouTube (`https://www.youtube.com/feeds/videos.xml?channel_id=…`), arXiv (`http://export.arxiv.org/api/query`), Bluesky (API publique), Mastodon (`/tags/xxx.rss`), flux RSS de n'importe quel site, et RSSHub pour les sites qui n'en ont pas.

## Faire tourner gratuitement

- **Ton PC / un Raspberry Pi** : `python -m veille loop --every 30`, ou une crontab `*/30 * * * * cd /chemin && .venv/bin/python -m veille run`
- **GitHub Actions** (gratuit) : voir `.github/workflows/veille.yml` (secrets Telegram dans les settings du repo)
- **Oracle Cloud Free Tier / VPS** : même chose avec systemd ou cron

## Pistes d'amélioration

- **Résumé par LLM local gratuit** : passer `to_agent_context()` à Ollama (`llama3`, `mistral`) pour un briefing rédigé.
- **Pertinence sémantique** : remplacer les mots-clés par des embeddings (`sentence-transformers`, modèle `paraphrase-multilingual-MiniLM-L12-v2`), avec la similarité à une description du sujet comme score.
- **Dédup plus fine** : même idée avec les embeddings, au lieu du Jaccard sur les titres.
- **Texte intégral** : `trafilatura` pour extraire le contenu des articles retenus avant de les donner à l'agent.

## Limites à connaître

- Google News renvoie des liens de redirection `news.google.com/...` : ils s'ouvrent normalement, mais l'URL d'origine n'est pas directement visible.
- GDELT limite à environ 1 requête toutes les 5 s ; le connecteur fait déjà la pause.
- Ces services sont gratuits et sans garantie ; une source en panne n'arrête pas la veille (simple avertissement dans les logs).

## Tests

```bash
pytest -q
```
