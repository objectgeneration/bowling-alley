"""The domain as Object Cases programs: one package per aggregate, each a ``models.py`` (the
objects, their rules, lifecycles, preconditions and actions) and an ``examples.py`` (the
scenarios, which are the tests). The four apps (docs/apps.md) are views and inputs onto these
objects; no rule lives in an app."""
from __future__ import annotations

import importlib
from types import ModuleType

from object_cases.entity import entities_of

PACKAGES = ["domain.alley", "domain.visits", "domain.scoring"]


def models() -> list[ModuleType]:
    return [importlib.import_module(f"{p}.models") for p in PACKAGES]


def entities() -> list[type]:
    """Every entity of every package, in definition order."""
    return [cls for module in models() for cls in entities_of(module)]


def by_name() -> dict[str, type]:
    return {cls.__name__: cls for cls in entities()}
