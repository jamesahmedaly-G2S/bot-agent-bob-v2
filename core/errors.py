"""Erreurs métier communes.

Toute erreur prévue d'un outil hérite de ToolError : la CLI l'affiche proprement
et le serveur MCP la renvoie à l'IA comme résultat en erreur (isError).
"""


class ToolError(Exception):
    """Erreur attendue, avec un message destiné à l'utilisateur ou à l'IA."""
