"""Examples: the spec's scenarios, written as Python functions that are also the tests.

::

    @example
    def producer_marks_the_order_done_and_sends_it(w):
        \"\"\"The Delivery makes the order sent: it is locked for everyone from here on.\"\"\"
        given(
            Customer(42, name="Design AS")[
                order := Order(10, producer=Producer(50))[
                    OrderLine(1, product=Product(1), quantity=1, unit_price=15000)]],
            Producer(50, name="Anja Sy AS")[
                anja := User(201, name="Anja", role="producer")])
        when(anja.send(order, contents="1 Linskjorte"))
        then(
            Order(10, status="sent", is_editable=False)[
                Delivery(1, contents="1 Linskjorte", status="pending")])
        when(anja.edit(OrderLine(1, quantity=2)))
        then(anja.output("An order is locked once it is sent"))

The function's name is the title and its docstring the prose. ``given`` stores the objects (a
nested object gets the reference to its parent that its type implies; ``name := …`` keeps a
name for it, bound to the live object); ``when`` does an operation, or stores / changes an
object with nobody acting; ``then`` states facts about the objects as they are now: fields,
references, derived values and the lifecycle state, only for the objects that changed. What
an actor is told is a fact too: ``then(actor.output("…"))`` states the refusal the actor's
last input met, and verifies that nothing changed. A rule with arguments is checked as an
expression: ``then(order.unread_for(erik, None) == 1)``.

Every example registers itself; ``run`` replays one and reports each step, the Studio and
the test suite both go through it."""
from __future__ import annotations

import ast
import copy
import enum
import inspect
import json
import linecache
import sys
import traceback
from dataclasses import dataclass, field as dc_field
from datetime import date, datetime
from typing import Any, Callable

from object_cases.entity import OPERATIONS, Action, Entity, Operation, Output, Refused, actions_of
from object_cases.errors import ObjectCasesError
from object_cases.runtime import World


# ---------------------------------------------------------------------------- the registry

@dataclass
class Example:
    title: str
    doc: str
    fn: Callable
    module: str
    file: str
    line: int
    of: str | None = None       # the object it belongs to, when not the one it acts on


REGISTRY: dict[str, list[Example]] = {}     # module name -> its examples, in file order


def title_from_name(name: str) -> str:
    """``producer_marks_the_order_done_and_sends_it`` -> ``Producer marks the order done and sends it``."""
    words = name.strip("_").replace("_", " ")
    return words[:1].upper() + words[1:]


def title_of(fn: Callable) -> str:
    return title_from_name(fn.__name__)


def example(fn: Callable | None = None, *, of: type | str | None = None) -> Callable:
    """Registers an example: the function's name is its title, its docstring the prose.
    ``of`` names the object whose section of the spec page it belongs to, when that is not
    the one its first operation acts on."""
    def deco(fn: Callable) -> Callable:
        title = title_of(fn)
        examples = REGISTRY.setdefault(fn.__module__, [])
        if any(e.title == title for e in examples):
            raise ObjectCasesError(f"two examples are titled {title!r}", fn.__code__.co_firstlineno, fn.__code__.co_filename)
        owner = of.__name__ if isinstance(of, type) else of
        doc = " ".join((inspect.getdoc(fn) or "").split())
        examples.append(Example(title, doc, fn, fn.__module__, fn.__code__.co_filename, fn.__code__.co_firstlineno, owner))
        return fn
    if fn is not None and callable(fn):
        return deco(fn)
    if isinstance(fn, str):
        raise ObjectCasesError("an example is titled by its function name: @example on def the_title_in_words(w)")
    return deco


def examples_of(module) -> list[Example]:
    return list(REGISTRY.get(module.__name__, []))


def forget(module_name: str) -> None:
    REGISTRY.pop(module_name, None)


# ---------------------------------------------------------------------------- the DSL

_current: list["Run"] = []


def _run() -> "Run":
    if not _current:
        raise ObjectCasesError("given, when and then are used inside an example (or in the Studio)")
    return _current[-1]


def given(*items: Entity) -> None:
    _run().given(*items)


def when(item: Any) -> None:
    _run().when(item)


def then(*items: Any) -> None:
    """Facts: objects, what an actor was told, or expressions that must hold."""
    run = _run()
    frame = sys._getframe(1)
    texts = None
    if any(not isinstance(it, (Entity, Output)) for it in items):
        texts = call_arg_texts(frame, run.text_hint)
    run.then(*items, texts=texts, frame=frame)


def call_arg_texts(frame, hint: str | None = None) -> list[str] | None:
    """The source of each argument of the ``then(...)`` call the frame is in, from the file
    (or from ``hint``, the text the Studio evaluated)."""
    source = hint
    lineno = 1
    if source is None:
        lines = linecache.getlines(frame.f_code.co_filename)
        if not lines:
            return None
        source, lineno = "".join(lines), frame.f_lineno
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == "then" and n.lineno <= lineno <= (n.end_lineno or n.lineno)]
    if not calls:
        return None
    call = max(calls, key=lambda n: n.lineno)
    return [ast.get_source_segment(source, a) or "…" for a in call.args]


# ---------------------------------------------------------------------------- nesting

def implied_reference(child: type, parent: type) -> str:
    """The reference a nested object gets to the object it is written under: its parent
    reference when that is of the parent's type, else the one reference of that type."""
    refs = child.__object_cases__.refs
    for decl in refs.values():
        if decl.is_parent and issubclass(parent, decl.target):
            return decl.name
    matching = [decl.name for decl in refs.values() if issubclass(parent, decl.target)]
    if len(matching) == 1:
        return matching[0]
    if not matching:
        raise ObjectCasesError(f"{child.__name__} has no reference to {parent.__name__}, so it cannot be nested under one")
    raise ObjectCasesError(f"{child.__name__} refers to {parent.__name__} as {' and '.join(matching)}: write the reference, it cannot be implied")


def flatten(items: list[Entity]) -> list[Entity]:
    """The objects in order, parents before their children, each child given its implied
    reference."""
    out: list[Entity] = []
    for item in items:
        if not isinstance(item, Entity):
            raise ObjectCasesError(f"an object is expected here, written as its type and id, not {item!r}")
        if item.id is None:
            raise ObjectCasesError(f"{type(item).__name__} in an example needs an id: {type(item).__name__}(1, …)")
        out.append(item)
        children = item.children
        item.__dict__["_object_cases_children"] = []
        for child in children:
            child.imply(implied_reference(type(child), type(item)), item)
        out += flatten(children)
    return out


# ---------------------------------------------------------------------------- values

def json_value(value: Any) -> Any:
    """A value as the snapshot carries it: a reference as its type and id, an enum as its
    value, a date as ISO text, a dataclass (a computed row) as its fields, a set as a list."""
    import dataclasses
    if isinstance(value, Entity):
        return {"ref": type(value).__name__, "id": value.id}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple, set, frozenset)):
        return [json_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: json_value(getattr(value, f.name)) for f in dataclasses.fields(value)}
    return value


def python_value(value: Any) -> str:
    """A value as it is written in an example: ``"text"``, ``True``, ``None``, ``Customer(42)``,
    an enum member as its value in quotes, a date as ISO text in quotes."""
    if isinstance(value, dict) and "ref" in value:
        return f"{value['ref']}({value['id']})"
    if isinstance(value, Entity):
        return f"{type(value).__name__}({value.id})"
    if isinstance(value, enum.Enum):
        return json.dumps(value.value, ensure_ascii=False)
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (date, datetime)):
        return json.dumps(value.isoformat())
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(python_value(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def facts(item: Entity, drop: str | None = None) -> list[tuple[str, Any]]:
    """What a literal states, in the order written: fields, references and expected values."""
    cls = type(item)
    out = []
    for name in item.explicit:
        if name == "id" or name == drop:
            continue
        if name in cls.__object_cases__.refs:
            out.append((name, getattr(item, name)))
        elif name in cls.__object_cases__.stored:
            out.append((name, getattr(item, name)))
        else:
            out.append((name, item.expected[name]))
    return out


def actor_text(actor: Entity) -> str:
    return f"{type(actor).__name__}({actor.id})"


def render(item: Any, drop: str | None = None) -> str:
    """An object literal, an operation or an output back as example source, on one line."""
    if isinstance(item, Output):
        return f"{actor_text(item.actor)}.output({json.dumps(item.message, ensure_ascii=False)})"
    if isinstance(item, Operation):
        actor = actor_text(item.actor)
        if item.op in ("archive", "delete"):
            return f"{actor}.{item.op}({type(item.target).__name__}({item.target.id}))"
        if item.op in ("create", "edit"):
            return f"{actor}.{item.op}({render(item.target)})"
        args = "".join(f", {k}={python_value(v)}" for k, v in item.fields.items())
        return f"{actor}.{item.op}({type(item.target).__name__}({item.target.id}){args})"
    args = "".join(f", {k}={python_value(v)}" for k, v in facts(item, drop))
    return f"{type(item).__name__}({item.id}{args})"


# ---------------------------------------------------------------------------- the run

@dataclass
class Entry:
    """One step as it ran: its text, which part of an example it belongs to, what happened,
    the world afterwards and what changed in it."""
    text: str
    kind: str                       # given | when | then
    item: Any = None                # the literal, operation, output or expression text
    ok: bool = True
    message: str = ""               # a refusal, an error, or empty
    refused: bool = False
    since: str | None = None        # a refusal's rule: when it entered the code, if it says
    stated: bool = False            # a refusal that a then(actor.output(…)) stated
    origin: str = ""                # "log" when the step came from a runtime log
    checks: list[dict] = dc_field(default_factory=list)
    snapshot: list[dict] = dc_field(default_factory=list)
    changed: dict[str, dict] = dc_field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"text": self.text, "kind": self.kind, "ok": self.ok, "message": self.message, "refused": self.refused,
                "stated": self.stated, "origin": self.origin, "checks": self.checks, "snapshot": self.snapshot,
                "changed": self.changed}


class Run:
    """A world and the steps taken in it. ``strict`` (an example run) makes a failed check,
    or a refusal that no ``then(actor.output(…))`` states, a failure; the Studio runs lax,
    recording what happened."""

    def __init__(self, strict: bool = False, actor: type | None = None, snapshots: bool = True):
        self.world = World()
        self.entries: list[Entry] = []
        self.strict = strict
        self.snapshots = snapshots      # off for the history replay, which reads only the outcome
        self.actor = actor              # the entity whose instances act, when known
        self.failures: list[str] = []
        self.pending: Entry | None = None   # the last refused input, until a then states its output
        self.text_hint: str | None = None   # the Studio's step text, for then(expression)

    # ------------------------------------------------------------------ steps
    def given(self, *items: Entity) -> list[Entry]:
        return [self._literal(it, "given") for it in flatten(list(items))]

    def when(self, item: Any) -> list[Entry]:
        self._settle_pending()
        if isinstance(item, Operation):
            return [self._operate(item)]
        if isinstance(item, Entity):
            return [self._literal(it, "when") for it in flatten([item])]
        if isinstance(item, Output):
            raise ObjectCasesError("an output is a fact: then(actor.output(…))")
        raise ObjectCasesError(f"when takes an operation (User(201).send(Order(10))) or an object, not {item!r}")

    def then(self, *items: Any, texts: list[str] | None = None, frame=None) -> list[Entry]:
        out: list[Entry] = []
        for i, item in enumerate(items):
            if isinstance(item, Entity):
                out += [self._check(it) for it in flatten([item])]
            elif isinstance(item, Output):
                out.append(self._check_output(item))
            else:
                text = texts[i] if texts and i < len(texts) else "…"
                out.append(self._check_expr(item, text, frame))
        return out

    def auto(self, item: Any, kind: str | None = None) -> list[Entry]:
        """A bare step: a then-object when asked, an operation, or a literal that is a given
        while nothing has happened yet and an update of an existing object otherwise."""
        if kind == "then":
            return self.then(item)
        if isinstance(item, Operation):
            return self.when(item)
        if isinstance(item, Entity):
            if kind is None:
                known = self.world.has(type(item), item.id) if item.id is not None else False
                kind = "when" if known or any(e.kind == "when" for e in self.entries) else "given"
            if kind == "when":
                self._settle_pending()
            return [self._literal(it, kind) for it in flatten([item])]
        if isinstance(item, Output):
            return self.then(item)
        raise ObjectCasesError(f"not a step: {item!r}")

    def finish(self) -> None:
        """The example is over: a refusal nobody stated is a failure."""
        self._settle_pending()

    # ------------------------------------------------------------------ one step each
    def _record(self, entry: Entry) -> Entry:
        if self.snapshots:
            previous = self.entries[-1].snapshot if self.entries else []
            entry.snapshot = snapshot(self.world)
            entry.changed = diff(previous, entry.snapshot)
        self.entries.append(entry)
        if self.strict and not entry.ok:
            self.failures.append(f"{entry.text}: {entry.message}")
        return entry

    def _settle_pending(self) -> None:
        """A refused input must have had its output stated before the next input."""
        pending, self.pending = self.pending, None
        if pending is None or not self.strict:
            return
        who = actor_text(pending.item.actor) if isinstance(pending.item, Operation) else "the actor"
        pending.ok = False
        pending.message = f"refused: {pending.message}, stated by no then({who}.output(…))"
        self.failures.append(f"{pending.text}: {pending.message}")

    def _literal(self, item: Entity, kind: str) -> Entry:
        entry = Entry(render(item), kind, item)
        before = copy.deepcopy(self.world)
        try:
            cls = type(item)
            if self.world.has(cls, item.id):
                changes = {name: value for name, value in facts(item) if name in cls.__object_cases__.stored or name in cls.__object_cases__.refs}
                self.world.update(self.world.get(cls, item.id), **changes)
            else:
                self.world.add(item)
        except Refused as refusal:
            self.world.restore(before)
            self._refused(entry, refusal)
        except (ObjectCasesError, KeyError) as e:
            self.world.restore(before)
            entry.ok, entry.message = False, (e.message if isinstance(e, ObjectCasesError) else str(e).strip("'"))
        return self._record(entry)

    def _operate(self, op: Operation) -> Entry:
        entry = Entry(render(op), "when", op)
        before = copy.deepcopy(self.world)
        try:
            if self.actor is not None and not isinstance(op.actor, self.actor):
                raise ObjectCasesError(f"{type(op.actor).__name__} is not the actor ({self.actor.__name__} is)")
            actor = self.world.get(type(op.actor), op.actor.id)
            cls = type(op.target)
            if op.op == "create":
                for name in op.fields:
                    op.target._assign(name, op.fields[name])
                self.world.create(actor, op.target)
            elif op.op == "edit":
                target = self.world.get(cls, op.target.id)
                changes = {name: value for name, value in facts(op.target) if name in cls.__object_cases__.stored or name in cls.__object_cases__.refs}
                self.world.edit(actor, target, **changes, **op.fields)
            elif op.op == "archive":
                self.world.archive(actor, self.world.get(cls, op.target.id))
            elif op.op == "delete":
                self.world.delete(actor, self.world.get(cls, op.target.id))
            else:
                target = self.world.get(cls, op.target.id)
                fn = getattr(cls, op.op, None)
                if not isinstance(fn, Action):
                    raise ObjectCasesError(f"{cls.__name__} has no action '{op.op}'")
                fn(target, self.world, actor, **op.fields)
        except Refused as refusal:
            self.world.restore(before)       # the refused input stays in the log
            self._refused(entry, refusal)
        except (ObjectCasesError, KeyError, TypeError) as e:
            self.world.restore(before)
            entry.ok, entry.message = False, (e.message if isinstance(e, ObjectCasesError) else str(e).strip("'"))
        return self._record(entry)

    def _refused(self, entry: Entry, refusal: Refused) -> None:
        entry.refused, entry.message, entry.since = True, str(refusal), getattr(refusal, "since", None)
        self.pending = entry

    def _check(self, item: Entity) -> Entry:
        entry = Entry("then(" + render(item) + ")", "then", item)
        cls = type(item)
        try:
            obj = self.world.get(cls, item.id)
        except KeyError as e:
            entry.ok, entry.message = False, str(e).strip("'")
            return self._record(entry)
        for name, expected in facts(item):
            if name in cls.__object_cases__.refs:
                actual = getattr(obj, f"{name}_id")
                expected = None if expected is None else expected.id
            else:
                actual = getattr(obj, name)
                if callable(actual) and name not in cls.__object_cases__.stored:
                    actual = actual()
                expected = coerce_like(expected, actual)
            ok = actual == expected
            if isinstance(actual, Entity):
                ok = isinstance(expected, Entity) and actual == expected
            entry.checks.append({"name": name, "expected": json_value(expected), "actual": json_value(actual), "ok": ok})
        entry.ok = all(c["ok"] for c in entry.checks)
        if not entry.ok:
            entry.message = "; ".join(f"{c['name']} is {python_value(c['actual'])}, not {python_value(c['expected'])}"
                                      for c in entry.checks if not c["ok"])
        return self._record(entry)

    def _check_output(self, out: Output) -> Entry:
        """The last input was refused, to this actor, with this message, and changed nothing."""
        entry = Entry("then(" + render(out) + ")", "then", out)
        pending, self.pending = self.pending, None
        told = pending is not None and isinstance(pending.item, Operation) and pending.item.actor == out.actor
        actual = pending.message if told else None
        entry.checks.append({"name": "output", "expected": out.message, "actual": actual, "ok": actual == out.message})
        if pending is not None:
            pending.stated = True
            entry.checks.append({"name": "no object changed", "expected": [], "actual": sorted(pending.changed),
                                 "ok": not pending.changed})
        entry.ok = all(c["ok"] for c in entry.checks)
        if not entry.ok:
            if actual is None:
                entry.message = f"nothing was output to {actor_text(out.actor)}"
            elif actual != out.message:
                entry.message = f"{actor_text(out.actor)} was told {actual!r}, not {out.message!r}"
            else:
                entry.message = "objects changed: " + ", ".join(sorted(pending.changed))
        return self._record(entry)

    def _check_expr(self, value: Any, text: str, frame=None) -> Entry:
        """``then(order.unread_for(erik, None) == 1)``: the expression must be true."""
        entry = Entry(f"then({text})", "then", text)
        ok = bool(value)
        entry.checks.append({"name": text, "expected": True, "actual": json_value(value) if isinstance(value, (bool, int, float, str, type(None))) else str(value), "ok": ok})
        if not ok:
            entry.message = f"{text} is false"
            try:
                node = ast.parse(text, mode="eval").body
                if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq) and frame is not None:
                    left = ast.get_source_segment(text, node.left)
                    right = ast.get_source_segment(text, node.comparators[0])
                    actual = eval(left, frame.f_globals, frame.f_locals)
                    entry.message = f"{left} is {python_value(actual)}, not {right}"
            except Exception:
                pass
        entry.ok = ok
        return self._record(entry)


def coerce_like(expected: Any, actual: Any) -> Any:
    """An expected value written as text, as the type of the actual one."""
    if isinstance(actual, enum.Enum) and isinstance(expected, str):
        for member in type(actual):
            if member.name == expected or member.value == expected:
                return member
    if isinstance(actual, date) and not isinstance(actual, datetime) and isinstance(expected, str):
        return date.fromisoformat(expected)
    if isinstance(actual, datetime) and isinstance(expected, str):
        return datetime.fromisoformat(expected)
    return expected


# ---------------------------------------------------------------------------- snapshots

def snapshot(world: World) -> list[dict]:
    """Every object of the world as plain data: fields (references as ``{"ref", "id"}``),
    derived values, the lifecycle state and stage, parts and parent."""
    out = []
    for obj in world.objects():
        cls = type(obj)
        fields: dict[str, Any] = {}
        for name in field_names(cls):
            if name in cls.__object_cases__.refs:
                rid = getattr(obj, f"{name}_id")
                fields[name] = None if rid is None else {"ref": cls.__object_cases__.refs[name].target.__name__, "id": rid}
            else:
                fields[name] = json_value(getattr(obj, name))
        derived: dict[str, Any] = {}
        lc = cls.__object_cases__.lifecycle
        for name in sorted(cls.__object_cases__.derived):
            if lc is not None and name in (lc.name, "stage"):
                continue
            try:
                v = getattr(obj, name)
                derived[name] = json_value(v() if callable(v) else v)
            except Exception as e:   # a rule that cannot be read on this object
                derived[name] = f"error: {e}"
        lifecycle = None
        if lc is not None:
            lifecycle = {"state": getattr(obj, lc.name).value}
            if lc.exits:
                lifecycle["stage"] = obj.stage.value
        parts = {p.name: [c.id for c in getattr(obj, p.name)] for p in cls.__object_cases__.parts.values()}
        parent = None
        for decl in cls.__object_cases__.refs.values():
            if decl.is_parent:
                parent = {"type": decl.target.__name__, "id": getattr(obj, f"{decl.name}_id")}
        out.append({"type": cls.__name__, "id": obj.id, "fields": fields, "derived": derived,
                    "lifecycle": lifecycle, "parts": parts, "parent": parent})
    return out


def field_names(cls: type) -> list[str]:
    """The stored fields in declaration order, a reference under its own name."""
    import dataclasses
    out = []
    for f in dataclasses.fields(cls):
        if f.metadata.get("ref"):
            out.append(f.metadata["ref"])
        else:
            out.append(f.name)
    return out


def diff(before: list[dict], after: list[dict]) -> dict[str, dict]:
    """What changed between two snapshots: created and deleted objects, and for updated ones
    the names (fields, references, lifecycle, derived values) whose value differs."""
    key = lambda o: f"{o['type']} {o['id']}"
    old = {key(o): o for o in before}
    changed: dict[str, dict] = {}
    for o in after:
        k = key(o)
        if k not in old:
            changed[k] = {"kind": "created", "names": []}
            continue
        prev = old[k]
        names = [f for f in o["fields"] if o["fields"][f] != prev["fields"].get(f)]
        names += [d for d in o["derived"] if o["derived"][d] != prev["derived"].get(d)]
        if o["lifecycle"] != prev["lifecycle"]:
            names += [name for name in ("state", "stage")
                      if (o["lifecycle"] or {}).get(name) != (prev["lifecycle"] or {}).get(name)]
        if names:
            changed[k] = {"kind": "updated", "names": names}
    seen = {key(o) for o in after}
    for k in old:
        if k not in seen:
            changed[k] = {"kind": "deleted", "names": []}
    return changed


# ---------------------------------------------------------------------------- running an example

@dataclass
class Result:
    title: str
    doc: str
    owner: str | None
    ok: bool
    failures: list[str]
    entries: list[Entry]
    world: World

    @property
    def steps(self) -> list[dict]:
        """The entries grouped by consecutive kind, as the example reads."""
        groups: list[dict] = []
        for e in self.entries:
            if not groups or groups[-1]["kind"] != e.kind:
                groups.append({"kind": e.kind, "items": []})
            groups[-1]["items"].append(e.as_dict())
        return groups

    def as_dict(self) -> dict:
        return {"title": self.title, "doc": self.doc, "object": self.owner, "ok": self.ok,
                "failures": self.failures, "steps": self.steps}


def owner_of(entries: list[Entry]) -> str | None:
    """The object an example belongs to: the one its first operation acts on, else the first
    object built."""
    for e in entries:
        if e.kind == "when" and isinstance(e.item, (Operation, Entity)):
            return type(e.item.target if isinstance(e.item, Operation) else e.item).__name__
    for e in entries:
        if isinstance(e.item, Entity):
            return type(e.item).__name__
    return None


def run(ex: Example) -> Result:
    r = Run(strict=True, actor=actor_of(sys.modules[ex.module]))
    _current.append(r)
    try:
        ex.fn(r.world)
    except (Refused, ObjectCasesError, KeyError) as e:
        r.failures.append(e.message if isinstance(e, ObjectCasesError) else str(e).strip("'"))
    except AssertionError as e:
        line = next((f.lineno for f in reversed(traceback.extract_tb(e.__traceback__)) if f.filename == ex.file), None)
        text = str(e).splitlines()[0] if str(e) else ""
        r.failures.append(f"assertion failed{f' at line {line}' if line else ''}{': ' + text if text else ''}")
    finally:
        _current.pop()
    r.finish()
    return Result(ex.title, ex.doc, ex.of or owner_of(r.entries), not r.failures, r.failures, r.entries, r.world)


def actor_of(module) -> type | None:
    """The entity whose instances act: the type of the ``user`` parameter of the module's
    actions and guards, else a class named User."""
    import typing
    from object_cases.entity import entities_of
    for cls in entities_of(module):
        for _, fn in actions_of(cls):
            try:
                hints = typing.get_type_hints(fn.fn)
            except Exception:
                hints = {}
            user = hints.get("user")
            if isinstance(user, type) and issubclass(user, Entity):
                return user
    return next((cls for cls in entities_of(module) if cls.__name__ == "User"), None)


__all__ = ["example", "given", "when", "then", "run", "examples_of", "Run", "Entry", "Result", "REGISTRY",
           "render", "python_value", "snapshot", "diff", "flatten", "implied_reference", "actor_of", "title_of", "title_from_name",
           "OPERATIONS"]
