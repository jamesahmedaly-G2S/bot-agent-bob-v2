"""
Serveur MCP : expose toutes les commandes @command comme outils pour une IA.

    python mcp_server.py              # transport stdio (Claude Desktop, Claude Code...)

Les outils sont générés depuis core/registry.py : rien à modifier ici pour
ajouter un module. Ne jamais écrire sur stdout (print) : en stdio, stdout est
réservé au protocole MCP. Les journaux partent sur stderr via logging.
"""

import functools
import logging
import sys

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError
from mcp.types import ToolAnnotations

from core.errors import ToolError
from core.registry import load


def _expose_errors(func):
    """Convertit nos erreurs métier en ToolError MCP : sans cela, le SDK masque le
    message (« Error executing tool x ») et l'IA ne sait pas quoi corriger."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ToolError as e:
            raise MCPToolError(str(e)) from e
    return wrapper

logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s : %(message)s")

server = MCPServer(
    name="agent-bob",
    instructions=(
        "Outils de veille et de prospection commerciale : actualités d'entreprises "
        "(gratuit) et recherche/vérification d'emails professionnels via Hunter.io "
        "(payant en crédits : voir le coût dans chaque description). "
        "Les emails renvoyés sont des données personnelles : ne les utiliser que pour "
        "le besoin de prospection exprimé par l'utilisateur. "
        "Pour tout email à remettre à l'utilisateur, terminer par generer_brouillon : ne jamais "
        "écrire soi-même la signature, le HTML ou un script d'assemblage."
    ),
)

for cmd in load().values():
    server.add_tool(
        _expose_errors(cmd.func),
        name=cmd.name,
        description=cmd.description,
        annotations=ToolAnnotations(
            read_only_hint=cmd.read_only,
            open_world_hint=True,  # tous les outils appellent des services externes
        ),
    )


if __name__ == "__main__":
    server.run()
