"""What a program declares, as JSON-ready dicts: the fields, references and parts of each
entity, its invariants, lifecycle, preconditions, rules and actions, with the source text of
each condition. The Markdown page and the Studio are both drawn from this. The dicts are the
metamodel's serialisation (object_cases/metamodel.py); this module names them for the readers."""
from __future__ import annotations

from object_cases.metamodel import MODEL, enum_to_dict
from object_cases.source import body_lines, doc_and_see, lambda_text, lambda_texts, member_docs, type_name   # noqa: F401


def describe(cls: type) -> dict:
    return cls.__object_cases__.to_dict()


def describe_enum(enum_type: type) -> dict:
    return enum_to_dict(enum_type)


def describe_module(module) -> dict:
    return MODEL.module_to_dict(module)


def check_module(module) -> list[str]:
    """What a reviewer would refuse: an entity, derive, rule or action without a description."""
    return MODEL.problems(module)
