"""Ligne de commande.

  python -m veille run                  # un passage : collecte + notification
  python -m veille run -t ia cyber      # seulement certains sujets
  python -m veille loop --every 30      # boucle toutes les 30 min
  python -m veille digest -t ia --hours 24 --format agent|md|json
  python -m veille topics               # liste des sujets configurés
  python -m veille sources              # liste des connecteurs disponibles
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from pathlib import Path

from .config import load_config
from .outputs import dispatch, to_agent_context, to_json, to_markdown
from .pipeline import run
from .sources import REGISTRY
from .store import Store


def _load_dotenv(path: str = ".env") -> None:
    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main() -> None:
    ap = argparse.ArgumentParser(prog="veille")
    ap.add_argument("-c", "--config", default="config/topics.yaml")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run")
    p_run.add_argument("-t", "--topics", nargs="*")
    p_run.add_argument("--notify", nargs="*", help="remplace settings.notify")

    p_loop = sub.add_parser("loop")
    p_loop.add_argument("-t", "--topics", nargs="*")
    p_loop.add_argument("--every", type=float, default=30, help="minutes")
    p_loop.add_argument("--notify", nargs="*")

    p_dig = sub.add_parser("digest")
    p_dig.add_argument("-t", "--topic")
    p_dig.add_argument("--hours", type=float, default=24)
    p_dig.add_argument("--limit", type=int, default=20)
    p_dig.add_argument("-q", "--query", help="filtre texte")
    p_dig.add_argument("--format", choices=["agent", "md", "json"], default="agent")

    sub.add_parser("topics")
    sub.add_parser("sources")

    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    _load_dotenv()
    cfg = load_config(args.config)
    names = {t.id: t.name for t in cfg.topics}

    if args.cmd == "topics":
        for t in cfg.topics:
            print(f"{t.id:12} {t.name}  | sources={t.sources} | requêtes={t.queries}")
    elif args.cmd == "sources":
        print("\n".join(sorted(REGISTRY)))
    elif args.cmd == "digest":
        store = Store(cfg.settings.get("db_path", "data/veille.db"))
        arts = store.query(args.topic, hours=args.hours, limit=args.limit, text=args.query)
        by_topic: dict = {}
        for a in arts:
            by_topic.setdefault(a.topic_id, []).append(a)
        fmt = {"agent": lambda d: to_agent_context(d, names=names), "md": lambda d: to_markdown(d, names), "json": to_json}
        print(fmt[args.format](by_topic))
    else:
        channels = args.notify if args.notify is not None else cfg.settings.get("notify", ["stdout"])
        while True:
            results = run(cfg, args.topics)
            dispatch(channels, results, names)
            Store(cfg.settings.get("db_path", "data/veille.db")).mark_sent([a for v in results.values() for a in v])
            if args.cmd == "run":
                break
            time.sleep(args.every * 60)
            cfg = load_config(args.config)  # recharge la config : sujets modifiables à chaud


if __name__ == "__main__":
    main()
