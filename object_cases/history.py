"""History: the stored facts of a host store (one event per changed object: create, update or
delete with the values, the user and the time) as inputs to a Object Cases World. A fact is applied as
a given (``default_input`` with ``system=True``): no rule runs on it. ``apply`` runs one input,
a given or an action read back from a log, and says how it went.

A domain supplies the ``Rules``: its entity classes by table name and how the store's keys map
to its fields."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from object_cases.entity import Entity, Operation, Refused
from object_cases.errors import ObjectCasesError
from object_cases.log import entity_value
from object_cases.runtime import World


@dataclass
class Change:
    """One recorded object change of the old store (app/storage/events.py → Event)."""
    op: str                     # create | update | delete
    table: str
    id: int
    values: dict
    user_id: int | None
    at: str
    seq: int = 0
    system: bool = False        # written outside any request (a seed, a migration): a given, whoever is stamped on it
    domain: bool = False        # its values are in the domain's own shape: the entity's fields, a reference as {"ref", "id"}

    @classmethod
    def from_event(cls, event, seq: int, system: bool = False) -> "Change":
        return cls(event.op, event.entity_type, event.entity_id, dict(event.values), event.user_id, event.occurred_at, seq, system)


@dataclass
class Inferred:
    """An input: a literal (system-level), an operation, or ``("remove", obj)``, with the
    changes it accounts for."""
    step: Any                              # Entity | Operation
    source: list[Change]
    note: str = ""


class Rules:
    """What a domain tells the history about itself. Subclass and fill in."""
    tables: dict[str, type] = {}            # old table name -> entity class
    actor: type | None = None               # the entity whose instances act
    skip: set[str] = set()                  # tables not ported yet (their changes are ignored)
    given: set[str] = set()                 # tables another World owns: their changes are givens, not compared
    ignore: dict[str, set[str]] = {}        # table -> fields the comparison leaves out
    derived: dict[str, list[str]] = {}      # table -> computed values to compare

    def translate(self, table: str, values: dict) -> dict:
        """The old store's keys and values as the entity's fields: a reference under its own
        name as ``{"ref": Type, "id": …}``; everything else as is."""
        return dict(values)

    # ------------------------------------------------------------------ helpers
    def literal(self, change: Change, world: World) -> Entity:
        cls = self.tables[change.table]
        if change.domain:   # the entity's own fields; one it no longer has is dropped
            known = set(cls.__object_cases__.stored) | set(cls.__object_cases__.refs)
            source = {k: v for k, v in change.values.items() if k in known}
        else:
            source = self.translate(change.table, change.values)
        values = {k: entity_value(v, self.names()) for k, v in source.items() if k != "id"}
        if change.system or change.user_id is None:
            # a given: the store stamped whoever wrote it (or nobody) and when, so the literal carries that
            for name in ("created_by_id", "updated_by_id") if change.op == "create" else ("updated_by_id",):
                if name in cls.__object_cases__.stored:
                    values[name] = change.user_id
            for name in ("created_at", "updated_at") if change.op == "create" else ("updated_at",):
                if name in cls.__object_cases__.stored and change.at:
                    values[name] = change.at
        return cls(change.id, **values)

    def names(self) -> dict[str, type]:
        return {cls.__name__: cls for cls in self.tables.values()}

    def user(self, change: Change) -> Entity | None:
        if change.user_id is None or self.actor is None:
            return None
        return self.actor(change.user_id)


def default_input(change: Change, rules: Rules, world: World) -> Inferred:
    user = None if change.system else rules.user(change)
    cls = rules.tables[change.table]
    if change.op == "delete":
        target = cls(change.id)
        step = Operation(user, "delete", target, {}) if user is not None else ("remove", target)
        return Inferred(step, [change])
    lit = rules.literal(change, world)
    if user is None:
        return Inferred(lit, [change])
    if change.op == "create":
        return Inferred(Operation(user, "create", lit, {}), [change])
    if change.values == {"is_archived": True}:
        return Inferred(Operation(user, "archive", cls(change.id), {}), [change])
    return Inferred(Operation(user, "edit", lit, {}), [change])


# ---------------------------------------------------------------------------- replaying

@dataclass
class Outcome:
    inferred: Inferred
    refused: str | None = None
    error: str | None = None
    since: str | None = None    # the refusing rule's date, when it has one


def apply(inferred: Inferred, world: World, actor_type: type | None = None) -> Outcome:
    """Run one inferred input on the world. A refusal is an outcome, not an error: the
    comparison decides whether the old store accepted the same input."""
    from object_cases.examples import Run
    step = inferred.step
    run = Run(actor=actor_type, snapshots=False)   # only the outcome is read: a snapshot per input grew with history × data
    run.world = world
    try:
        if isinstance(step, tuple) and step[0] == "remove":
            obj = world.get(type(step[1]), step[1].id)
            world.remove(obj)
            return Outcome(inferred)
        if isinstance(step, Operation):
            if step.op == "delete":
                actor = world.get(type(step.actor), step.actor.id)
                world.delete(actor, world.get(type(step.target), step.target.id))
                return Outcome(inferred)
            [entry] = run.when(step)
        else:
            [entry] = run.auto(step, "given")
    except (Refused, ObjectCasesError, KeyError, TypeError, ValueError) as e:
        return Outcome(inferred, error=f"{type(e).__name__}: {e}")
    if entry.refused:
        return Outcome(inferred, refused=entry.message, since=entry.since)
    if not entry.ok:
        return Outcome(inferred, error=entry.message)
    return Outcome(inferred)


__all__ = ["Change", "Inferred", "Outcome", "Rules", "apply", "default_input"]
