"""Comparing two Object Cases Worlds: every object, field by field, plus the computed values the domain
names. Used by the determinism check (domain/history.py → replay_actions,
tests/test_determinism.py): does the World the actions rebuild hold exactly what the World
built from the stored facts holds?"""
from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from object_cases.entity import Entity
from object_cases.runtime import World


@dataclass
class Divergence:
    step: int
    table: str
    id: int | None
    field: str
    old: Any
    new: Any
    note: str = ""

    def __str__(self) -> str:
        return f"step {self.step}: {self.table} {self.id}.{self.field}: old={self.old!r} new={self.new!r}{' (' + self.note + ')' if self.note else ''}"


def plain(value: Any) -> Any:
    """A value in the shape the old store keeps it: enums as values, dates as ISO text,
    entities as ids, floats that are whole as ints."""
    if isinstance(value, Entity):
        return value.id
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def compare(expected: World, actual: World, rules, step: int = 0, tables: set[str] | None = None) -> list[Divergence]:
    """Every object of ``expected`` against ``actual``: present in both, every stored field
    alike (but what ``rules.ignore`` leaves out), and the computed values ``rules.derived``
    names. ``rules`` is the domain's history Rules (tables, ignore, derived). ``tables``:
    compare only these (all when none)."""
    out: list[Divergence] = []
    for table, cls in rules.tables.items():
        if table in rules.skip or table in rules.given or (tables is not None and table not in tables):
            continue
        ignore = set(rules.ignore.get(table, ())) | {"id"}
        for old in expected.all(cls):
            if not actual.has(cls, old.id):
                out.append(Divergence(step, table, old.id, "*", "present", "missing"))
                continue
            new = actual.get(cls, old.id)
            for key in cls.__object_cases__.stored:
                if key not in ignore and plain(getattr(old, key)) != plain(getattr(new, key)):
                    out.append(Divergence(step, table, old.id, key, plain(getattr(old, key)), plain(getattr(new, key))))
            for name in rules.derived.get(table, ()):
                values = []
                for obj in (old, new):
                    try:
                        values.append(plain(_value(obj, name)))
                    except Exception as e:
                        values.append(f"error: {e}")
                if values[0] != values[1]:
                    out.append(Divergence(step, table, old.id, name, values[0], values[1], "computed"))
        for obj in actual.all(cls):
            if not expected.has(cls, obj.id):
                out.append(Divergence(step, table, obj.id, "*", "missing", "present"))
    return out


def _value(obj: Any, name: str) -> Any:
    value = getattr(obj, name)
    return value() if callable(value) else value
