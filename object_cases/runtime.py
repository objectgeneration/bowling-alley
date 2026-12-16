"""The World: an id-indexed in-memory store of entities that wires each object's references
(the object under the field's name, from the id under ``<name>_id``) and parts (the children
that refer back) after every change, checks the invariants, applies the preconditions when
an operation is done *by* an actor, and logs every input it received (object_cases/log.py) so the
state can be rebuilt by replaying them. The examples run on it; the host application can
give the same classes to its own storage instead."""
from __future__ import annotations

import contextlib
import functools
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from object_cases.entity import Action, Entity, Guard, Refused
from object_cases.errors import ObjectCasesError
from object_cases.log import LogEntry, as_step, log_value, now, read, stored_fields, write


class ReplayError(ObjectCasesError):
    """A logged input did not do on replay what it did when it was logged."""


def changes(method: Callable) -> Callable:
    """A World method that changes the objects it holds: while it runs they may be set."""
    @functools.wraps(method)
    def changing(self, *args: Any, **kwargs: Any) -> Any:
        with self.changing():
            return method(self, *args, **kwargs)
    return changing


class World:
    def __init__(self) -> None:
        self._objects: dict[tuple[str, int], Entity] = {}
        self._last_ids: dict[str, int] = {}   # the highest id each class has held: an id is never given twice
        self.log: list[LogEntry] = []
        self._in_action = 0          # inside an action, the objects it adds are its effect, not inputs
        self._actors: list[Entity] = []   # who is acting, for the audit fields
        self.clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)   # what time an acting user's change is stamped with
        self._changing = 0           # inside a change, the objects it holds may be set (Entity.__setattr__)

    @contextlib.contextmanager
    def changing(self):
        """While the World changes its objects; outside it they refuse to be set."""
        self._changing += 1
        try:
            yield
        finally:
            self._changing -= 1

    def _hold(self, obj: Entity) -> None:
        object.__setattr__(obj, "_object_cases_world", weakref.ref(self))

    # ------------------------------------------------------------------ reading
    def get(self, cls: type, id: int) -> Any:
        try:
            return self._objects[(cls.__name__, id)]
        except KeyError:
            raise KeyError(f"no {cls.__name__} {id} in this world") from None

    def __getitem__(self, key: tuple[type, int]) -> Any:
        return self.get(*key)

    def has(self, cls: type, id: int) -> bool:
        return (cls.__name__, id) in self._objects

    def all(self, cls: type) -> list[Any]:
        return [o for (name, _), o in self._objects.items() if name == cls.__name__]

    def objects(self) -> list[Entity]:
        return [o for _, o in sorted(self._objects.items(), key=lambda kv: kv[0])]

    # ------------------------------------------------------------------ system-level changes
    @changes
    def add(self, obj: Entity) -> Entity:
        """Store an object and check its invariants; an object without an id gets the one after
        the highest its type has held, removed objects included, as the event store numbers
        them. A refused object is not kept."""
        cls = type(obj)
        if obj.id is None:
            obj.id = max(self._last_ids.get(cls.__name__, 0),
                         max((i for (name, i) in self._objects if name == cls.__name__), default=0)) + 1
        key = (cls.__name__, obj.id)
        if key in self._objects:
            raise KeyError(f"{cls.__name__} {obj.id} already exists in this world")
        self._last_ids[cls.__name__] = max(self._last_ids.get(cls.__name__, 0), obj.id)
        self._stamp(obj, created=True)
        self._objects[key] = obj
        self._hold(obj)
        self._wire()
        try:
            obj.check_invariants()
        except Refused as refusal:
            del self._objects[key]
            self._wire()
            self._log("add", obj, None, stored_fields(obj), str(refusal))
            raise
        self._log("add", obj, None, stored_fields(obj))
        return obj

    @changes
    def update(self, obj: Entity, **changes: Any) -> Entity:
        """Change fields or references on a stored object; the invariants are checked again.
        A change that repeats what is stored is no change: nothing is stamped or logged."""
        changes = {name: value for name, value in changes.items() if self._differs(obj, name, value)}
        if not changes:
            return obj
        for name, value in changes.items():
            obj._assign(name, value)
        self._stamp(obj)
        self._wire()
        try:
            obj.check_invariants()
        except Refused as refusal:
            self._log("update", obj, None, {k: log_value(v) for k, v in changes.items()}, str(refusal))
            raise
        self._log("update", obj, None, {k: log_value(v) for k, v in changes.items()})
        return obj

    @changes
    def remove(self, obj: Entity) -> None:
        del self._objects[(type(obj).__name__, obj.id)]
        self._wire()
        self._log("delete", obj, None, {})

    @changes
    def delete(self, user: Entity, obj: Entity) -> None:
        """Remove an object on behalf of ``user`` (an input, logged as such)."""
        self._actors.append(user)
        self._in_action += 1
        try:
            del self._objects[(type(obj).__name__, obj.id)]
            self._wire()
        finally:
            self._in_action -= 1
            self._actors.pop()
        self._log("delete", obj, user, {})

    @staticmethod
    def _differs(obj: Entity, name: str, value: Any) -> bool:
        current = getattr(obj, name, None)
        if isinstance(value, Entity) or isinstance(current, Entity):
            return (current.id if isinstance(current, Entity) else current) != (value.id if isinstance(value, Entity) else value)
        if name in type(obj).__object_cases__.stored:
            value = type(obj)._coerce(name, value)
        return current != value

    @changes
    def _stamp(self, obj: Entity, created: bool = False) -> None:
        """The audit fields an acting user leaves: who created, who last changed, and when
        (by the world's clock), where the entity has them."""
        actor = self._actors[-1] if self._actors else None
        if actor is None:
            return   # a system-level step: the literal says who, if anyone, is stamped on it
        fields = type(obj).__object_cases__.stored
        if created and "created_by_id" in fields and obj.created_by_id is None:
            obj.created_by_id = actor.id
        if "updated_by_id" in fields:
            obj.updated_by_id = actor.id
        if "created_at" in fields or "updated_at" in fields:
            at = self.clock()
            if created and "created_at" in fields and obj.created_at is None:
                obj.created_at = at
            if "updated_at" in fields:
                obj.updated_at = at

    @changes
    def restore(self, before: "World") -> None:
        """Put the world back as a copy of it was, keeping the objects' identities (a name an
        example bound to an object stays bound to the live one) and the log as it is now."""
        for key in [k for k in self._objects if k not in before._objects]:
            del self._objects[key]
        for key, old in before._objects.items():
            current = self._objects.get(key)
            if current is None:
                self._objects[key] = old
                self._hold(old)
                continue
            for name in type(current).__object_cases__.stored:
                setattr(current, name, getattr(old, name))
        self._last_ids = dict(before._last_ids)   # an id a refused input took was never given
        self._wire()

    # ------------------------------------------------------------------ changes by an actor
    @changes
    def create(self, user: Entity, obj: Entity) -> Entity:
        """Store an object on behalf of ``user``: it is added first so its references and parts
        are wired when the ``create`` guard reads them, and removed again if it refuses."""
        fields = stored_fields(obj)
        self._in_action += 1
        self._actors.append(user)
        try:
            self.add(obj)
            try:
                self._guard(obj, "create", user)
            except Refused:
                self.remove(obj)
                raise
        except Refused as refusal:
            self._log("create", obj, user, fields, str(refusal))
            raise
        finally:
            self._in_action -= 1
            self._actors.pop()
        self._log("create", obj, user, fields)
        return obj

    @changes
    def edit(self, user: Entity, obj: Entity, **changes: Any) -> Entity:
        fields = {k: log_value(v) for k, v in changes.items()}
        self._in_action += 1
        self._actors.append(user)
        try:
            self._guard(obj, "edit", user)
            self.update(obj, **changes)
        except Refused as refusal:
            self._log("edit", obj, user, fields, str(refusal))
            raise
        finally:
            self._in_action -= 1
            self._actors.pop()
        self._log("edit", obj, user, fields)
        return obj

    @changes
    def archive(self, user: Entity, obj: Entity) -> Entity:
        self._in_action += 1
        self._actors.append(user)
        try:
            self._guard(obj, "archive", user)
            self.update(obj, is_archived=True)
        except Refused as refusal:
            self._log("archive", obj, user, {}, str(refusal))
            raise
        finally:
            self._in_action -= 1
            self._actors.pop()
        self._log("archive", obj, user, {})
        return obj

    @staticmethod
    def _guard(obj: Entity, name: str, user: Entity) -> None:
        guard = getattr(type(obj), name, None)   # the Guard itself when read through the class
        if isinstance(guard, Guard):
            guard.check(obj, user)

    # ------------------------------------------------------------------ the log
    def _log(self, op: str, obj: Entity, actor: Entity | None, fields: dict, outcome: str = "ok") -> None:
        if self._in_action and op in ("add", "update", "delete") and actor is None:
            return
        self.log.append(LogEntry(op, {"type": type(obj).__name__, "id": obj.id},
                                 None if actor is None else {"type": type(actor).__name__, "id": actor.id},
                                 fields, outcome, now()))

    def action_begins(self, user: Entity | None = None) -> None:
        self._in_action += 1
        self._actors.append(user)

    def action_ends(self, obj: Entity, user: Entity, name: str, fields: dict, outcome: str = "ok") -> None:
        self._in_action -= 1
        self._actors.pop()
        self._log(name, obj, user, {k: log_value(v) for k, v in fields.items()}, outcome)

    def action_aborts(self) -> None:
        """An action stopped by an error that is not a refusal: it is no longer acting."""
        self._in_action -= 1
        self._actors.pop()

    def save(self, path: Path) -> None:
        write(self.log, Path(path))

    @classmethod
    def load(cls, path: Path, models, start: "World | None" = None) -> "World":
        """A world rebuilt from a log file by replaying its inputs."""
        return cls.replay(read(Path(path)), models, start)

    @classmethod
    def replay(cls, entries: list[LogEntry], models, start: "World | None" = None) -> "World":
        """Apply logged inputs in order. From ``start`` (a world that already holds the
        system-level objects) the ``add`` / ``update`` entries are skipped. Each input must do
        what it did: an entry logged as refused must refuse with the same message."""
        from object_cases.entity import Operation, entities_of
        classes = {c.__name__: c for c in entities_of(models)}
        world = start if start is not None else cls()
        for entry in entries:
            if start is not None and entry.actor is None:
                continue
            step = as_step(entry, classes)
            try:
                if isinstance(step, Operation):
                    actor = world.get(type(step.actor), step.actor.id)
                    target_cls = type(step.target)
                    if step.op == "create":
                        world.create(actor, step.target)
                    elif step.op == "edit":
                        world.edit(actor, world.get(target_cls, step.target.id),
                                   **{n: getattr(step.target, n) for n in step.target.explicit if n != "id"})
                    elif step.op == "archive":
                        world.archive(actor, world.get(target_cls, step.target.id))
                    elif step.op == "delete":
                        world.delete(actor, world.get(target_cls, step.target.id))
                    else:
                        fn = getattr(target_cls, step.op, None)
                        if not isinstance(fn, Action):
                            raise ReplayError(f"{target_cls.__name__} has no action '{step.op}'")
                        fn(world.get(target_cls, step.target.id), world, actor, **step.fields)
                elif entry.op == "update":
                    world.update(world.get(type(step), step.id),
                                 **{n: getattr(step, n) for n in step.explicit if n != "id"})
                else:
                    world.add(step)
            except Refused as refusal:
                if str(refusal) != entry.outcome:
                    raise ReplayError(f"{entry.op} on {entry.target['type']} {entry.target['id']} was refused with "
                                      f"{str(refusal)!r}; the log says {entry.outcome!r}") from None
            else:
                if entry.refused:
                    raise ReplayError(f"{entry.op} on {entry.target['type']} {entry.target['id']} succeeded; "
                                      f"the log says it was refused: {entry.outcome}")
        return world

    # ------------------------------------------------------------------ wiring
    @changes
    def _wire(self) -> None:
        for (name, _), obj in self._objects.items():
            cls = type(obj)
            for part in cls.__object_cases__.parts.values():
                target = part.target.__name__
                children = [c for (cname, _), c in self._objects.items()
                            if cname == target and getattr(c, f"{part.by}_id", None) == obj.id]
                children.sort(key=lambda c: c.id)
                setattr(obj, part.name, children)
            for ref in cls.__object_cases__.refs.values():
                rid = getattr(obj, f"{ref.name}_id", None)
                if rid is None:
                    setattr(obj, ref.name, None)
                else:
                    # the object if it exists, else a stub that carries the id (so a rule that
                    # compares references still works for an object not in this world)
                    setattr(obj, ref.name, self._objects.get((ref.target.__name__, rid)) or ref.target(rid))
