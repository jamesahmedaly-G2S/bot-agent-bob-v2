"""Envoi des nouveautés. Secrets lus dans les variables d'environnement (ou un fichier .env)."""
from __future__ import annotations

import json
import logging
import os

import requests

from ..models import Article
from .formatters import to_agent_context, to_markdown

log = logging.getLogger("veille")
NOTIFIERS = {}


def notifier(name):
    def deco(fn):
        NOTIFIERS[name] = fn
        return fn

    return deco


def _chunks(text: str, size: int) -> list[str]:
    parts, buf = [], ""
    for line in text.splitlines(keepends=True):
        if len(buf) + len(line) > size and buf:
            parts.append(buf)
            buf = ""
        buf += line
    return parts + ([buf] if buf else [])


@notifier("stdout")
def notify_stdout(by_topic, names):
    print(to_agent_context(by_topic, max_chars=100_000, names=names))


@notifier("telegram")
def notify_telegram(by_topic, names):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    for part in _chunks(to_agent_context(by_topic, max_chars=100_000, names=names), 3900):
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": part, "disable_web_page_preview": True},
            timeout=20,
        ).raise_for_status()


@notifier("discord")
def notify_discord(by_topic, names):
    url = os.environ["DISCORD_WEBHOOK_URL"]
    for part in _chunks(to_markdown(by_topic, names=names), 1900):
        requests.post(url, json={"content": part}, timeout=20).raise_for_status()


@notifier("webhook")
def notify_webhook(by_topic, names):
    """POST JSON générique : n8n, Make, ton propre agent, une API FastAPI…"""
    url = os.environ["WEBHOOK_URL"]
    payload = {
        "context": to_agent_context(by_topic, names=names),
        "articles": {t: [a.to_dict() for a in arts] for t, arts in by_topic.items()},
    }
    requests.post(url, data=json.dumps(payload, ensure_ascii=False).encode(), timeout=30,
                  headers={"Content-Type": "application/json"}).raise_for_status()


def dispatch(channels: list[str], by_topic: dict[str, list[Article]], names: dict) -> None:
    if not any(by_topic.values()):
        log.info("Rien de nouveau, aucune notification.")
        return
    for ch in channels:
        try:
            NOTIFIERS[ch](by_topic, names)
        except KeyError as exc:
            log.error("Canal %s : variable ou canal manquant (%s)", ch, exc)
        except Exception as exc:
            log.error("Canal %s en échec : %s", ch, exc)
