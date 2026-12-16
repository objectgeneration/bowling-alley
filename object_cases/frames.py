"""``python -m object_cases frames <examples.py> … [--base main]``: the examples a branch added
or edited, each drawn stepped, for the reader who does not run them.

Which examples: those whose function source differs from the same file on the base branch, or
that the base does not have; those the base has and the branch does not are named as removed.
``--only 'title|title'`` picks examples by title instead.

Each example is drawn as frames: the world after the given, then after every when, with every
object in every frame. Objects nest under their parent. What a step created or changed is
green; a value a then states is yellow, and where the example is red, the value the app gives
today is drawn struck through in red beside it. A red example is drawn up to its failing step.

It writes three files to ``--out`` (default ``frames/``):

- ``index.html``: the frames, one self-contained page, published as a private artifact;
- ``behaviour-changes.md``: the PR's Behaviour changes section: an alert naming the examples
  added, edited and removed (and linking ``--artifact``), then per example its given and, for
  every when, a ``diff`` block of only what it changed;
- ``behaviour-changes.txt``: the same text for a commit message.
"""
from __future__ import annotations

import ast
import html
import importlib
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from object_cases.examples import Entry, Example, Result, examples_of, run
from object_cases.entity import Entity, Output


# ---------------------------------------------------------------------------- choosing

def function_sources(text: str) -> dict[str, str]:
    """Every top-level function of a module, by name, as its source text (decorators included)."""
    tree = ast.parse(text)
    lines = text.splitlines()
    out = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            out[node.name] = "\n".join(lines[start - 1:node.end_lineno])
    return out


def base_text(path: Path, base: str) -> str | None:
    """The file as it is on the base branch, or None where the base has no such file."""
    rel = path.resolve().relative_to(repo_root(path))
    done = subprocess.run(["git", "show", f"{base}:{rel.as_posix()}"], cwd=repo_root(path),
                          capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def repo_root(path: Path) -> Path:
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path.resolve().parent,
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(out)


def module_of(path: Path):
    """The examples module at a path, imported under its dotted name from the working directory."""
    rel = path.resolve().relative_to(Path.cwd().resolve())
    name = ".".join(rel.with_suffix("").parts)
    if str(Path.cwd()) not in sys.path:
        sys.path.insert(0, str(Path.cwd()))
    return importlib.import_module(name)


@dataclass
class Changes:
    added: list[Example] = field(default_factory=list)
    edited: list[Example] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)      # titles

    @property
    def drawn(self) -> list[Example]:
        return self.added + self.edited


def title_from(name: str) -> str:
    from object_cases.examples import title_from_name
    return title_from_name(name)


def changed_examples(paths: list[Path], base: str | None, only: list[str] | None) -> Changes:
    """The examples to draw: by title when ``only`` names some, else those that differ from the base."""
    changes = Changes()
    for path in paths:
        module = module_of(path)
        examples = examples_of(module)
        if only:
            changes.edited += [ex for ex in examples if ex.title in only]
            continue
        compare(changes, examples, path.read_text(), base_text(path, base) if base else None)
    return changes


def compare(changes: Changes, examples: list[Example], now_text: str, old_text: str | None) -> None:
    """Sort a module's examples into added and edited against its text on the base, and name
    the base's examples it no longer has."""
    now = function_sources(now_text)
    old = function_sources(old_text) if old_text is not None else {}
    names = {ex.fn.__name__ for ex in examples}
    for ex in examples:
        name = ex.fn.__name__
        if name not in old:
            changes.added.append(ex)
        elif old[name] != now.get(name):
            changes.edited.append(ex)
    old_examples = [n for n, src in old.items() if src.lstrip().startswith("@example")]
    changes.removed += [title_from(n) for n in old_examples if n not in names]


# ---------------------------------------------------------------------------- frames

@dataclass
class Frame:
    """The world after one step, and what the thens that follow it state."""
    label: str                                       # the given, or the when's text
    kind: str                                        # given | when
    entry: Entry
    thens: list[Entry] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.entry.ok and all(t.ok for t in self.thens)

    def stated(self) -> dict[str, dict[str, dict]]:
        """What the thens state, per object key, per name: the expected and actual value."""
        out: dict[str, dict[str, dict]] = {}
        for t in self.thens:
            if isinstance(t.item, Entity):
                key = f"{type(t.item).__name__} {t.item.id}"
                for c in t.checks:
                    out.setdefault(key, {})[c["name"]] = c
        return out


def frames_of(result: Result) -> list[Frame]:
    """The given, then each when, each with the thens up to the next when; a red example stops
    at its first failing frame."""
    frames: list[Frame] = []
    givens = [e for e in result.entries if e.kind == "given"]
    for e in result.entries:
        if e.kind == "given":
            if not frames:
                frames.append(Frame("given", "given", e))
            frames[0].entry = e                     # the world after the last given
        elif e.kind == "when":
            frames.append(Frame(e.text, "when", e))
        else:
            if not frames:
                frames.append(Frame("given", "given", e))
            frames[-1].thens.append(e)
    if not givens and frames and frames[0].kind == "given":
        frames[0].entry = Entry("given", "given")
    for i, f in enumerate(frames):
        if not f.ok:
            return frames[:i + 1]
    return frames


def changed_of(frame: Frame, frames: list[Frame]) -> dict[str, dict]:
    """What the frame's step changed: for a when its own diff; for the given, nothing."""
    return frame.entry.changed if frame.kind == "when" else {}


def before_of(frame: Frame, frames: list[Frame]) -> list[dict]:
    i = frames.index(frame)
    return frames[i - 1].entry.snapshot if i > 0 else []


# ---------------------------------------------------------------------------- values as text

def show(value: Any) -> str:
    if isinstance(value, dict) and set(value) == {"ref", "id"}:
        return f"{value['ref']} {value['id']}"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {show(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(show(v) for v in value) + "]"
    if isinstance(value, str):
        return value
    return json.dumps(value)


def key(o: dict) -> str:
    return f"{o['type']} {o['id']}"


def values(o: dict, names: set[str]) -> list[tuple[str, Any, str]]:
    """The object's values to draw: set fields, the lifecycle state, and the derived values in
    ``names`` (those changed or stated); each with where it comes from."""
    out = [(n, v, "field") for n, v in o["fields"].items()
           if v is not None and n != "id" and not (o["parent"] and n == _parent_field(o))]
    if o["lifecycle"]:
        out.append(("status", o["lifecycle"]["state"], "state"))
    out += [(n, v, "derived") for n, v in o["derived"].items() if n in names]
    return out


def _parent_field(o: dict) -> str | None:
    for n, v in o["fields"].items():
        if isinstance(v, dict) and o["parent"] and v == {"ref": o["parent"]["type"], "id": o["parent"]["id"]}:
            return n
    return None


# ---------------------------------------------------------------------------- HTML

CSS = """
body{font:14px/1.45 system-ui,sans-serif;margin:0;background:#f5f5f4;color:#1c1917}
main{max-width:1200px;margin:0 auto;padding:24px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:18px;margin:32px 0 4px}
.doc{color:#57534e;margin:0 0 12px} .tag{font-size:12px;border-radius:4px;padding:1px 6px;margin-left:6px;vertical-align:2px}
.added{background:#dcfce7;color:#166534} .edited{background:#fef3c7;color:#92400e} .red{background:#fee2e2;color:#991b1b}
.frame{background:#fff;border:1px solid #e7e5e4;border-radius:8px;padding:12px 14px;margin:10px 0}
.frame.fail{border-color:#fca5a5}
.step{font-family:ui-monospace,monospace;font-size:13px;margin-bottom:8px}
.step b{font-family:system-ui;font-size:12px;text-transform:uppercase;color:#78716c;margin-right:8px}
.tree{display:flex;flex-wrap:wrap;gap:8px;align-items:flex-start}
.obj{border:1px solid #d6d3d1;border-radius:6px;background:#fafaf9;padding:6px 8px;min-width:120px}
.obj.created{border-color:#16a34a;background:#f0fdf4} .obj.updated{border-color:#16a34a}
.obj .name{font-weight:600;font-size:13px;margin-bottom:2px}
.obj table{border-collapse:collapse;font-size:12px} .obj td{padding:0 6px 0 0;vertical-align:top}
.obj td:first-child{color:#78716c} .derived td:first-child{font-style:italic}
.chg td:last-child{color:#15803d;font-weight:600}
.stated td:last-child{background:#fef08a} .wrong del{color:#dc2626;margin-left:6px}
.kids{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;align-items:flex-start}
.said{margin-top:8px;font-size:13px} .said .ok{background:#fef08a} .said .bad{color:#dc2626}
.refused{color:#b91c1c;font-size:13px;margin-bottom:6px}
.fails{color:#b91c1c;font-size:13px;margin:0 0 8px;padding-left:18px}
.legend{font-size:12px;color:#57534e} .legend span{padding:0 4px;margin-right:8px}
"""


def esc(s: Any) -> str:
    return html.escape(str(s))


def object_html(o: dict, by_parent: dict, changed: dict, stated: dict) -> str:
    k = key(o)
    change = changed.get(k, {})
    says = stated.get(k, {})
    names = set(change.get("names", [])) | set(says)
    rows = []
    for name, value, kind in values(o, names):
        cls = ["derived"] if kind == "derived" else []
        if name in change.get("names", []) or change.get("kind") == "created":
            cls.append("chg")
        cell = esc(show(value))
        check = says.get(name) or (says.get("status") if kind == "state" else None)
        if check is not None:
            cls.append("stated")
            if not check["ok"]:
                cls.append("wrong")
                cell = f"{esc(show(check['expected']))}<del>{esc(show(check['actual']))}</del>"
        rows.append(f"<tr class='{' '.join(cls)}'><td>{esc(name)}</td><td>{cell}</td></tr>")
    for name, check in says.items():          # a stated name the object does not draw (None, a ref)
        if name not in {r[0] for r in values(o, names)}:
            wrong = "" if check["ok"] else f"<del>{esc(show(check['actual']))}</del>"
            rows.append(f"<tr class='stated{' wrong' if wrong else ''}'><td>{esc(name)}</td>"
                        f"<td>{esc(show(check['expected']))}{wrong}</td></tr>")
    kids = by_parent.get(k, [])
    inner = "".join(object_html(c, by_parent, changed, stated) for c in kids)
    return (f"<div class='obj {change.get('kind', '')}'><div class='name'>{esc(k)}</div>"
            f"<table>{''.join(rows)}</table>" + (f"<div class='kids'>{inner}</div>" if inner else "") + "</div>")


def frame_html(frame: Frame, frames: list[Frame]) -> str:
    snap = frame.entry.snapshot
    keys = {key(o) for o in snap}
    by_parent: dict[str, list[dict]] = {}
    roots = []
    for o in snap:
        p = o["parent"]
        pk = f"{p['type']} {p['id']}" if p and p["id"] is not None else None
        if pk in keys:
            by_parent.setdefault(pk, []).append(o)
        else:
            roots.append(o)
    changed, stated = changed_of(frame, frames), frame.stated()
    tree = "".join(object_html(o, by_parent, changed, stated) for o in roots)
    refused = (f"<div class='refused'>refused: {esc(frame.entry.message)}</div>"
               if frame.entry.refused else
               (f"<div class='refused'>{esc(frame.entry.message)}</div>" if not frame.entry.ok else ""))
    said = []
    for t in frame.thens:
        if isinstance(t.item, Output):
            cls = "ok" if t.ok else "bad"
            said.append(f"<div class='said'><span class='{cls}'>{esc(t.text)}</span>"
                        + ("" if t.ok else f" — {esc(t.message)}") + "</div>")
        elif not isinstance(t.item, Entity):
            said.append(f"<div class='said'><span class='{'ok' if t.ok else 'bad'}'>{esc(t.text)}</span>"
                        + ("" if t.ok else f" — {esc(t.message)}") + "</div>")
        elif not t.ok and not t.checks:
            said.append(f"<div class='said'><span class='bad'>{esc(t.text)} — {esc(t.message)}</span></div>")
    label = "given" if frame.kind == "given" else "when"
    text = "" if frame.kind == "given" else esc(frame.label)
    return (f"<section class='frame{'' if frame.ok else ' fail'}'><div class='step'><b>{label}</b>{text}</div>"
            f"{refused}<div class='tree'>{tree}</div>{''.join(said)}</section>")


def page(changes: Changes, results: dict[str, Result], title: str) -> str:
    body = [f"<h1>{esc(title)}</h1>",
            "<p class='legend'><span class='chg' style='color:#15803d;font-weight:600'>changed by the step</span>"
            "<span style='background:#fef08a'>stated by a then</span>"
            "<span style='color:#dc2626;text-decoration:line-through'>what the app gives today</span></p>"]
    for kind, items in (("added", changes.added), ("edited", changes.edited)):
        for ex in items:
            r = results[ex.title]
            tags = f"<span class='tag {kind}'>{kind}</span>" + ("" if r.ok else "<span class='tag red'>red</span>")
            body.append(f"<h2>{esc(ex.title)}{tags}</h2>")
            if ex.doc:
                body.append(f"<p class='doc'>{esc(ex.doc)}</p>")
            if not r.ok:
                body.append("<ul class='fails'>" + "".join(f"<li>{esc(f)}</li>" for f in r.failures) + "</ul>")
            frames = frames_of(r)
            body += [frame_html(f, frames) for f in frames]
    if changes.removed:
        body.append("<h2>Removed</h2><ul>" + "".join(f"<li>{esc(t)}</li>" for t in changes.removed) + "</ul>")
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{esc(title)}</title>"
            f"<meta name='claude:search' content='A stepped drawing of the Given/When/Then examples a branch added or edited: the objects after each step, what each step changed, and what each example states. Like a test report drawn as object diagrams.'><meta name='viewport' content='width=device-width,initial-scale=1'><style>:root{{color-scheme:light}}{CSS}</style></head>"
            f"<body><main>{''.join(body)}</main></body></html>")


# ---------------------------------------------------------------------------- text for the PR

def object_line(o: dict, names: set[str] | None = None) -> str:
    vals = values(o, set(o["derived"]) if names is None else names)
    return f"{key(o)}  " + "  ".join(f"{n}={show(v)}" for n, v, _ in vals)


def diff_block(frame: Frame, frames: list[Frame]) -> list[str]:
    """Only what the step changed: a created object whole, an updated one name by name."""
    before = {key(o): o for o in before_of(frame, frames)}
    after = {key(o): o for o in frame.entry.snapshot}
    lines = []
    for k, change in frame.entry.changed.items():
        if change["kind"] == "created":
            lines.append("+ " + object_line(after[k], set()))
        elif change["kind"] == "deleted":
            lines.append("- " + object_line(before[k], set()))
        else:
            old, new = before[k], after[k]
            for n in change["names"]:
                pick = lambda o: (o["lifecycle"] or {}).get(n) if n in ("state", "stage") else \
                    o["fields"].get(n, o["derived"].get(n))
                name = "status" if n == "state" else n
                lines.append(f"- {k}  {name}={show(pick(old))}")
                lines.append(f"+ {k}  {name}={show(pick(new))}")
    if frame.entry.refused:
        lines.append(f"! refused: {frame.entry.message}")
    return lines or ["  (nothing changed)"]


def given_lines(frame: Frame) -> list[str]:
    return [object_line(o, set()) for o in frame.entry.snapshot]


def behaviour_changes(changes: Changes, results: dict[str, Result], artifact: str | None, markdown: bool) -> str:
    def names(items):
        return ", ".join(f"*{x}*" if markdown else x for x in items) or "none"
    link = f" Drawing: {artifact}" if artifact else ""
    if markdown:
        out = ["> [!NOTE]",
               f"> Added: {names(e.title for e in changes.added)}. Edited: {names(e.title for e in changes.edited)}."
               f" Removed: {names(changes.removed)}.{link}", ""]
    else:
        out = [f"Added: {names(e.title for e in changes.added)}",
               f"Edited: {names(e.title for e in changes.edited)}",
               f"Removed: {names(changes.removed)}"] + ([f"Drawing: {artifact}"] if artifact else []) + [""]
    for ex in changes.drawn:
        r = results[ex.title]
        frames = frames_of(r)
        out.append(f"### {ex.title}" if markdown else ex.title)
        if not r.ok:
            out.append(("**Red:** " if markdown else "Red: ") + "; ".join(r.failures))
        out.append("")
        if frames and frames[0].kind == "given":
            out += (["```", "given"] if markdown else ["  given"]) + \
                   [("  " if markdown else "    ") + l for l in given_lines(frames[0])] + (["```"] if markdown else [])
        for f in frames:
            if f.kind != "when":
                continue
            block = diff_block(f, frames)
            if markdown:
                out += ["```diff", f"  when {f.label}"] + block + ["```"]
            else:
                out += [f"  when {f.label}"] + ["    " + l for l in block]
        out.append("")
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------- the command

def frames(paths: list[Path], base: str | None = "main", only: list[str] | None = None,
           out: Path = Path("frames"), artifact: str | None = None) -> Changes:
    changes = changed_examples(paths, base, only)
    results = {ex.title: run(ex) for ex in changes.drawn}
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page(changes, results, "Behaviour changes"))
    (out / "behaviour-changes.md").write_text(behaviour_changes(changes, results, artifact, markdown=True))
    (out / "behaviour-changes.txt").write_text(behaviour_changes(changes, results, artifact, markdown=False))
    return changes
