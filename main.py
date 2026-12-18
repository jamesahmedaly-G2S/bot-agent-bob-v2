"""
Point d'entrée en ligne de commande.

    python main.py --help
    python main.py news "intelligence artificielle" --limit 5
    python main.py hunter-domain stripe.com -o contacts.csv
    python main.py prospect stripe.com --company Stripe -o fiche.json

Utilisable aussi depuis du code :
    from core.registry import load, run
    load()
    articles = run("news", query="Stripe", limit=3)

Les sous-commandes sont générées à partir des signatures des fonctions
@command (voir core/registry.py) : rien à modifier ici pour un nouveau module.
"""

import argparse
import csv
import inspect
import json
import sys
import types
import typing

from core.errors import ToolError
from core.registry import COMMANDS, load, run


def output(result, path=None):
    """Affichage ou export centralisé : console, .json ou .csv.

    Accepte une liste de lignes (list[dict]) ou un objet unique (dict).
    """
    if not isinstance(result, (dict, list)):  # valeur simple (ex. : true / false)
        text = json.dumps(result, ensure_ascii=False)
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        print(text)
        return
    rows = [result] if isinstance(result, dict) else result
    if path and not path.endswith(".csv"):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"{len(rows)} élément(s) enregistré(s) dans {path}")
        return
    # Console et CSV : les valeurs imbriquées (listes, objets) sont mises à plat en JSON.
    rows = [{k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
             for k, v in r.items()} for r in rows]
    if not path:
        for row in rows:
            print(" | ".join(f"{k}: {v}" for k, v in row.items() if v is not None))
        print(f"\n{len(rows)} résultat(s)")
    else:
        fields = list(dict.fromkeys(k for r in rows for k in r))
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        print(f"{len(rows)} ligne(s) enregistrée(s) dans {path}")


def _param_info(hint):
    """Annotated[int | None, Field(description=...)] -> (int, "description")."""
    description = None
    if typing.get_origin(hint) is typing.Annotated:
        hint, *meta = typing.get_args(hint)
        description = next((getattr(m, "description", None) for m in meta
                            if getattr(m, "description", None)), None)
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        hint = next(a for a in typing.get_args(hint) if a is not type(None))
    return hint, description


def _json_object(value):
    """Argument CLI de type objet, écrit en JSON : '{"telephone": null}'."""
    try:
        parsed = json.loads(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"JSON invalide : {e}")
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("un objet JSON est attendu, ex. '{\"telephone\": null}'")
    return parsed


def _argparse_kwargs(hint, description):
    """Convertit un type Python en options argparse (list[str] -> nargs="+")."""
    if hint is dict or typing.get_origin(hint) is dict:
        return {"type": _json_object, "metavar": "JSON", "help": description}
    if typing.get_origin(hint) is list:
        return {"type": typing.get_args(hint)[0], "nargs": "+", "help": description}
    if hint is bool:
        return {"action": "store_true", "help": description}
    return {"type": hint, "help": description}


def _add_arguments(parser, cmd):
    hints = typing.get_type_hints(cmd.func, include_extras=True)
    for name, param in inspect.signature(cmd.func).parameters.items():
        kwargs = _argparse_kwargs(*_param_info(hints.get(name, str)))
        if param.default is inspect.Parameter.empty:
            parser.add_argument(name, **kwargs)
        elif name in cmd.cli_positional:
            # Facultatif mais positionnel (ex. `news` ou `news Stripe`).
            parser.add_argument(name, nargs="?", default=param.default, **kwargs)
        else:
            parser.add_argument(f"--{name.replace('_', '-')}", dest=name,
                                default=param.default, **kwargs)


def build_parser():
    parser = argparse.ArgumentParser(description="Outil de veille et de prospection")
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in sorted(COMMANDS.values(), key=lambda c: c.name):
        summary = cmd.description.splitlines()[0]
        p = sub.add_parser(cmd.cli_name, help=summary, description=cmd.description,
                           formatter_class=argparse.RawDescriptionHelpFormatter)
        p.set_defaults(_name=cmd.name)
        _add_arguments(p, cmd)
        p.add_argument("-o", "--output", help="Fichier de sortie (.json ou .csv)")
    return parser


def main(argv=None):
    load()
    args = vars(build_parser().parse_args(argv))
    args.pop("command")
    name, out = args.pop("_name"), args.pop("output")
    try:
        output(run(name, **args), out)
    except (ToolError, KeyError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
