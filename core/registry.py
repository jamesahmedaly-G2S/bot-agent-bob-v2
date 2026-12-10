"""
Registre central des commandes.

Chaque module déclare ses fonctions avec @command(...) ; main.py les découvre
automatiquement. Pour ajouter une fonctionnalité, il suffit de créer un fichier
dans modules/ : aucune modification de main.py n'est nécessaire.
"""

COMMANDS = {}


def arg(*flags, **kwargs):
    """Décrit un argument de ligne de commande (même syntaxe qu'argparse)."""
    return flags, kwargs


def command(name, help="", args=()):
    """Décorateur qui enregistre une fonction comme commande."""
    def decorator(func):
        if name in COMMANDS:
            raise ValueError(f"Commande en double : {name}")
        COMMANDS[name] = {"func": func, "help": help, "args": args}
        return func
    return decorator
