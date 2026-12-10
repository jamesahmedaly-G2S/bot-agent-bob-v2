"""Découverte automatique : tout fichier .py de ce dossier est importé au démarrage."""

import importlib
import pkgutil


def load_all():
    for mod in pkgutil.iter_modules(__path__):
        if not mod.name.startswith("_"):
            importlib.import_module(f"{__name__}.{mod.name}")
