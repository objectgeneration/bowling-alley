"""Reading a program's Python as text for the page and the Studio: docstrings, the source of a
lambda or a function body, enum member comments, and type annotations as names."""
from __future__ import annotations

import ast
import dataclasses
import enum
import inspect
import re
import textwrap
import types
import typing
from typing import Any, Callable


# ---------------------------------------------------------------------------- docstrings

def doc_and_see(obj: Any) -> tuple[str, list[str]]:
    """A docstring as one paragraph, with its ``See: …`` lines taken out as references. An
    entity class without its own docstring has none (``dataclass()`` writes one otherwise)."""
    raw = inspect.getdoc(obj) if obj is not None else None
    model = obj.__dict__.get("__object_cases__") if isinstance(obj, type) else None
    if not raw or (model is not None and not model.documented):
        return "", []
    see: list[str] = []
    lines: list[str] = []
    for line in raw.splitlines():
        m = re.match(r"\s*See:\s*(.+)", line)
        if m:
            see += [s.strip() for s in m.group(1).split(",")]
        else:
            lines.append(line)
    text = " ".join(" ".join(lines).split())
    return text, see


def member_docs(enum_type: type) -> dict[str, str]:
    """A member's description is the comment after it: ``placed = "placed"  # being made``."""
    try:
        source = inspect.getsource(enum_type)
    except (OSError, TypeError, SyntaxError):   # a SyntaxError: the file on disk is mid-edit
        return {}
    docs = {}
    for m in re.finditer(r"^\s*(\w+)\s*=\s*[^#\n]*#\s*(.+)$", source, re.M):
        docs[m.group(1)] = m.group(2).strip()
    return docs


# ---------------------------------------------------------------------------- types

def unwrap(t: Any) -> tuple[Any, bool]:
    """``X | None`` -> (X, True); anything else -> (it, False)."""
    if typing.get_origin(t) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(t) if a is not type(None)]
        if len(args) == 1:
            return args[0], True
    return t, False


def type_name(t: Any) -> str:
    t, _ = unwrap(t)
    if typing.get_origin(t) is not None and typing.get_args(t):
        inner = typing.get_args(t)[0]
        t = inner if isinstance(inner, type) else t
    if isinstance(t, type):
        return t.__name__
    return str(t)


def enum_values(t: Any) -> list[str] | None:
    t, _ = unwrap(t)
    if isinstance(t, type) and issubclass(t, enum.Enum):
        return [m.name for m in t]
    return None


def default_text(f: dataclasses.Field) -> str | None:
    if f.default is dataclasses.MISSING or f.default is None:
        return None
    from object_cases.examples import python_value
    return python_value(f.default)


def hints_of(fn: Callable) -> dict[str, Any]:
    try:
        return typing.get_type_hints(fn)
    except Exception:
        return {}


# ---------------------------------------------------------------------------- source text

def lambda_text(fn: Callable, nth: int = 0) -> str:
    """The body of the ``nth`` lambda on the line a lambda was written on, as text; ``…``
    when it cannot be read (built from text, or spanning lines)."""
    try:
        lines, _ = inspect.getsourcelines(fn)
    except (OSError, TypeError, SyntaxError):
        return "…"
    line = lines[0]
    starts = [m.end() for m in re.finditer(r"\blambda\b[^:]*:", line)]
    if nth >= len(starts):
        return "…"
    i, depth = starts[nth], 0
    out = []
    while i < len(line):
        c = line[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif c == "," and depth == 0:
            break
        elif c == "\n":
            break
        out.append(c)
        i += 1
    return "".join(out).strip() or "…"


def lambda_texts(fns: list[Callable]) -> list[str]:
    """The text of each lambda, those sharing a line told apart by their order."""
    seen: dict[int, int] = {}
    out = []
    for fn in fns:
        line = getattr(getattr(fn, "__code__", None), "co_firstlineno", -1)
        out.append(lambda_text(fn, seen.get(line, 0)))
        seen[line] = seen.get(line, 0) + 1
    return out


def body_lines(fn: Callable) -> list[str]:
    """The statements of a function, without its def line, decorators and docstring."""
    try:
        source = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError, SyntaxError):
        return ["…"]
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ["…"]
    node = tree.body[0]
    body = node.body if hasattr(node, "body") else []
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    lines = source.splitlines()
    if not body:
        return ["…"]
    start, end = body[0].lineno - 1, body[-1].end_lineno
    return textwrap.dedent("\n".join(lines[start:end])).splitlines()
