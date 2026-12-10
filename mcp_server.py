"""Serveur MCP : ton agent (Claude Desktop, Cursor, LangGraph, n8n...) interroge la veille comme un outil.

Installation : pip install "mcp[cli]"
Lancement    : python mcp_server.py           (transport stdio)

Exemple de config Claude Desktop (claude_desktop_config.json) :
{
  "mcpServers": {
    "veille": {"command": "python", "args": ["/chemin/veille-actu/mcp_server.py"]}
  }
}
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from veille.config import load_config  # noqa: E402
from veille.outputs import to_agent_context  # noqa: E402
from veille.pipeline import run  # noqa: E402
from veille.store import Store  # noqa: E402

mcp = FastMCP("veille-actu")
CONFIG = os.environ.get("VEILLE_CONFIG", "config/topics.yaml")


def _store_and_names():
    cfg = load_config(CONFIG)
    return cfg, Store(cfg.settings.get("db_path", "data/veille.db")), {t.id: t.name for t in cfg.topics}


@mcp.tool()
def list_topics() -> str:
    """Liste les sujets suivis (id, nom, requêtes)."""
    cfg, _, _ = _store_and_names()
    return "\n".join(f"- {t.id} : {t.name} (requêtes : {', '.join(t.queries)})" for t in cfg.topics)


@mcp.tool()
def get_news(topic: str = "", hours: float = 24, limit: int = 15) -> str:
    """Actualités récentes déjà collectées, triées par pertinence.

    topic : id du sujet (vide = tous). hours : fenêtre de temps. limit : nombre max d'articles.
    """
    _, store, names = _store_and_names()
    by_topic: dict = {}
    for a in store.query(topic or None, hours=hours, limit=limit):
        by_topic.setdefault(a.topic_id, []).append(a)
    return to_agent_context(by_topic, names=names)


@mcp.tool()
def search_news(text: str, hours: float = 72, limit: int = 15) -> str:
    """Recherche plein texte dans les titres et résumés collectés."""
    _, store, names = _store_and_names()
    by_topic: dict = {}
    for a in store.query(None, hours=hours, limit=limit, text=text):
        by_topic.setdefault(a.topic_id, []).append(a)
    return to_agent_context(by_topic, names=names)


@mcp.tool()
def refresh(topic: str = "") -> str:
    """Lance une collecte immédiate (peut prendre 10 à 60 s) et renvoie les nouveautés."""
    cfg, _, names = _store_and_names()
    results = run(cfg, [topic] if topic else None)
    return to_agent_context(results, names=names)


if __name__ == "__main__":
    mcp.run()
