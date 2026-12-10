"""
Point d'entrée unique de l'application.

    python main.py --help
    python main.py news "intelligence artificielle" --limit 5
    python main.py hunter-domain stripe.com -o contacts.csv
    python main.py prospect stripe.com --company Stripe -o fiche.json

Utilisable aussi depuis du code :
    from main import run
    articles = run("news", query="Stripe", limit=3)
"""

import argparse
import csv
import json
import sys

from core.registry import COMMANDS
from core.http import APIError
import modules

modules.load_all()  # enregistre toutes les commandes trouvées dans modules/


def run(name, **kwargs):
    """Exécute une commande par son nom (usage programmatique)."""
    if name not in COMMANDS:
        raise KeyError(f"Commande inconnue : {name}. Disponibles : {', '.join(COMMANDS)}")
    return COMMANDS[name]["func"](**kwargs)


def output(rows, path=None):
    """Affichage ou export centralisé : console, .json ou .csv."""
    if not path:
        for row in rows:
            print(" | ".join(f"{k}: {v}" for k, v in row.items() if v is not None))
        print(f"\n{len(rows)} résultat(s)")
    elif path.endswith(".csv"):
        fields = list(dict.fromkeys(k for r in rows for k in r))
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        print(f"{len(rows)} ligne(s) enregistrée(s) dans {path}")
    else:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
        print(f"{len(rows)} élément(s) enregistré(s) dans {path}")


def build_parser():
    parser = argparse.ArgumentParser(description="Outil de veille et de prospection")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, cmd in sorted(COMMANDS.items()):
        p = sub.add_parser(name, help=cmd["help"])
        for flags, kwargs in cmd["args"]:
            p.add_argument(*flags, **kwargs)
        p.add_argument("-o", "--output", help="Fichier de sortie (.json ou .csv)")
    return parser


def main(argv=None):
    args = vars(build_parser().parse_args(argv))
    name, out = args.pop("command"), args.pop("output")
    try:
        output(run(name, **args), out)
    except (APIError, KeyError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
