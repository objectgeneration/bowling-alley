"""Object Cases' metamodel: what a program declares, held as objects.

Every entity class carries one ``EntityModel`` under ``cls.__object_cases__``, built when the class
is defined: its fields, references, parts, derives, invariants, guards, actions and lifecycle,
and what other modules added to it. Each declaration is an object that stays attached to the
Python it was written with: ``@action`` returns an ``Action`` that is also the method,
``@invariant`` an ``Invariant``, ``@derive`` a ``Derive`` (a ``property``); a ``Requirement``
is one precondition of an action or a guard. ``MODEL`` is the registry of every entity loaded.

The model serialises to JSON (``to_dict``): that is what the Markdown page and the Studio read
(object_cases/describe.py), so the page and the runtime are drawn from the same objects."""
from __future__ import annotations

import dataclasses
import enum
import functools
import inspect
import sys
import types
import typing
from typing import Any, Callable, Generic, TypeVar

from object_cases.errors import Refused, ObjectCasesError
from object_cases.source import (body_lines, default_text, doc_and_see, enum_values, hints_of, lambda_texts, member_docs,
                          type_name, unwrap)

T = TypeVar("T")

OPERATIONS = ("create", "edit", "archive")
DELETE = "delete"
OUTPUT = "output"


class Ref(Generic[T]):
    """Annotation marker for a reference field: ``producer: Ref[Producer] | None = ref()``."""


class Part(Generic[T]):
    """Annotation marker for a part: ``lines: Part[OrderLine] = part(by="order")``."""


# ---------------------------------------------------------------------------- structure

def _evaluate(annotation: Any, owner: type) -> Any:
    """A string annotation, evaluated in the owner's module; an entity defined in another
    module (a part whose children belong to a later package) resolves by name through the
    entities of the owner's own top-level package first, then every entity loaded."""
    if isinstance(annotation, str):
        module = sys.modules.get(owner.__module__)
        names = dict(MODEL.by_name)
        names.update(MODEL.by_package.get(owner.__module__.split(".")[0], {}))
        names.update(vars(module) if module else {})
        try:
            return eval(annotation, names, dict(vars(owner)))
        except NameError as e:
            raise ObjectCasesError(f"{owner.__name__}: cannot resolve the annotation {annotation!r}: {e}") from None
    return annotation


_TARGETS: dict[tuple[type, str], type] = {}   # resolved once: wiring asks for a target on every change


def _target_of(annotation: Any, owner: type, name: str) -> type:
    if (owner, name) in _TARGETS:
        return _TARGETS[(owner, name)]
    t, _ = unwrap(_evaluate(annotation, owner))
    if typing.get_origin(t) in (Ref, Part):
        t = typing.get_args(t)[0]
    from object_cases.entity import Entity
    if isinstance(t, type) and issubclass(t, Entity):
        _TARGETS[(owner, name)] = t   # only a resolved target: an entity defined later may still resolve
        return t
    raise ObjectCasesError(f"{owner.__name__}.{name} must be annotated with the entity it refers to, e.g. Ref[Producer] | None")


@dataclasses.dataclass(frozen=True)
class FieldDecl:
    """A value field: what the dataclass stores under ``name`` (``id`` included)."""
    name: str
    field: dataclasses.Field
    doc: str
    owner: type

    @property
    def annotation(self) -> Any:
        return self.owner.__object_cases__.hints().get(self.name, "")

    @property
    def optional(self) -> bool:
        return unwrap(self.annotation)[1] or self.name == "id"

    def to_dict(self) -> dict:
        t = self.annotation
        return {"name": self.name, "type": type_name(t), "optional": self.optional, "doc": self.doc, "ref": None,
                "default": default_text(self.field), "values": enum_values(t), "parent": False}


@dataclasses.dataclass(frozen=True)
class RefDecl:
    """A reference: the object is held under ``name``, its id stored under ``<name>_id``."""
    name: str
    annotation: Any
    is_parent: bool
    doc: str
    owner: type

    @property
    def target(self) -> type:
        return _target_of(self.annotation, self.owner, self.name)

    @property
    def target_model(self) -> EntityModel:
        return self.target.__object_cases__

    @property
    def optional(self) -> bool:
        return unwrap(_evaluate(self.annotation, self.owner))[1]

    def to_dict(self) -> dict:
        return {"name": self.name, "type": self.target.__name__, "optional": self.optional, "doc": self.doc,
                "ref": self.target.__name__, "default": None, "values": None, "parent": self.is_parent}


@dataclasses.dataclass(frozen=True)
class PartDecl:
    """A part: the children of type ``target`` whose reference ``by`` names this object."""
    name: str
    annotation: Any
    by: str
    doc: str
    owner: type

    @property
    def target(self) -> type:
        return _target_of(self.annotation, self.owner, self.name)

    @property
    def target_model(self) -> EntityModel:
        return self.target.__object_cases__

    def to_dict(self) -> dict:
        return {"name": self.name, "type": self.target.__name__, "by": self.by, "doc": self.doc}


# ---------------------------------------------------------------------------- rules

class Derive(property):
    """A ``@derive``: a value computed from the entity's own state and its parts."""

    def __set_name__(self, owner: type, name: str) -> None:
        self.owner = owner


@dataclasses.dataclass(frozen=True)
class Requirement:
    """One precondition of an action or a guard: ``pred(obj, user)`` must hold, else
    ``Refused(message)``. ``since``: when the rule entered the code, optional."""
    pred: Callable
    message: str
    since: str | None = None

    def holds(self, obj: Any, user: Any) -> bool:
        return bool(self.pred(obj, user))

    def check(self, obj: Any, user: Any) -> None:
        if not self.pred(obj, user):
            raise Refused(self.message, since=self.since)


def requirements_to_dict(requirements: list[Requirement]) -> list[dict]:
    texts = lambda_texts([r.pred for r in requirements])
    return [{"cond": t, "message": r.message} for t, r in zip(texts, requirements)]


class Invariant:
    """An ``@invariant``: the method must return true (unless ``unless`` holds) whenever the
    object is stored or changed, else ``Refused(message)``. Read through an object it is the
    method itself."""

    def __init__(self, fn: Callable, message: str, unless: Callable | None = None, since: str | None = None):
        functools.update_wrapper(self, fn)
        self.fn, self.message, self.unless, self.since = fn, message, unless, since
        self.name: str = fn.__name__
        self.owner: type | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.name, self.owner = name, owner

    def __get__(self, obj: Any, objtype: type | None = None) -> Any:
        return self if obj is None else types.MethodType(self.fn, obj)

    def holds(self, obj: Any) -> bool:
        return (self.unless is not None and bool(self.unless(obj))) or bool(self.fn(obj))

    def check(self, obj: Any) -> None:
        if not self.holds(obj):
            raise Refused(self.message, since=self.since)

    def to_dict(self, unless_text: str | None) -> dict:
        return {"message": self.message, "body": " ".join(body_lines(self.fn)).removeprefix("return ").strip(),
                "unless": unless_text, "name": self.fn.__name__}


class Guard:
    """The preconditions of ``create``, ``edit`` or ``archive``, checked in order. Through an
    instance it is the operation itself (``User(201).edit(Order(10, …))``), through the class
    the guard."""

    def __init__(self, *checks: tuple[Callable, str] | Requirement):
        self.requires = [c if isinstance(c, Requirement) else Requirement(*c) for c in checks]
        self.name = ""
        self.owner: type | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.name, self.owner = name, owner

    def __get__(self, obj: Any, objtype: type | None = None) -> Any:
        if obj is None:
            return self
        from object_cases.entity import _operation_builder
        return _operation_builder(obj, self.name)

    def check(self, obj: Any, user: Any) -> None:
        for r in self.requires:
            r.check(obj, user)


class Required:
    """A function with ``@requires`` waiting for the ``@action`` above it."""

    def __init__(self, fn: Callable, requires: list[Requirement]):
        self.fn, self.requires = fn, requires


def _resolved(value: Any, world: Any) -> Any:
    """An entity argument as the object the world holds; lists and tuples of them likewise."""
    from object_cases.entity import Entity
    if isinstance(value, Entity) and value.id is not None and world.has(type(value), value.id):
        return world.get(type(value), value.id)
    if isinstance(value, (list, tuple)):
        return type(value)(_resolved(v, world) for v in value)
    return value


class Action:
    """An ``@action``: an operation an actor does to the entity, ``def send(self, world, user,
    *params)``. Its requirements are checked first, top to bottom; the body ``fn`` then changes
    the world. Called without a World it is an example's input and returns an ``Operation``.
    ``fn`` called directly is the change without an actor's preconditions (a system step)."""

    def __init__(self, fn: Callable, requires: list[Requirement] = ()):
        functools.update_wrapper(self, fn)
        self.fn = fn
        self.requires = list(requires)
        self.name: str = fn.__name__
        self.owner: type | None = None
        self.params = [p.name for p in inspect.signature(fn).parameters.values()][3:]   # after self, world, user

    def __set_name__(self, owner: type, name: str) -> None:
        self.name, self.owner = name, owner

    def __get__(self, obj: Any, objtype: type | None = None) -> Any:
        return self if obj is None else types.MethodType(self, obj)

    def __call__(self, target: Any, *args: Any, **kwargs: Any) -> Any:
        # Called without a World it is an example's input: ``reader.set_translation(sender=…)``
        # (the object acts on itself) or ``order.send(anja, contents=…)`` (another actor).
        if not args or not hasattr(args[0], "_wire"):
            from object_cases.entity import Entity, Operation
            actor = args[0] if args else target
            if not isinstance(actor, Entity):
                raise ObjectCasesError(f"{self.name} is called as {self.name}(world, user, …), or as an input with named values")
            return Operation(actor, self.name, target, {**dict(zip(self.params, args[1:])), **kwargs})
        world, user, *args = args
        given = {**dict(zip(self.params, args)), **kwargs}
        args = [_resolved(a, world) for a in args]
        kwargs = {k: _resolved(v, world) for k, v in kwargs.items()}
        logs = hasattr(world, "action_begins")
        if logs:
            world.action_begins(user)
        try:
            for r in self.requires:
                r.check(target, user)
            result = self.fn(target, world, user, *args, **kwargs)
        except Refused as refusal:
            if logs:
                world.action_ends(target, user, self.name, given, str(refusal))
            raise
        except BaseException:
            if logs:
                world.action_aborts()
            raise
        if logs:
            world.action_ends(target, user, self.name, given)
        return result

    def to_dict(self) -> dict:
        hints = hints_of(self.fn)
        doc, see = doc_and_see(self.fn)

        from object_cases.entity import Entity

        def ref(t: Any) -> str | None:
            inner = unwrap(t)[0]
            return type_name(t) if isinstance(inner, type) and issubclass(inner, Entity) else None

        params = list(inspect.signature(self.fn).parameters.values())[3:]
        return {
            "name": self.name, "doc": doc, "see": see,
            "params": [{"name": p.name, "type": type_name(hints.get(p.name, "")),
                        "optional": p.default is not inspect.Parameter.empty or unwrap(hints.get(p.name, ""))[1],
                        "values": enum_values(hints.get(p.name)),
                        "ref": ref(hints[p.name]) if p.name in hints else None} for p in params],
            "requires": requirements_to_dict(self.requires),
            "body": body_lines(self.fn),
        }


# ---------------------------------------------------------------------------- lifecycle

@dataclasses.dataclass(frozen=True)
class Step:
    """One step along the progression: from ``source`` (one state or several) to ``target``
    once ``when(obj)`` holds."""
    source: Any
    target: Any
    doc: str
    when: Callable

    @property
    def sources(self) -> tuple:
        return tuple(self.source) if isinstance(self.source, (list, tuple)) else (self.source,)


@dataclasses.dataclass(frozen=True)
class Exit:
    """A state that leaves the flow rather than advancing along it: reached from any of
    ``from_`` once ``when(obj)`` holds."""
    state: Any
    doc: str
    when: Callable
    from_: tuple

    @property
    def sources(self) -> tuple:
        return tuple(self.from_)

    @property
    def target(self) -> Any:
        return self.state


class Lifecycle:
    """A computed state: the progression is walked from ``start`` through the steps whose
    condition holds, then an exit is taken if its condition holds. Nothing sets it. Declared
    as a class attribute (``status = Lifecycle(OrderStatus, …)``) and read as one
    (``order.status``); ``order.status_can_become(x)`` asks whether one transition reaches
    ``x`` from the current state, and ``order.stage`` is the state before any exit."""

    def __init__(self, enum_type: type, *, start: Any, doc: str = "", steps: list[Step] | tuple = (),
                 exits: list[Exit] | tuple = (), see: list[str] | tuple = ()):
        self.enum = enum_type
        self.start = start
        self.doc = doc
        self.steps = list(steps)
        self.exits = list(exits)
        self.see = list(see)
        self.name = ""
        self.owner: type | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.name, self.owner = name, owner
        setattr(owner, f"{name}_can_become", lambda obj, state: self.can_become(obj, state))
        if self.exits:
            owner.stage = property(self.stage_of, doc="How far along the lifecycle this got, before any exit: the stage it is at or left from.")

    @property
    def generated(self) -> set[str]:
        """The names the lifecycle adds to its class."""
        return {f"{self.name}_can_become", "stage"}

    def validate(self) -> None:
        reachable = {self.start}
        for step in self.steps:
            for s in step.sources:
                if s not in reachable:
                    raise ObjectCasesError(f"{self.owner.__name__}.{self.name}: {s.name} -> {step.target.name} starts from a state no earlier step reaches")
            reachable.add(step.target)
        for exit in self.exits:
            reachable.add(exit.state)
        for member in self.enum:
            if member not in reachable:
                raise ObjectCasesError(f"{self.owner.__name__}.{self.name}: {self.enum.__name__}.{member.name} is never reached (no step or exit leads to it)")

    def __get__(self, obj, objtype=None):
        return self if obj is None else self.state_of(obj)

    def __set__(self, obj, value) -> None:
        raise AttributeError(f"{self.name} is computed from the objects the flow creates; nothing sets it")

    def stage_of(self, obj: Any) -> Any:
        stage = self.start
        for step in self.steps:
            if stage in step.sources and step.when(obj):
                stage = step.target
        return stage

    def state_of(self, obj: Any) -> Any:
        stage = self.stage_of(obj)
        for exit in self.exits:
            if stage in exit.sources and exit.when(obj):
                return exit.state
        return stage

    @property
    def transitions(self) -> list:
        return self.steps + self.exits

    def can_become(self, obj: Any, state: Any) -> bool:
        current = self.state_of(obj)
        return any(current in t.sources and t.target == state for t in self.transitions)

    @property
    def progression(self) -> list:
        out = [self.start]
        for step in self.steps:
            if step.target not in out:
                out.append(step.target)
        return out

    def to_dict(self) -> dict:
        guards = lambda_texts([t.when for t in self.transitions])
        return {
            "name": self.name, "enum": self.enum.__name__, "doc": self.doc, "see": list(self.see), "start": self.start.name,
            "progression": [s.name for s in self.progression],
            "transitions": [{"sources": [s.name for s in t.sources], "target": t.target.name, "doc": t.doc, "guard": g}
                            for t, g in zip(self.transitions, guards)],
            "exits": [{"state": e.state.name, "doc": e.doc} for e in self.exits],
            "states": {m.name: member_docs(self.enum).get(m.name, "") for m in self.enum},
        }


# ---------------------------------------------------------------------------- an entity

def program_of(module_name: str) -> str:
    """The program a module belongs to: the module itself, or the ``models`` package a file
    of it lies in (``domain.sales.models.order`` → ``domain.sales.models``)."""
    head, _, _ = module_name.rpartition(".")
    return head if head.rpartition(".")[2] == "models" else module_name


class EntityModel:
    """What one entity class declares. Built by ``Entity.__init_subclass__`` from the class
    body (and the model of the entity it extends), updated when another module adds to it."""

    def __init__(self, cls: type, base: EntityModel | None = None):
        self.cls = cls
        self.name = cls.__name__
        self.module = program_of(cls.__module__)
        self.documented = cls.__dict__.get("__doc__") is not None   # dataclass() writes one otherwise
        self.refs: dict[str, RefDecl] = dict(base.refs) if base else {}
        self.parts: dict[str, PartDecl] = dict(base.parts) if base else {}
        self.field_docs: dict[str, str] = dict(base.field_docs) if base else {}
        self.fields: dict[str, FieldDecl] = {}
        self.stored: frozenset[str] = frozenset()     # what the dataclass stores: the fields and each <ref>_id
        self.derives: dict[str, property] = {}
        self.invariants: list[Invariant] = []
        self.guards: dict[str, Guard] = {}
        self.actions: dict[str, Action] = {}
        self.lifecycle: Lifecycle | None = None
        self.derived: set[str] = set()                 # what a then-object may state besides fields
        self.extended: dict[str, list[str]] = {}       # module -> the names it defined on this class
        self._hints: dict[str, Any] | None = None

    def __repr__(self) -> str:
        return f"<EntityModel {self.module}.{self.name}>"

    # ------------------------------------------------------------------ building
    def finish(self) -> None:
        """Called once the class is a dataclass: the fields, then what the class body declared."""
        self.fields = {f.name: FieldDecl(f.name, f, self.field_docs.get(f.name, ""), self.cls)
                       for f in dataclasses.fields(self.cls) if not f.metadata.get("ref")}
        self.stored = frozenset(f.name for f in dataclasses.fields(self.cls))
        self.collect()

    def _members(self):
        """Every attribute of the class and the classes it extends but Entity, base first."""
        for klass in reversed(self.cls.__mro__):
            if klass is not object and klass.__module__ != "object_cases.entity":
                yield from vars(klass).items()

    def collect(self) -> None:
        """The rules, read off the class: again whenever another module adds one."""
        members = list(self._members())
        self.invariants = [v for _, v in members if isinstance(v, Invariant)]
        self.derives = {n: v for n, v in members if isinstance(v, property) and not n.startswith("_")}
        self.guards = {n: v for n, v in members if isinstance(v, Guard)}
        self.actions = {n: v for n, v in members if isinstance(v, Action)}
        self.lifecycle = next((v for _, v in reversed(members) if isinstance(v, Lifecycle)), None)
        for name, value in self.guards.items():
            if name not in OPERATIONS:
                raise ObjectCasesError(f"{self.name}.{name}: a guard is named create, edit or archive")
        for name, value in members:
            if isinstance(value, Required):
                raise ObjectCasesError(f"{self.name}.{name}: @requires is the precondition of an @action; put @action above it")
        MODEL.action_names.update(self.actions)
        self.derived = self._derived_names(members)

    def _derived_names(self, members: list[tuple[str, Any]]) -> set[str]:
        """Derives, parameterless rules, the lifecycle and its stage."""
        names: set[str] = set()
        for name, value in members:
            if name.startswith("_") or name in OPERATIONS:
                continue
            if isinstance(value, property):
                names.add(name)
            elif inspect.isfunction(value) and len(inspect.signature(value).parameters) == 1:
                names.add(name)
        if self.lifecycle is not None:
            names.add(self.lifecycle.name)
            if self.lifecycle.exits:
                names.add("stage")
        return names

    def extend(self, name: str, value: Any, module: str) -> None:
        """Another module defines ``name`` on this class (``@action(on=…)``, ``@extend(…)``)."""
        setattr(self.cls, name, value)
        if isinstance(value, (Action, Invariant, Derive)):
            value.__set_name__(self.cls, name)
        self.extended.setdefault(module, [])
        if name not in self.extended[module]:
            self.extended[module].append(name)
        derived = self.derived    # what an example states is fixed with the class, but for an added derive
        self.collect()
        self.derived = derived | ({name} if isinstance(value, property) else set())

    # ------------------------------------------------------------------ reading
    @property
    def parent(self) -> RefDecl | None:
        return next((d for d in self.refs.values() if d.is_parent), None)

    def hints(self) -> dict[str, Any]:
        if self._hints is None:
            try:
                self._hints = typing.get_type_hints(self.cls)
            except NameError as e:
                raise ObjectCasesError(f"{self.name}: cannot resolve an annotation: {e}") from None
        return self._hints

    def extended_names(self) -> set[str]:
        """What other modules defined here; documented with the module that defines it."""
        return {name for names in self.extended.values() for name in names}

    def _wanted(self, name: str, only: set[str] | None) -> bool:
        return name not in self.extended_names() if only is None else name in only

    def rules(self, only: set[str] | None = None) -> list[dict]:
        """The derives and rules, in definition order: a property is a derive, a method with
        only ``self`` a rule read as a value, a method with parameters a rule. ``only``
        restricts to those names (an extension's); else the class's own."""
        out = []
        generated = self.lifecycle.generated if self.lifecycle is not None else set()
        for name, value in self._members():
            if name.startswith("_") or name in OPERATIONS or name == "check_invariants" or name in generated:
                continue
            if not self._wanted(name, only):
                continue
            if isinstance(value, property):
                fn, kind = value.fget, "derive"
            elif inspect.isfunction(value):
                fn, kind = value, "rule"
            else:
                continue
            hints = hints_of(fn)
            params = [p for p in inspect.signature(fn).parameters.values() if p.name != "self"]
            doc, see = doc_and_see(fn)
            out.append({"name": name, "kind": kind, "type": type_name(hints.get("return", "")) if "return" in hints else "",
                        "doc": doc, "see": see,
                        "params": [{"name": p.name, "type": type_name(hints.get(p.name, ""))} for p in params],
                        "body": body_lines(fn)})
        return out

    # ------------------------------------------------------------------ serialising
    def actions_to_dict(self, only: set[str] | None = None) -> list[dict]:
        return [a.to_dict() for name, a in vars_actions(self.cls) if self._wanted(name, only)]

    def fields_to_dict(self) -> list[dict]:
        out = []
        for f in dataclasses.fields(self.cls):
            ref_name = f.metadata.get("ref")
            out.append(self.refs[ref_name].to_dict() if ref_name else self.fields[f.name].to_dict())
        return out

    def invariants_to_dict(self) -> list[dict]:
        texts = iter(lambda_texts([i.unless for i in self.invariants if i.unless is not None]))
        return [i.to_dict(next(texts) if i.unless is not None else None) for i in self.invariants]

    def to_dict(self) -> dict:
        doc, see = doc_and_see(self.cls)
        parent = self.parent
        return {
            "name": self.name, "doc": doc, "see": see,
            "parent": {"name": parent.name, "type": parent.target.__name__} if parent else None,
            "fields": self.fields_to_dict(),
            "parts": [p.to_dict() for p in self.parts.values()],
            "invariants": self.invariants_to_dict(),
            "lifecycle": self.lifecycle.to_dict() if self.lifecycle is not None else None,
            "guards": {op: requirements_to_dict(g.requires) for op in OPERATIONS
                       if isinstance(g := getattr(self.cls, op, None), Guard)},
            "rules": self.rules(),
            "actions": self.actions_to_dict(),
        }

    def extension_to_dict(self, names: list[str]) -> dict:
        """What one module defines on this class."""
        only = set(names)
        return {"name": self.name, "module": self.module, "rules": self.rules(only), "actions": self.actions_to_dict(only)}

    # ------------------------------------------------------------------ checking
    def problems(self, only: set[str] | None = None) -> list[str]:
        """What a reviewer would refuse: an entity, derive, rule with parameters or action
        without a description."""
        out = [] if only is not None or self.documented else [f"{self.name} has no description (a docstring)"]
        for rule in self.rules(only):
            if not rule["doc"] and (rule["kind"] == "derive" or rule["params"]):
                out.append(f"{self.name}.{rule['name']} has no description")
        for act in self.actions_to_dict(only):
            if not act["doc"]:
                out.append(f"{self.name}.{act['name']} has no description")
        return out


def vars_actions(cls: type) -> list[tuple[str, Action]]:
    """The actions the class itself holds, in definition order (an extension's included)."""
    return [(name, value) for name, value in vars(cls).items() if isinstance(value, Action)]


def enum_to_dict(enum_type: type) -> dict:
    docs = member_docs(enum_type)
    doc, see = doc_and_see(enum_type)
    rules = []
    for name, value in vars(enum_type).items():
        if inspect.isfunction(value) and not name.startswith("_"):
            rdoc, rsee = doc_and_see(value)
            hints = hints_of(value)
            rules.append({"name": name, "kind": "rule", "type": type_name(hints.get("return", "")) if "return" in hints else "",
                          "doc": rdoc, "see": rsee, "params": [], "body": body_lines(value)})
    return {"name": enum_type.__name__, "doc": doc, "see": see,
            "members": [{"name": m.name, "value": m.value, "doc": docs.get(m.name, "")} for m in enum_type], "rules": rules}


# ---------------------------------------------------------------------------- the program

class Model:
    """Every entity loaded: by class name, and per top-level package (a name resolves in its
    own package first); and the name of every operation an actor can do in an example."""

    def __init__(self) -> None:
        self.by_name: dict[str, type] = {}
        self.by_package: dict[str, dict[str, type]] = {}
        self.action_names: set[str] = set(OPERATIONS) | {OUTPUT, DELETE}

    def register(self, em: EntityModel) -> None:
        self.by_name[em.name] = em.cls
        self.by_package.setdefault(em.module.split(".")[0], {})[em.name] = em.cls

    def entity(self, name: str) -> EntityModel:
        return self.by_name[name].__object_cases__

    def entities_of(self, module) -> list[EntityModel]:
        """The entities a module defines, in definition order."""
        from object_cases.entity import defined_in
        return [v.__object_cases__ for v in vars(module).values()
                if isinstance(v, type) and "__object_cases__" in v.__dict__ and defined_in(v.__module__, module)]

    def enums_of(self, module) -> list[type]:
        from object_cases.entity import enums_of
        return enums_of(module)

    def extensions_of(self, module) -> list[tuple[EntityModel, list[str]]]:
        """The entities of other modules this module defines actions, rules or derives on.
        Every live entity class is asked, not only the latest of each name."""
        from object_cases.entity import Entity, defined_in
        out = []
        seen: set[type] = set()
        stack = list(Entity.__subclasses__())
        while stack:
            cls = stack.pop()
            if cls in seen:
                continue
            seen.add(cls)
            stack += cls.__subclasses__()
            names = [name for where, defined in cls.__object_cases__.extended.items() if defined_in(where, module) for name in defined]
            if names:
                out.append((cls.__object_cases__, list(names)))
        return sorted(out, key=lambda item: item[0].name)

    def module_to_dict(self, module) -> dict:
        from object_cases.examples import actor_of
        actor = actor_of(module)
        doc, see = doc_and_see(module)
        return {"name": module.__name__.rsplit(".", 1)[-1], "doc": doc, "see": see,
                "actor": actor.__name__ if actor else None,
                "enums": [enum_to_dict(e) for e in self.enums_of(module)],
                "objects": [em.to_dict() for em in self.entities_of(module)],
                "extensions": [em.extension_to_dict(names) for em, names in self.extensions_of(module)]}

    def problems(self, module) -> list[str]:
        """What a reviewer would refuse in a module: see ``EntityModel.problems``."""
        out = []
        for em, names in self.extensions_of(module):
            out += em.problems(set(names))
        for em in self.entities_of(module):
            out += em.problems()
        return out


MODEL = Model()
