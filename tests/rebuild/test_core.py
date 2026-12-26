"""Expose every integration case to pytest for scheduling, timing and failure reporting."""

import importlib
import unittest
from collections.abc import Iterator

import hermetic  # noqa: F401
import pytest


def cases() -> Iterator[unittest.TestCase]:
    for name in ("cases", "registry_cases", "evidence_cases", "console_cases", "mcp_cases", "network_cases", "verification_cases"):
        suite = unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module("rebuild." + name))
        yield from flatten(suite)


def flatten(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        elif isinstance(item, unittest.TestCase):
            yield item
        else:
            raise TypeError("not a unittest case")


@pytest.mark.parametrize("case", list(cases()), ids=lambda case: case.id())
def test_integration(case: unittest.TestCase) -> None:
    # A suite retains class/module fixtures as well as hermetic's per-case home.
    result = unittest.TestResult()
    unittest.TestSuite([case]).run(result)
    if not result.wasSuccessful():
        pytest.fail("\n".join(text for _, text in result.errors + result.failures), pytrace=False)
