"""The interactive session behind Object Cases Studio: a program (its models module and its examples
module, imported from their files), a World, and a transcript of the steps taken in it, each
a line of example source.

A step is a Python expression evaluated in the examples module's namespace, exactly what an
example function would say (``User(201).send(Order(10), contents="…")``, a literal, or
``then(Order(10, status="sent"))``), so what happens here is what the example does. The
transcript can be replayed (after a file changed on disk) and written into the examples
module as an ``@example`` function, which is how an interactive run becomes spec and test."""
from __future__ import annotations

import copy
import importlib
import json
import linecache
import re
import sys
import traceback
import types
from pathlib import Path

from object_cases.describe import describe, describe_enum
from object_cases.entity import Entity, Operation, Output, Refused, actions_of, entities_of, enums_of
from object_cases.metamodel import MODEL
from object_cases.errors import ObjectCasesError
from object_cases.examples import Entry, Run, actor_of, examples_of, facts, forget, python_value, render, run, title_from_name
from object_cases.log import as_example
from object_cases.log import read as read_log
from object_cases.runtime import World


def package_of(path: Path) -> str | None:
    """The dotted name of the package a file lies in, when that package is importable as it
    is (every directory up to the top has an ``__init__.py`` and the top is found on the
    path); None for a file on its own."""
    import importlib.util
    path = Path(path).resolve()
    parts: list[str] = []
    directory = path.parent
    while (directory / "__init__.py").exists():
        parts.insert(0, directory.name)
        directory = directory.parent
    if not parts:
        return None
    try:
        spec = importlib.util.find_spec(parts[0])
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations or str(directory / parts[0]) not in [str(Path(p).resolve()) for p in spec.submodule_search_locations]:
        return None
    return ".".join(parts)


def program_path(path: Path) -> Path:
    """A program is a ``models.py`` or a ``models/`` package of files; its ``__init__.py``
    names the package."""
    path = Path(path)
    return path.parent if path.name == "__init__.py" else path


class Session:
    def __init__(self, models: Path, examples: Path | None = None, log: Path | None = None):
        models = program_path(models)
        self.paths = {"models": models, "examples": Path(examples) if examples else examples_path_for(models)}
        self.log_path = Path(log) if log else None
        self.sources: dict[str, str] = {}
        self.mtimes: dict[str, float] = {}
        self.modules: dict[str, types.ModuleType] = {}
        self.namespace: dict = {}
        self.run = Run()
        self.error: ObjectCasesError | None = None
        self.example_results: dict[str, dict] = {}
        self._package = f"object_cases_studio_{abs(hash(str(self.paths['models'].resolve())))}"
        self._registry_backup: dict = {}
        self._own: set[str] = set()   # the module names this session loaded under their own package
        self.load()
        if self.log_path is not None and self.log_path.exists():
            self.load_log(self.log_path)

    # ------------------------------------------------------------------ loading
    def load(self, text: str | None = None, which: str = "models") -> ObjectCasesError | None:
        """Import the two files (after writing ``text`` to one of them, when given) and replay
        the transcript. Returns the error, if any; the previous program stays in use then, so
        the page keeps working while the source is being fixed."""
        if text is not None:
            self.files()[which].write_text(text)
        if not self.paths["examples"].exists():
            self.paths["examples"].write_text(EXAMPLES_TEMPLATE.format(models=self.paths["models"].stem))
        files = self.files()
        self.sources = {which: path.read_text() for which, path in files.items()}
        self.mtimes = {which: path.stat().st_mtime for which, path in files.items()}
        try:
            modules = self._import()
        except ObjectCasesError as e:
            self.error = e
            return e
        self.error = None
        self.modules = modules
        from object_cases.examples import REGISTRY
        self._registry_backup = {name: list(REGISTRY.get(name, [])) for name in (modules["examples"].__name__,)}
        self.namespace = {**self.classes(), **vars(modules["examples"]), "__builtins__": __builtins__}
        self.example_results = {}
        for ex in examples_of(modules["examples"]):
            result = run(ex)
            self.example_results[ex.title] = {"ok": result.ok, "failures": result.failures, "object": result.owner}
        self.replay([e.text for e in self.run.entries])
        return None

    def files(self) -> dict[str, Path]:
        """The program's source files by the name the page edits them under: ``models`` (the
        file, or a package's ``__init__.py``), each other file of a package as
        ``models/<file>``, and ``examples``."""
        models = self.paths["models"]
        if not models.is_dir():
            return {"models": models, "examples": self.paths["examples"]}
        return {"models": models / "__init__.py",
                **{f"models/{p.name}": p for p in sorted(models.glob("*.py")) if p.name != "__init__.py"},
                "examples": self.paths["examples"]}

    def _import(self) -> dict[str, types.ModuleType]:
        """The two files as modules: under their own package when they lie in one (a program
        of the domain, ``domain.production.models``, so the classes other packages refer to
        by name are the ones loaded here), else of one synthetic package, so the examples file
        can say ``from .models import *`` whatever directory it lives in. Compiled from the
        text on disk every time (no bytecode cache: an edit within the same second must be
        seen). A package's other files are imported by its ``__init__.py``, afresh each time.
        On an error the modules loaded before stay in place, so the page keeps working."""
        package = package_of(self.paths["models"])
        if package is not None and any(f"{package}.{path.stem}" in sys.modules and f"{package}.{path.stem}" not in self._own
                                       for path in self.paths.values()):
            package = None   # imported by someone else already: a private copy, as for a file on its own
        package = package or self._package
        pkg = sys.modules.get(package) if package != self._package else types.ModuleType(self._package)
        if package == self._package:
            pkg.__path__ = [str(self.paths["models"].parent)]
        names = {which: f"{package}.{path.stem}" for which, path in self.paths.items()}
        stale = [name for name in sys.modules if name.startswith(names["models"] + ".")]
        previous = {name: sys.modules.get(name) for name in [package] + list(names.values()) + stale}
        for name in stale:
            del sys.modules[name]
        files = [str(p) for p in self.files().values()]
        if package == self._package:
            sys.modules[self._package] = pkg
        modules = {}
        try:
            for which in ("models", "examples"):
                path, name = self.files()[which], names[which]
                forget(name)
                module = types.ModuleType(name)
                module.__file__ = str(path)
                module.__package__ = package
                if path.name == "__init__.py":
                    module.__path__ = [str(path.parent)]
                    module.__package__ = name
                sys.modules[name] = module
                for file in files:
                    linecache.cache.pop(file, None)     # inspect.getsource reads the new text
                importlib.invalidate_caches()
                try:
                    exec(compile(self.sources[which], str(path), "exec"), module.__dict__)
                except SyntaxError as e:
                    raise ObjectCasesError(f"{e.msg}", e.lineno, e.filename or str(path)) from None
                except ObjectCasesError as e:
                    file, line = self._frame_in(files, e)
                    raise ObjectCasesError(e.message, e.line or line, file or str(path)) from None
                except Exception as e:
                    file, line = self._frame_in(files, e)
                    raise ObjectCasesError(f"{type(e).__name__}: {e}", line, file or str(path)) from None
                modules[which] = module
                if package != self._package:
                    self._own.add(name)
                if pkg is not None:
                    setattr(pkg, path.stem, module)
        except ObjectCasesError:
            for name in [n for n in sys.modules if n.startswith(names["models"] + ".") and n not in previous]:
                del sys.modules[name]    # a package's file imported by the failed attempt
            for name, module in previous.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
            for which, name in names.items():
                forget(name)
                if which in self.modules:
                    from object_cases.examples import REGISTRY
                    REGISTRY[name] = self._registry_backup.get(name, [])
            raise
        return modules

    @staticmethod
    def _frame_in(files: list[str], e: BaseException) -> tuple[str | None, int | None]:
        """The file and line of the program where the error was raised, the latest first."""
        frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename in files]
        return (frames[-1].filename, frames[-1].lineno) if frames else (None, None)

    def reload_if_changed(self) -> bool:
        files = self.files()
        if files.keys() != self.mtimes.keys() or any(p.exists() and p.stat().st_mtime != self.mtimes[w] for w, p in files.items()):
            self.load()
            return True
        return False

    @property
    def models(self) -> types.ModuleType:
        return self.modules["models"]

    # ------------------------------------------------------------------ running steps
    def reset(self, keep_given: bool = False) -> None:
        kept = [e.text for e in self.run.entries if keep_given and e.kind == "given"]
        self.replay(kept)

    def replay(self, texts: list[str]) -> None:
        self.run = Run(actor=self._actor())
        for text in texts:
            self.step(text)

    @property
    def transcript(self) -> list[Entry]:
        return self.run.entries

    def step(self, text: str, kind: str | None = None) -> Entry:
        """Run one line of example source against the world and record it. A then-object is
        typed as ``then(Order(10, …))`` or with the prefix ``then``; a bare literal is a given
        while nothing has happened yet, else an update."""
        if not self.modules:
            raise RuntimeError("no program loaded")
        text = text.strip()
        m = re.match(r"^then\s+(?!\()(.*)$", text)
        if m:
            text = f"then({m.group(1)})"
        from object_cases import examples as dsl
        before = len(self.run.entries)
        dsl._current.append(self.run)
        self.run.text_hint = text
        self.namespace["w"] = self.run.world         # as in an example: w[Order, 10] is the live object
        try:
            value = eval(text, self.namespace)      # a name bound by ``:=`` stays in the namespace
            if len(self.run.entries) == before:
                if isinstance(value, (Entity, Operation, Output)):
                    self.run.auto(value, kind)
                else:
                    raise ObjectCasesError(f"not a step: {text}")
        except SyntaxError as e:
            return self._failed(text, f"syntax: {e.msg}")
        except ObjectCasesError as e:
            return self._failed(text, e.message)
        except Refused as e:
            return self._failed(text, f"refused: {e}")
        except Exception as e:  # a NameError for an unknown object, a TypeError for a bad call
            return self._failed(text, f"{type(e).__name__}: {e}")
        finally:
            dsl._current.pop()
            self.run.text_hint = None
        new = self.run.entries[before:]
        if not new:
            return self._failed(text, f"not a step: {text}")
        return new[-1]

    def _failed(self, text: str, message: str) -> Entry:
        entry = Entry(text, "when", None, ok=False, message=message)
        entry.snapshot = self.run.entries[-1].snapshot if self.run.entries else []
        self.run.entries.append(entry)
        return entry

    # ------------------------------------------------------------------ examples
    def examples(self) -> list[dict]:
        out = []
        for ex in examples_of(self.modules["examples"]):
            r = self.example_results.get(ex.title, {})
            out.append({"object": r.get("object"), "title": ex.title, "doc": ex.doc, "line": ex.line,
                        "result": {"ok": r["ok"], "failures": r["failures"]} if r else None})
        return out

    def run_example(self, title: str, adopt: bool = False) -> dict:
        """Replay one example in a fresh world; with ``adopt`` that world and its steps become
        the live session, so the person can carry on from where the example ends."""
        ex = next((e for e in examples_of(self.modules["examples"]) if e.title == title), None)
        if ex is None:
            raise ValueError(f"no example {title!r}")
        result = run(ex)
        self.example_results[title] = {"ok": result.ok, "failures": result.failures, "object": result.owner}
        if adopt:
            self.run = Run()
            self.run.entries = result.entries
            self.run.world = result.world
        return result.as_dict()

    def run_examples(self) -> list[dict]:
        return [self.run_example(ex.title) for ex in examples_of(self.modules["examples"])]

    def example_text(self, title: str, doc: str = "") -> str:
        """The transcript as an ``@example`` function: the objects of a given group nested under
        the object they refer to, pinned facts of one object merged into one then-object, the
        output of a refused input stated (written for it when nobody pinned it)."""
        groups: list[tuple[str, list[Entry]]] = []
        for e in self.run.entries:
            if not e.ok or e.item is None:
                continue
            if not groups or groups[-1][0] != e.kind or e.kind == "when":
                groups.append((e.kind, []))
            groups[-1][1].append(e)
            if e.refused and not e.stated and isinstance(e.item, Operation):
                groups.append(("then", [Entry(f"then({render(Output(e.item.actor, e.message))})", "then",
                                              Output(e.item.actor, e.message))]))
        if not any(k == "then" for k, _ in groups):
            raise ValueError("pin at least one fact (a then-object) before saving an example")
        lines = ["@example", f"def {function_name(title)}(w):"] + ([f'    """{doc}"""'] if doc else [])
        for kind, entries in groups:
            if kind == "when":
                lines.append(f"    when({entries[0].text})")
            elif kind == "then":
                objects = [e.item for e in entries if isinstance(e.item, Entity)]
                if objects:
                    lines += nest(merge_then(objects), kind, 4)
                for e in entries:
                    if isinstance(e.item, Output):
                        lines.append(f"    then({render(e.item)})")
                    elif isinstance(e.item, str):
                        lines.append(f"    then({e.item})")
            else:
                lines += nest([e.item for e in entries], kind, 4)
        return "\n".join(lines) + "\n"

    def example_owner(self) -> str:
        from object_cases.examples import owner_of
        owner = owner_of(self.run.entries)
        if owner is None:
            raise ValueError("nothing has happened yet")
        return owner

    def save_example(self, title: str, doc: str = "") -> str:
        """Append the transcript as an example to the examples file, reload and replay.
        Returns the object the example belongs to."""
        if not self.modules:
            raise RuntimeError("fix the error first")
        title = title_from_name(function_name(title))
        if any(ex.title == title for ex in examples_of(self.modules["examples"])):
            raise ValueError(f"there is already an example {title!r}")
        owner = self.example_owner()
        block = self.example_text(title, doc)
        source = self.sources["examples"].rstrip("\n") + "\n\n\n" + block
        texts = [e.text for e in self.run.entries]
        error = self.load(source, "examples")
        if error is not None:
            raise error
        self.replay(texts)
        return owner

    def pin_changes(self, index: int) -> list[Entry]:
        """Pin what step ``index`` changed, as then-objects: a created object with its set
        fields and lifecycle state, an updated one with the names that changed."""
        entry = self.run.entries[index]
        if entry.refused and isinstance(entry.item, Operation):
            self.run.pending = entry if not entry.stated else self.run.pending
            return [self.step(f"then({render(Output(entry.item.actor, entry.message))})")]
        by_key = {f"{o['type']} {o['id']}": o for o in entry.snapshot}
        classes = {c.__name__: c for c in entities_of(self.models)}
        pinned = []
        for key, change in entry.changed.items():
            if change["kind"] == "deleted" or key not in by_key:
                continue
            o = by_key[key]
            cls = classes[o["type"]]
            lc = cls.__object_cases__.lifecycle
            if change["kind"] == "updated":
                names = change["names"]
            else:
                names = [n for n, v in o["fields"].items() if n != "id" and v not in (None, False)] + (["state"] if lc else [])
            parts = []
            for name in names:
                if name in o["fields"]:
                    parts.append(f"{name}={python_value(o['fields'][name])}")
                elif name in o["derived"]:
                    parts.append(f"{name}={python_value(o['derived'][name])}")
                elif name == "state" and lc:
                    parts.append(f"{lc.name}={python_value(o['lifecycle']['state'])}")
                elif name == "stage" and lc:
                    parts.append(f"stage={python_value(o['lifecycle']['stage'])}")
            if parts:
                pinned.append(self.step(f"then({o['type']}({o['id']}, {', '.join(parts)}))"))
        return pinned

    # ------------------------------------------------------------------ the runtime log
    def classes(self) -> dict[str, type]:
        """Every entity a log or the world may name: the program's own, then the rest of the
        package the file lies in (a domain of several packages shares one world), then any
        entity loaded; a sample program's Order never stands in for the domain's."""
        home = (package_of(self.paths["models"]) or "").split(".")[0]
        top = self.models.__name__.split(".")[0]
        return {**MODEL.by_name, **MODEL.by_package.get(home, {}), **MODEL.by_package.get(top, {}),
                **{c.__name__: c for c in entities_of(self.models)}}

    def load_log(self, path: Path) -> list[Entry]:
        """Replay a runtime log as steps of the transcript: what happened, ready to be pinned,
        changed and saved as an example."""
        classes = self.classes()
        out = []
        for line in as_example(read_log(path), classes):
            entry = self.step(line)
            entry.origin = "log"
            out.append(entry)
        return out

    def log_text(self) -> str:
        """The inputs the live world received, as a log file (JSON lines)."""
        return "".join(e.to_json() + "\n" for e in self.run.world.log)

    # ------------------------------------------------------------------ the view
    def state(self) -> dict:
        models = self.models
        return {
            "file": str(self.paths["models"]),
            "files": {w: str(p) for w, p in self.files().items()},
            "log": str(self.log_path) if self.log_path else None,
            "sources": dict(self.sources),
            "mtime": max(self.mtimes.values()),
            "error": {"message": self.error.message, "line": self.error.line, "file": self.error.filename} if self.error else None,
            "actor": self._actor().__name__ if self._actor() else None,
            "actors": [f"{type(a).__name__} {a.id}" for a in self._actors()],
            "types": {name: describe(cls) for name, cls in self.classes().items()},
            "enums": {e.__name__: [m.name for m in e] for e in enums_of(models)},
            "objects": self._objects(),
            "transcript": [e.as_dict() for e in self.run.entries],
            "examples": self.examples(),
        }

    def _actor(self) -> type | None:
        return actor_of(self.models)

    def _actors(self) -> list:
        actor = self._actor()
        if actor is None:
            return []
        return sorted(self.run.world.all(actor), key=lambda a: a.id)

    def _objects(self) -> list[dict]:
        from object_cases.examples import snapshot
        out = snapshot(self.run.world)
        classes = self.classes()
        for o in out:
            o["allowed"] = self._allowed(classes[o["type"]], self.run.world.get(classes[o["type"]], o["id"]))
        return out

    def _allowed(self, cls: type, obj) -> dict:
        """What each actor in the world may do to this object right now, by trying it on a
        copy: None when allowed, else the refusal message. Keyed by ``"User 201"``."""
        ops = ["edit"] + (["archive"] if "is_archived" in cls.__object_cases__.stored else []) + [name for name, _ in actions_of(cls)]
        result: dict[str, dict] = {}
        for actor in self._actors():
            key = f"{type(actor).__name__} {actor.id}"
            result[key] = {}
            for op in ops:
                world = copy.deepcopy(self.run.world)
                target = world.get(cls, obj.id)
                user = world.get(type(actor), actor.id)
                try:
                    if op == "edit":
                        world.edit(user, target)
                    elif op == "archive":
                        world.archive(user, target)
                    else:
                        getattr(target, op)(world, user)
                except Refused as refusal:
                    result[key][op] = str(refusal)
                except Exception as e:
                    result[key][op] = f"{type(e).__name__}: {e}"
                else:
                    result[key][op] = None
        return result


# ---------------------------------------------------------------------------- writing examples

def merge_then(items: list[Entity]) -> list[Entity]:
    """Pinned facts about one object, in one then-object (a later pin of the same name wins)."""
    merged: dict[tuple[str, int], Entity] = {}
    for it in items:
        key = (type(it).__name__, it.id)
        if key not in merged:
            merged[key] = type(it)(it.id)
        target = merged[key]
        for name, value in facts(it):
            if name in type(it).__object_cases__.refs or name in type(it).__object_cases__.stored:
                target._assign(name, value)
            else:
                target.__dict__["_object_cases_expect"][name] = value
            target.__dict__["_object_cases_explicit"] = [n for n in target.explicit if n != name] + [name]
    return list(merged.values())


def nest(items: list[Entity], kind: str, indent: int) -> list[str]:
    """Literals as example source: each under the object its reference points to when that
    object is in the same group (its parent first, else a unique reference), the implied
    reference left out."""
    from object_cases.examples import implied_reference
    present = {(type(it).__name__, it.id) for it in items}
    parent_of: dict[tuple[str, int], tuple[str, int]] = {}
    implied: dict[tuple[str, int], str] = {}
    for it in items:
        cls = type(it)
        key = (cls.__name__, it.id)
        ordered = sorted(cls.__object_cases__.refs.values(), key=lambda d: not d.is_parent)
        for decl in ordered:
            value = getattr(it, decl.name) if decl.name in it.explicit else None
            if not isinstance(value, Entity):
                continue
            target = (type(value).__name__, value.id)
            if target not in present or target == key:
                continue
            try:
                if implied_reference(cls, type(value)) != decl.name:
                    continue
            except ObjectCasesError:
                continue
            parent_of[key], implied[key] = target, decl.name
            break
    for k in list(parent_of):            # no cycles: a node whose ancestors lead back to it stays a root
        seen, cur = set(), k
        while cur in parent_of and cur not in seen:
            seen.add(cur)
            cur = parent_of[cur]
        if cur in seen:
            parent_of.pop(k)
    children: dict[tuple[str, int] | None, list[Entity]] = {}
    for it in items:
        children.setdefault(parent_of.get((type(it).__name__, it.id)), []).append(it)

    def emit(it: Entity, depth: int, last: bool) -> list[str]:
        key = (type(it).__name__, it.id)
        pad = " " * (indent + 4 * (depth + 1))
        kids = children.get(key, [])
        head = pad + render(it, drop=implied.get(key))
        if not kids:
            return [head + ("" if last else ",")]
        lines = [head + "["]
        for i, kid in enumerate(kids):
            lines += emit(kid, depth + 1, i == len(kids) - 1)
        lines[-1] += "]" + ("" if last else ",")
        return lines

    roots = children.get(None, [])
    out = [" " * indent + f"{kind}("]
    for i, root in enumerate(roots):
        out += emit(root, 0, i == len(roots) - 1)
    out[-1] += ")"
    return out


def function_name(title: str) -> str:
    """An example's function name from its title: words joined by ``_``."""
    name = re.sub(r"[^0-9a-zA-Z]+", "_", title.strip().lower()).strip("_") or "example"
    return f"example_{name}" if name[0].isdigit() else name


def examples_path_for(models: Path) -> Path:
    """Where a program's examples live: ``examples.py`` beside ``models.py``, else
    ``<stem>_examples.py``."""
    if models.stem == "models":
        return models.with_name("examples.py")
    return models.with_name(f"{models.stem}_examples.py")


EXAMPLES_TEMPLATE = '''"""Examples of {models}.py: each is a scenario in the spec page, a test in the suite and a
step-by-step replay in the Studio."""
from object_cases import example, given, then, when

from .{models} import *
'''
