"""``python -m object_cases check <models.py>`` and ``python -m object_cases json <models.py>``; a program may
also be a ``models/`` package of files. The examples module is the ``examples.py`` beside a
``models.py`` (else ``<stem>_examples.py``), or ``--examples``."""
import argparse
import importlib
import sys
import traceback
import types
from pathlib import Path

from object_cases.errors import ObjectCasesError


def program_path(path: Path) -> Path:
    """A program is a ``models.py`` or a ``models/`` package of files; its ``__init__.py``
    names the package."""
    path = Path(path)
    return path.parent if path.name == "__init__.py" else path


def examples_path_for(models: Path) -> Path:
    """``examples.py`` beside ``models.py`` (or ``models/``), else ``<stem>_examples.py``."""
    return models.with_name("examples.py" if models.stem == "models" else f"{models.stem}_examples.py")


def package_of(path: Path) -> str | None:
    """The dotted name of the importable package a file lies in (every directory up to the
    top has an ``__init__.py``); None for a file on its own."""
    parts: list[str] = []
    directory = Path(path).resolve().parent
    while (directory / "__init__.py").exists():
        parts.insert(0, directory.name)
        directory = directory.parent
    if not parts:
        return None
    if str(directory) not in [str(Path(p).resolve()) for p in sys.path]:
        sys.path.insert(0, str(directory))
    return ".".join(parts)


def load(models: Path, examples: Path | None):
    """The two files as modules, under their own package so ``from .models import *`` and the
    names other packages refer to resolve; a file on its own gets a private package."""
    models = program_path(models)
    examples = Path(examples) if examples else examples_path_for(models)
    package = package_of(models)
    if package is None:
        package = f"object_cases_program_{abs(hash(str(models.resolve())))}"
        pkg = types.ModuleType(package)
        pkg.__path__ = [str(models.parent)]
        sys.modules[package] = pkg
    try:
        return tuple(importlib.import_module(f"{package}.{p.stem}") for p in (models, examples))
    except SyntaxError as e:
        raise ObjectCasesError(e.msg, e.lineno, e.filename) from None
    except ObjectCasesError:
        raise
    except Exception as e:
        files = {str(f.resolve()) for f in ([*models.glob("*.py")] if models.is_dir() else [models]) + [examples]}
        frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename in files]
        line, file = (frames[-1].lineno, frames[-1].filename) if frames else (None, None)
        raise ObjectCasesError(f"{type(e).__name__}: {e}", line, file) from None


def check(models: Path, examples: Path | None = None) -> list[str]:
    """What a reviewer would refuse: undocumented entities, derives and actions, and examples
    that fail."""
    from object_cases.metamodel import MODEL
    from object_cases.examples import examples_of, run
    m, e = load(models, examples)
    problems = MODEL.problems(m)
    for ex in examples_of(e):
        result = run(ex)
        problems += [f"example {ex.title!r}: {f}" for f in result.failures]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="object_cases", description="Check an Object Cases program, print its metamodel, or draw the examples a branch changed.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_ in (("check", "import the program, report what a reviewer would refuse, run the examples"),
                        ("json", "print the program's metamodel as JSON")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("models", type=Path)
        p.add_argument("--examples", type=Path, default=None)
    fr = sub.add_parser("frames", help="draw the examples a branch added or edited, stepped, for the PR")
    fr.add_argument("examples", type=Path, nargs="+", help="examples.py files")
    fr.add_argument("--base", default="main", help="the branch to compare with (default main)")
    fr.add_argument("--only", default=None, help="draw these examples instead: titles separated by |")
    fr.add_argument("--out", type=Path, default=Path("frames"))
    fr.add_argument("--artifact", default=None, help="the URL the drawing is published at, linked from the text")
    args = parser.parse_args(argv)
    try:
        if args.command == "frames":
            from object_cases.frames import frames
            changes = frames(args.examples, args.base, args.only.split("|") if args.only else None, args.out, args.artifact)
            print(f"{len(changes.added)} added, {len(changes.edited)} edited, {len(changes.removed)} removed -> {args.out}/")
            return 0
        if args.command == "json":
            import json
            from object_cases.metamodel import MODEL
            print(json.dumps(MODEL.module_to_dict(load(args.models, args.examples)[0]), indent=1))
            return 0
        problems = check(args.models, args.examples)
    except ObjectCasesError as e:
        print(e, file=sys.stderr)
        return 1
    for p in problems:
        print(p, file=sys.stderr)
    if problems:
        return 1
    print(f"{args.models}: ok")
    return 0
