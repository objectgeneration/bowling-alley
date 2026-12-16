"""``python -m object_cases check <models.py>`` and ``python -m object_cases json <models.py>``; a program may
also be a ``models/`` package of files. The examples module is the ``examples.py`` beside a
``models.py`` (else ``<stem>_examples.py``), or ``--examples``."""
import argparse
import sys
from pathlib import Path

from object_cases.errors import ObjectCasesError


def load(models: Path, examples: Path | None):
    """The two files as modules (the interpreter session's loader, which keeps relative imports working)."""
    from object_cases.interpreter import Session
    session = Session(models, examples)
    if session.error:
        raise session.error
    return session.modules["models"], session.modules["examples"]


def check(models: Path, examples: Path | None = None) -> list[str]:
    """What a reviewer would refuse: undocumented entities, derives and actions, and examples
    that fail."""
    from object_cases.describe import check_module
    from object_cases.examples import examples_of, run
    m, e = load(models, examples)
    problems = check_module(m)
    for ex in examples_of(e):
        result = run(ex)
        problems += [f"example {ex.title!r}: {f}" for f in result.failures]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="object_cases", description="Check a Object Cases program or print its metamodel.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_ in (("check", "import the program, report what a reviewer would refuse, run the examples"),
                        ("json", "print the program's metamodel as JSON")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("models", type=Path)
        p.add_argument("--examples", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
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
