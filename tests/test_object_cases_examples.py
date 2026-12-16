"""The examples of every Object Cases program in the domain are tests: each runs in a fresh
World and must pass. Add a package to domain.PACKAGES to have its examples collected."""
import importlib

import pytest

import domain
from object_cases.examples import examples_of, run

PROGRAMS = [importlib.import_module(f"{p}.examples") for p in domain.PACKAGES]


@pytest.mark.parametrize("ex", [ex for module in PROGRAMS for ex in examples_of(module)], ids=lambda ex: ex.title)
def test_example(ex):
    result = run(ex)
    assert result.ok, "\n".join(result.failures)
