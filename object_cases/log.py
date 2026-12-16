"""The runtime log: every input a World received, in order, with its outcome. It is what
persistence of inputs looks like (replaying the log from an empty World rebuilds the state),
and it is also an example in waiting: the Studio loads a log as a transcript, and the lines
read as ``given(...)`` / ``when(...)`` steps.

An entry records who did what to which object with which values, and whether it was done or
refused (with the message). System-level stores and changes (a given) are entries too, with
no actor, so a log replays from nothing; ``World.replay`` can also start from a world that
already holds them and skip them."""
from __future__ import annotations

import enum
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from object_cases.errors import ObjectCasesError


@dataclass
class LogEntry:
    op: str                                   # add | update | create | edit | archive | an action
    target: dict                              # {"type": "Order", "id": 10}
    actor: dict | None = None                 # {"type": "User", "id": 201}, None for a system-level step
    fields: dict[str, Any] = field(default_factory=dict)   # the values given, JSON-shaped
    outcome: str = "ok"                       # "ok" or the refusal message
    at: str = ""                              # ISO time

    @property
    def refused(self) -> bool:
        return self.outcome != "ok"

    def to_json(self) -> str:
        return json.dumps({"at": self.at, "op": self.op, "actor": self.actor, "target": self.target,
                           "fields": self.fields, "outcome": self.outcome}, ensure_ascii=False)

    @classmethod
    def from_json(cls, line: str) -> "LogEntry":
        d = json.loads(line)
        return cls(d["op"], d["target"], d.get("actor"), d.get("fields", {}), d.get("outcome", "ok"), d.get("at", ""))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_value(value: Any) -> Any:
    """A value as the log stores it: a reference as ``{"ref", "id"}``, an enum as its value,
    a date as ISO text."""
    from object_cases.entity import Entity
    if isinstance(value, Entity):
        return {"ref": type(value).__name__, "id": value.id}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [log_value(v) for v in value]
    return value


def entity_value(value: Any, classes: dict[str, type]) -> Any:
    """The inverse of ``log_value`` for references; other values are coerced by the entity."""
    if isinstance(value, dict) and "ref" in value:
        try:
            return classes[value["ref"]](value["id"])
        except KeyError:
            raise ObjectCasesError(f"the log refers to a {value['ref']}, which the program does not define") from None
    if isinstance(value, list):   # log_value writes a list of references as a list
        return [entity_value(v, classes) for v in value]
    return value


def stored_fields(obj) -> dict[str, Any]:
    """The values an object carries that differ from its defaults, references under their
    own name: what ``add`` must record to recreate it."""
    import dataclasses
    cls = type(obj)
    out: dict[str, Any] = {}
    for f in dataclasses.fields(cls):
        if f.name == "id":
            continue
        value = getattr(obj, f.name)
        default = f.default if f.default_factory is dataclasses.MISSING else f.default_factory()
        if value == default:
            continue
        ref = f.metadata.get("ref")
        if ref:
            target = cls.__object_cases__.refs[ref].target.__name__
            out[ref] = {"ref": target, "id": value}
        else:
            out[f.name] = log_value(value)
    return out


def write(entries: list[LogEntry], path: Path) -> None:
    Path(path).write_text("".join(e.to_json() + "\n" for e in entries))


def read(path: Path) -> list[LogEntry]:
    return [LogEntry.from_json(line) for line in Path(path).read_text().splitlines() if line.strip()]


def as_step(entry: LogEntry, classes: dict[str, type]):
    """An entry as the object literal or operation an example would write for it."""
    from object_cases.entity import Operation
    cls = classes.get(entry.target["type"])
    if cls is None:
        raise ObjectCasesError(f"the log names a {entry.target['type']}, which the program does not define")
    fields = {k: entity_value(v, classes) for k, v in entry.fields.items()}
    if entry.actor is None:
        return cls(entry.target["id"], **fields)
    actor = classes[entry.actor["type"]](entry.actor["id"])
    if entry.op in ("create", "edit"):
        return Operation(actor, entry.op, cls(entry.target["id"], **fields), {})
    if entry.op in ("archive", "delete"):
        return Operation(actor, entry.op, cls(entry.target["id"]), {})
    return Operation(actor, entry.op, cls(entry.target["id"]), fields)


def as_example(entries: list[LogEntry], classes: dict[str, type]) -> list[str]:
    """The log as example lines: ``given(...)`` for the system-level steps, ``when(...)`` for
    each input, and the output a refused one produced."""
    from object_cases.examples import render
    out = []
    for e in entries:
        step = as_step(e, classes)
        if e.actor is None:
            out.append(f"given({render(step)})")
        else:
            out.append(f"when({render(step)})")
            if e.refused:
                out.append(f"then({e.actor['type']}({e.actor['id']}).output({json.dumps(e.outcome, ensure_ascii=False)}))")
    return out
