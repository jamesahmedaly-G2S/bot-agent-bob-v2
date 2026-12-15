"""Le serveur MCP doit transmettre à l'IA le message de nos erreurs métier."""

import inspect

import pytest
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError

from core.errors import ToolError
from mcp_server import _expose_errors


def _outil(code: str, limite: int = 3) -> dict:
    """Outil factice."""
    raise ToolError(f"Code {code!r} introuvable")


def test_erreur_metier_convertie_en_erreur_mcp_avec_son_message():
    with pytest.raises(MCPToolError, match="Code 'x' introuvable"):
        _expose_errors(_outil)("x")


def test_signature_conservee_pour_le_schema_mcp():
    wrapped = _expose_errors(_outil)
    assert inspect.signature(wrapped) == inspect.signature(_outil)
    assert wrapped.__doc__ == _outil.__doc__
