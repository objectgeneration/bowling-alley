"""Object Cases: domain code an AI writes and a human reads, in Python.

A program is a module of ``Entity`` dataclasses (``object_cases/entity.py``) whose rules, invariants,
lifecycle and preconditions are read by the runner, the Markdown spec page and the Studio;
its examples (``object_cases/examples.py``) are Python functions that are also the tests. The
conventions are defined in object_cases/README.md."""
from object_cases.entity import (Entity, Exit, Lifecycle, Output, Part, Ref, Refused, Step, action, derive, extend, field, guard,
                          invariant, parent, part, ref, requires)
from object_cases.errors import ObjectCasesError
from object_cases.examples import example, given, run, then, when
from object_cases.runtime import World
from object_cases.watch import watch

__all__ = ["Entity", "Exit", "Lifecycle", "Output", "Part", "Ref", "Refused", "Step", "action", "derive", "extend", "field", "guard",
           "invariant", "parent", "part", "ref", "requires", "ObjectCasesError", "World",
           "example", "given", "when", "then", "run", "watch"]
