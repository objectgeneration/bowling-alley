"""The library a Object Cases program is written with: plain Python classes with a few conventions
the runner, the Markdown page and the Studio read.

An entity is a dataclass subclassing ``Entity``. Its first field is ``id``, so ``Customer(42,
name="Design AS")`` is an ordinary construction and also how an example names an object. A
field of another entity's type is a reference (``parent()`` or ``ref()``): the Python object
holds the related object under the field's name and the store keeps its id under
``<name>_id``. A ``part()`` is the inverse: the list of children that refer back. Rules are
methods and ``@derive`` properties; a ``Lifecycle`` is data drawn as a state diagram and
walked at run time; preconditions are ``@requires`` on ``@action`` methods and ``guard``s on
``create`` / ``edit`` / ``archive``. Everything else is Python."""
from __future__ import annotations

import dataclasses
import enum
import functools
import typing
from dataclasses import MISSING
from datetime import date, datetime
from typing import Any, Callable, ClassVar

from object_cases.errors import Refused, ObjectCasesError   # noqa: F401  Refused: imported from here by the domain
from object_cases.metamodel import (MODEL, OPERATIONS, Action, Derive, EntityModel, Exit, Guard, Invariant,
                             Lifecycle, Part, PartDecl, Ref, RefDecl, Required, Requirement, Step)
from object_cases.source import unwrap as _unwrap


def _own_annotations(cls: type) -> dict[str, Any]:
    """The annotations the class body itself wrote. Python 3.14 evaluates a class's
    annotations lazily (PEP 649): without ``from __future__ import annotations`` they are not
    in the class dict until asked for, so they are asked for, unevaluated names kept as
    forward references."""
    if "__annotations__" in cls.__dict__:
        return dict(cls.__dict__["__annotations__"])
    try:
        import annotationlib
    except ImportError:   # before 3.14 the class dict is the only place
        return {}
    return dict(annotationlib.get_annotations(cls, format=annotationlib.Format.FORWARDREF))


# ---------------------------------------------------------------------------- field helpers

def field(default: Any = MISSING, *, doc: str = "", default_factory: Any = MISSING) -> Any:
    """A plain field with a description shown in the spec page and the Studio."""
    kw: dict[str, Any] = {"metadata": {"doc": doc}}
    if default_factory is not MISSING:
        kw["default_factory"] = default_factory
    else:
        kw["default"] = None if default is MISSING else default
    return dataclasses.field(**kw)


def parent(*, doc: str = "") -> Any:
    """The containing reference: the object this one belongs to (drawn as composition)."""
    return dataclasses.field(default=None, metadata={"object_cases": "parent", "doc": doc})


def ref(*, doc: str = "") -> Any:
    """A reference to another entity, held as the object and stored as ``<name>_id``."""
    return dataclasses.field(default=None, metadata={"object_cases": "ref", "doc": doc})


def part(*, by: str, doc: str = "") -> Any:
    """The children of this entity: the objects of the part's type whose reference ``by``
    points back here. Wired by the World, never stored."""
    return dataclasses.field(default_factory=list, metadata={"object_cases": "part", "by": by, "doc": doc})


# ---------------------------------------------------------------------------- rules
# Each decorator returns the metamodel object it declares (object_cases/metamodel.py).

def derive(fn: Callable) -> Derive:
    return Derive(fn, doc=fn.__doc__)


def invariant(message: str, *, unless: Callable | None = None, since: str | None = None) -> Callable:
    """Marks a method as an invariant: it must return true (unless ``unless`` holds) whenever
    the object is stored or changed, else ``Refused(message)``. ``since``: when the rule
    entered the code, optional."""
    def deco(fn: Callable) -> Invariant:
        return Invariant(fn, message, unless, since)
    return deco


def requires(pred: Callable, message: str, since: str | None = None) -> Callable:
    """A precondition of an action: ``pred(self, user)`` must hold, else ``Refused(message)``.
    Several stack; they are checked top to bottom. ``since``: when the rule entered the code,
    optional."""
    requirement = Requirement(pred, message, since)

    def deco(fn: Callable | Action | Required) -> Action | Required:
        if isinstance(fn, (Action, Required)):
            fn.requires.insert(0, requirement)
            return fn
        return Required(fn, [requirement])
    return deco


def action(fn: Callable | None = None, *, on: type | None = None) -> Callable:
    """An operation an actor does to the entity: ``def send(self, world, user, *params)``.
    The ``@requires`` below it are checked first; the body then changes the world. An object
    given as an argument is the one in the world (a stub written as ``Order(10)`` arrives as
    the live Order), so the body reads its fields and compares it freely.

    ``@action(on=Producer)`` on a module-level function makes it an action of a class defined
    in another module: the package that owns what the action creates keeps the action
    (``invoice_order`` creates a ProducerInvoice under a Producer, so it lives with the
    production objects), and the page of that module shows it."""
    if fn is None:
        def deco(f: Callable | Required) -> Action:
            act = _action(f)
            _extend(on, act.name, act, act.__module__)
            return act
        return deco
    return _action(fn)


def _action(fn: Callable | Required) -> Action:
    return Action(fn.fn, fn.requires) if isinstance(fn, Required) else Action(fn)


def extend(on: type) -> Callable:
    """A rule or derive defined in another module, on this class: ``@extend(Producer)`` above
    a ``@derive`` or a method. Lives, and is documented, with the module that defines it."""
    def deco(value):
        fn = value.fget if isinstance(value, property) else value
        _extend(on, fn.__name__, value, fn.__module__)
        return value
    return deco


def _extend(on: type, name: str, value: Any, module: str) -> None:
    if on is None or not (isinstance(on, type) and issubclass(on, Entity)):
        raise ObjectCasesError(f"{name}: on= names the entity class this belongs to, e.g. @action(on=Producer)")
    on.__object_cases__.extend(name, value, module)


def guard(*checks: tuple[Callable, str]) -> Guard:
    return Guard(*checks)


@dataclasses.dataclass
class Operation:
    """What an actor does in an example: ``User(201).send(Order(10), contents="…")``."""
    actor: Entity
    op: str
    target: Entity
    fields: dict[str, Any]


@dataclasses.dataclass
class Output:
    """What an actor is told, stated as a fact: ``then(User(101).output("Only the order's
    producer can send it"))``. A refusal is output to the one who tried."""
    actor: Entity
    message: str


def _operation_builder(actor: Entity, name: str) -> Callable:
    if name == "output":
        def output(message: str) -> Output:
            if not isinstance(message, str):
                raise ObjectCasesError(f"output takes the message the {type(actor).__name__} is told, as text")
            return Output(actor, message)
        return output

    def build(target: Any, **fields: Any) -> Operation:
        if not isinstance(target, Entity):
            raise ObjectCasesError(f"{name} acts on an object written as its type and id, e.g. Order(10)")
        return Operation(actor, name, target, fields)
    build.__name__ = name
    return build


# ---------------------------------------------------------------------------- the entity

@dataclasses.dataclass(eq=False)
class Entity:
    """Base of every domain object. Subclasses are dataclasses automatically; their first
    argument is the id."""
    id: int | None = None

    __object_cases__: ClassVar[EntityModel]    # what the class declares (object_cases/metamodel.py)

    # ------------------------------------------------------------------ held by a World
    def __setattr__(self, name: str, value: Any) -> None:
        """An object a World holds changes only while that World is changing it (``update``, an
        action, its wiring): a reader holds the live object and must not change it behind the
        World's back. A copy, or an object no World holds, is a plain value."""
        home = self.__dict__.get("_object_cases_world")
        em = type(self).__object_cases__
        if home is not None and (name in self.__dataclass_fields__ or name in em.refs or name in em.parts):
            world = home()
            if world is not None and not world._changing and world._objects.get((type(self).__name__, self.__dict__.get("id"))) is self:
                raise ObjectCasesError(f"{type(self).__name__} {self.id} is held by a World: change {name} "
                                 f"through world.update or an action, not by setting it")
        object.__setattr__(self, name, value)

    # ------------------------------------------------------------------ class creation
    def __init_subclass__(cls, **kw) -> None:
        super().__init_subclass__(**kw)
        base = next((k.__dict__["__object_cases__"] for k in cls.__mro__[1:] if "__object_cases__" in k.__dict__), None)
        em = cls.__object_cases__ = EntityModel(cls, base)
        kept: dict[str, Any] = {}
        for name, annotation in _own_annotations(cls).items():
            value = cls.__dict__.get(name, MISSING)
            meta = value.metadata if isinstance(value, dataclasses.Field) else {}
            kind = meta.get("object_cases")
            if kind in ("parent", "ref"):
                em.refs[name] = RefDecl(name, annotation, kind == "parent", meta.get("doc", ""), cls)
                em.field_docs[name] = meta.get("doc", "")
                kept[name + "_id"] = typing.Optional[int]
                setattr(cls, name + "_id", dataclasses.field(default=None, metadata={"object_cases": kind, "ref": name}))
                setattr(cls, name, None)
            elif kind == "part":
                em.parts[name] = PartDecl(name, annotation, meta["by"], meta.get("doc", ""), cls)
                setattr(cls, name, ())
            else:
                if meta.get("doc"):
                    em.field_docs[name] = meta["doc"]
                kept[name] = annotation
        cls.__annotations__ = kept
        for name, value in vars(cls).items():
            if isinstance(value, Guard) and name not in OPERATIONS:
                raise ObjectCasesError(f"{cls.__name__}.{name}: a guard is named create, edit or archive")
            if isinstance(value, Lifecycle):
                value.validate()
        dataclasses.dataclass(kw_only=True, eq=False)(cls)
        em.finish()
        cls.__init__ = _wrap_init(cls, cls.__init__)
        MODEL.register(em)    # only a class that was built

    @classmethod
    def field_type(cls, name: str) -> tuple[Any, bool]:
        """The type of a plain field and whether it is optional."""
        return _unwrap(cls.__object_cases__.hints()[name])

    # ------------------------------------------------------------------ values
    @classmethod
    def _coerce(cls, name: str, value: Any) -> Any:
        """A field value as the field's type: an enum member from its name or value, a date
        from ISO text; anything else as given."""
        if value is None or name not in cls.__object_cases__.stored:
            return value
        t, _ = cls.field_type(name)
        if isinstance(t, type) and issubclass(t, enum.Enum):
            if isinstance(value, t):
                return value
            if isinstance(value, str):
                for member in t:
                    if member.name == value or member.value == value:
                        return member
            raise ObjectCasesError(f"{cls.__name__}.{name} must be one of {', '.join(m.name for m in t)}, not {value!r}")
        if t is date and isinstance(value, str):
            return date.fromisoformat(value)
        if t is datetime and isinstance(value, str):
            return datetime.fromisoformat(value)
        if isinstance(value, Entity):
            raise ObjectCasesError(f"{cls.__name__}.{name} is a value field, not a reference; {type(value).__name__}({value.id}) cannot be its value")
        return value

    @classmethod
    def _check_ref(cls, name: str, value: Any) -> Entity | None:
        decl = cls.__object_cases__.refs[name]
        target = decl.target
        if value is None:
            return None
        if isinstance(value, Entity):
            if not isinstance(value, target):
                raise ObjectCasesError(f"{cls.__name__}.{name} is a {target.__name__}, not a {type(value).__name__}")
            if value.id is None:
                raise ObjectCasesError(f"{cls.__name__}.{name} refers to a {target.__name__} without an id")
            return value
        raise ObjectCasesError(f"a {target.__name__} is expected for {cls.__name__}.{name}, written as {target.__name__}(<id>) (or None)")

    def _assign(self, name: str, value: Any) -> None:
        """Set a field or a reference, the value coerced; an unknown name is an error."""
        cls = type(self)
        if name in cls.__object_cases__.refs:
            stub = cls._check_ref(name, value)
            setattr(self, name + "_id", None if stub is None else stub.id)
            setattr(self, name, stub)
        elif name in cls.__object_cases__.stored:
            setattr(self, name, cls._coerce(name, value))
        else:
            raise ObjectCasesError(f"{cls.__name__} has no field '{name}'")

    # ------------------------------------------------------------------ invariants
    def check_invariants(self) -> None:
        for inv in type(self).__object_cases__.invariants:
            inv.check(self)

    # ------------------------------------------------------------------ examples
    def __getitem__(self, children: Any) -> Entity:
        """``Customer(42)[Order(10), User(101)]``: the objects nested under this one; each
        gets the reference to it that its type implies."""
        items = list(children) if isinstance(children, tuple) else [children]
        for child in items:
            if not isinstance(child, Entity):
                raise ObjectCasesError(f"only objects nest under {type(self).__name__}({self.id}), not {child!r}")
        self.__dict__["_object_cases_children"] = self.__dict__.get("_object_cases_children", []) + items
        return self

    def __getattr__(self, name: str) -> Any:
        # Only an actor's operations and output: ``User(201).send(Order(10))``,
        # ``User(201).output("…")``. Everything else is an ordinary attribute error.
        if name.startswith("_") or name not in MODEL.action_names:
            raise AttributeError(f"{type(self).__name__} has no attribute {name!r}")
        return _operation_builder(self, name)

    @property
    def children(self) -> list[Entity]:
        return self.__dict__.get("_object_cases_children", [])

    @property
    def explicit(self) -> list[str]:
        """The names given when this object was written: the facts of a literal."""
        return self.__dict__.get("_object_cases_explicit", [])

    @property
    def expected(self) -> dict[str, Any]:
        """The derived values a then-object states."""
        return self.__dict__.get("_object_cases_expect", {})

    def imply(self, name: str, target: Entity) -> None:
        """Give a nested object the reference its nesting implies; a contradicting explicit
        reference is an error."""
        if name in self.explicit:
            current = getattr(self, name + "_id")
            if current != target.id:
                raise ObjectCasesError(f"{type(self).__name__}({self.id}) is nested under {type(target).__name__}({target.id}) "
                                 f"but says {name} = {type(target).__name__}({current})")
            return
        setattr(self, name + "_id", target.id)
        setattr(self, name, target)
        self.__dict__["_object_cases_explicit"] = [name] + self.explicit

    # ------------------------------------------------------------------ identity
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Entity):
            return NotImplemented
        if self.id is None or other.id is None:
            return self is other
        return type(self) is type(other) and self.id == other.id

    def __hash__(self) -> int:
        return hash((type(self).__name__, self.id))


def _wrap_init(cls: type, init: Callable) -> Callable:
    @functools.wraps(init)
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        if len(args) > 1:
            raise ObjectCasesError(f"{cls.__name__} takes its id and then named values: {cls.__name__}(42, name=…)")
        clean: dict[str, Any] = {}
        stubs: dict[str, Entity | None] = {}
        expect: dict[str, Any] = {}
        for name, value in kwargs.items():
            if name in cls.__object_cases__.refs:
                stubs[name] = cls._check_ref(name, value)
                clean[name + "_id"] = None if stubs[name] is None else stubs[name].id
            elif name in cls.__object_cases__.stored:
                clean[name] = cls._coerce(name, value)
            elif name in cls.__object_cases__.derived:
                expect[name] = value
            elif name in cls.__object_cases__.parts:
                raise ObjectCasesError(f"{cls.__name__}.{name} is a part: nest the {cls.__object_cases__.parts[name].target.__name__} objects under {cls.__name__}(…)[…]")
            else:
                raise ObjectCasesError(f"{cls.__name__} has no field, derive or lifecycle '{name}'")
        init(self, *args, **clean)
        self.__dict__["_object_cases_explicit"] = (["id"] if args else []) + list(kwargs)
        self.__dict__["_object_cases_expect"] = expect
        self.__dict__["_object_cases_children"] = []
        for name, stub in stubs.items():
            setattr(self, name, stub)
    return __init__


def defined_in(module_name: str, module) -> bool:
    """Whether a name of ``module_name`` belongs to the program ``module``: the module itself
    or, for a program that is a package of files, one of them."""
    return module_name == module.__name__ or (hasattr(module, "__path__") and module_name.startswith(module.__name__ + "."))


def entities_of(module) -> list[type]:
    """The entity classes a module defines, in definition order."""
    return [v for v in vars(module).values()
            if isinstance(v, type) and issubclass(v, Entity) and v is not Entity and defined_in(v.__module__, module)]


def enums_of(module) -> list[type]:
    return [v for v in vars(module).values()
            if isinstance(v, type) and issubclass(v, enum.Enum) and defined_in(v.__module__, module)]


def actions_of(cls: type) -> list[tuple[str, Callable]]:
    return [(name, value) for name, value in vars(cls).items() if isinstance(value, Action)]
