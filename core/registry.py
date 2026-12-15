"""
Registre central des commandes (outils).

Chaque module déclare ses fonctions avec @command(...). La signature Python est
la source unique de vérité :
  - les annotations de type (et `Annotated[..., Field(description=...)]`)
    décrivent les paramètres ;
  - la docstring décrit l'outil (c'est ce que lit l'IA pour choisir un outil).

À partir de là, on génère automatiquement :
  - la ligne de commande (main.py, via argparse) ;
  - les outils MCP (mcp_server.py, via FastMCP).

Pour ajouter une fonctionnalité, il suffit de créer un fichier dans modules/ :
aucune modification de main.py ni de mcp_server.py n'est nécessaire.

Règle : les fonctions enregistrées ne doivent jamais utiliser print() (cela
corromprait le protocole MCP en stdio). Utiliser `logging`.
"""

import importlib
import inspect
import pkgutil
from dataclasses import dataclass

COMMANDS = {}


@dataclass(frozen=True)
class Command:
    name: str          # nom de l'outil (snake_case), ex. "hunter_domain"
    func: callable
    description: str   # docstring de la fonction (+ coût éventuel)
    read_only: bool    # True si l'outil ne modifie rien (lecture seule)
    cost: str | None   # coût éventuel (crédits d'API, etc.)
    cli_positional: tuple = ()  # paramètres facultatifs à garder positionnels en CLI

    @property
    def cli_name(self):
        """Nom de la sous-commande CLI : hunter_domain -> hunter-domain."""
        return self.name.replace("_", "-")


def command(name, read_only=True, cost=None, cli_positional=()):
    """Décorateur qui enregistre une fonction comme commande / outil.

    cli_positional : noms de paramètres facultatifs à accepter sans --option en CLI
    (ex. ("query",) pour écrire `news Stripe` comme `news`). Sans effet côté MCP.
    """
    def decorator(func):
        if name in COMMANDS:
            raise ValueError(f"Commande en double : {name}")
        doc = inspect.getdoc(func)
        if not doc:
            raise ValueError(f"La commande {name} doit avoir une docstring (lue par l'IA).")
        description = f"{doc}\n\nCoût : {cost}" if cost else doc
        COMMANDS[name] = Command(name, func, description, read_only, cost, tuple(cli_positional))
        return func
    return decorator


def load():
    """Importe tous les modules de modules/ pour enregistrer leurs commandes."""
    import modules
    for mod in pkgutil.iter_modules(modules.__path__):
        if not mod.name.startswith("_"):
            importlib.import_module(f"modules.{mod.name}")
    return COMMANDS


def run(name, **kwargs):
    """Exécute une commande par son nom (usage programmatique)."""
    if name not in COMMANDS:
        raise KeyError(f"Commande inconnue : {name}. Disponibles : {', '.join(COMMANDS)}")
    return COMMANDS[name].func(**kwargs)
