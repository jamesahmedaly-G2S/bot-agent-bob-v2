"""Importer un module suffit à enregistrer sa source dans REGISTRY."""
from . import gdelt, google_news, hackernews, rss  # noqa: F401
from .base import REGISTRY, Source, build_source, register  # noqa: F401
