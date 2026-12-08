"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from wordle.words import WordLists  # noqa: E402

TEST_WORDS: tuple[str, ...] = (
    "alloy", "crane", "lulls", "geese", "abbey", "sassy", "robot",
    "slate", "point", "mamma", "erase", "water", "rebut", "truth",
)


@pytest.fixture()
def allowed() -> set[str]:
    """Return a small allowed-guess set covering every test word."""
    return set(TEST_WORDS)


@pytest.fixture()
def word_lists() -> WordLists:
    """Return a :class:`WordLists` built from the test vocabulary."""
    return WordLists(answers=TEST_WORDS, allowed=frozenset(TEST_WORDS), source="test")
