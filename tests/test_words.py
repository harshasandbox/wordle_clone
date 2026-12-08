"""Tests for word-list loading and secret-word selection."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from wordle.words import (
    DEFAULT_ALLOWED_PATH,
    DEFAULT_ANSWERS_PATH,
    EMERGENCY_WORDS,
    ENV_ALLOWED,
    ENV_ANSWERS,
    EPOCH,
    FALLBACK_SIZE,
    WordListError,
    WordLists,
    daily_word,
    date_for_puzzle,
    fallback_words,
    load_word_file,
    load_word_lists,
    normalize,
    puzzle_number,
    random_word,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Crane", "crane"),
        ("  slate \n", "slate"),
        ("CRANE", "crane"),
        ("", None),
        ("   ", None),
        ("# comment", None),
        ("four", None),
        ("sixtet", None),
        ("cr4ne", None),
        ("cran-e", None),
        ("crané", None),
    ],
)
def test_normalize(raw: str, expected: str | None) -> None:
    """Malformed lines are rejected and valid ones are lowercased."""
    assert normalize(raw) == expected


def test_load_word_file_dedupes_and_cleans(tmp_path: Path) -> None:
    """Loading strips junk, lowercases and removes duplicates in order."""
    path = tmp_path / "words.txt"
    path.write_text(
        "# header\nCrane\ncrane\n\n slate \nfour\ncr4ne\npoint\n",
        encoding="utf-8",
    )
    assert load_word_file(path) == ("crane", "slate", "point")


def test_load_word_file_missing(tmp_path: Path) -> None:
    """A missing file raises a clear error."""
    with pytest.raises(WordListError, match="not found"):
        load_word_file(tmp_path / "nope.txt")


def test_load_word_file_empty(tmp_path: Path) -> None:
    """A file with no usable words raises a clear error."""
    path = tmp_path / "empty.txt"
    path.write_text("# only comments\nfour\n", encoding="utf-8")
    with pytest.raises(WordListError, match="no valid 5-letter words"):
        load_word_file(path)


def test_wordlists_rejects_answers_not_in_allowed() -> None:
    """The answers list must be a subset of the allowed list."""
    with pytest.raises(WordListError, match="missing from the allowed-guess list"):
        WordLists(answers=("crane",), allowed=frozenset({"slate"}), source="test")


def test_wordlists_rejects_empty_answers() -> None:
    """An empty answers list is unusable."""
    with pytest.raises(WordListError, match="empty"):
        WordLists(answers=(), allowed=frozenset({"crane"}), source="test")


def test_shipped_lists_are_consistent() -> None:
    """The committed data files load and answers are a strict subset."""
    if not DEFAULT_ANSWERS_PATH.exists() or not DEFAULT_ALLOWED_PATH.exists():
        pytest.skip("data files not present")
    words = load_word_lists()
    assert len(words.answers) > 100
    assert set(words.answers) <= set(words.allowed)
    assert len(words.allowed) >= len(words.answers)


def test_fallback_used_when_files_absent(tmp_path: Path, monkeypatch) -> None:
    """A missing default list falls back to the derived word list."""
    monkeypatch.setattr("wordle.words.DEFAULT_ANSWERS_PATH", tmp_path / "missing_a.txt")
    monkeypatch.setattr("wordle.words.DEFAULT_ALLOWED_PATH", tmp_path / "missing_b.txt")
    monkeypatch.delenv(ENV_ANSWERS, raising=False)
    monkeypatch.delenv(ENV_ALLOWED, raising=False)
    words = load_word_lists()
    # fallback_words() reads DEFAULT_ANSWERS_PATH at call time, so with that
    # file patched away it degrades to the hand-written emergency list.
    assert words.answers == fallback_words() == EMERGENCY_WORDS
    assert "fallback" in words.source
    assert set(words.answers) <= set(words.allowed)


def test_fallback_words_are_valid_and_deterministic() -> None:
    """The derived fallback list is usable and stable across calls."""
    words = fallback_words()
    assert 0 < len(words) <= FALLBACK_SIZE
    assert words == fallback_words()
    assert all(normalize(word) == word for word in words)
    assert len(set(words)) == len(words)


def test_fallback_words_use_emergency_list_when_data_missing(
    tmp_path: Path, monkeypatch
) -> None:
    """With no readable answers file, the hand-written list is returned."""
    monkeypatch.setattr("wordle.words.DEFAULT_ANSWERS_PATH", tmp_path / "gone.txt")
    assert fallback_words() == EMERGENCY_WORDS


def test_emergency_words_are_valid() -> None:
    """The hand-written last-resort list passes the loader's own rules."""
    assert len(EMERGENCY_WORDS) >= 50
    assert all(normalize(word) == word for word in EMERGENCY_WORDS)
    assert len(set(EMERGENCY_WORDS)) == len(EMERGENCY_WORDS)


def test_fallback_disabled_raises(tmp_path: Path, monkeypatch) -> None:
    """With fallback disabled, a missing list propagates the error."""
    monkeypatch.setattr("wordle.words.DEFAULT_ANSWERS_PATH", tmp_path / "missing.txt")
    monkeypatch.delenv(ENV_ANSWERS, raising=False)
    with pytest.raises(WordListError):
        load_word_lists(allow_fallback=False)


def test_explicit_missing_path_raises(tmp_path: Path) -> None:
    """An explicitly requested file is never silently replaced."""
    with pytest.raises(WordListError):
        load_word_lists(answers_path=tmp_path / "missing.txt")


def test_env_vars_override_defaults(tmp_path: Path, monkeypatch) -> None:
    """Environment variables select alternative word lists."""
    answers = tmp_path / "a.txt"
    allowed = tmp_path / "b.txt"
    answers.write_text("crane\nslate\n", encoding="utf-8")
    allowed.write_text("crane\nslate\npoint\n", encoding="utf-8")
    monkeypatch.setenv(ENV_ANSWERS, str(answers))
    monkeypatch.setenv(ENV_ALLOWED, str(allowed))
    words = load_word_lists()
    assert words.answers == ("crane", "slate")
    assert words.contains("POINT")


def test_allowed_always_superset(tmp_path: Path) -> None:
    """Answers missing from the allowed file are merged in automatically."""
    answers = tmp_path / "a.txt"
    allowed = tmp_path / "b.txt"
    answers.write_text("crane\n", encoding="utf-8")
    allowed.write_text("slate\n", encoding="utf-8")
    words = load_word_lists(answers, allowed)
    assert words.contains("crane")


def test_puzzle_number_from_epoch() -> None:
    """Puzzle numbering starts at zero on the epoch date."""
    assert puzzle_number(EPOCH) == 0
    assert puzzle_number(date(2021, 6, 20)) == 1
    assert puzzle_number(date(2022, 1, 1)) == 196
    assert puzzle_number(date(2020, 1, 1)) == 0  # clamped


def test_date_for_puzzle_round_trips() -> None:
    """Converting a puzzle number back to a date is lossless."""
    assert date_for_puzzle(0) == EPOCH
    assert puzzle_number(date_for_puzzle(365)) == 365


def test_daily_word_is_stable_and_varies(word_lists: WordLists) -> None:
    """The daily word is deterministic per day and changes day to day."""
    first = daily_word(word_lists, date(2024, 1, 1))
    assert first == daily_word(word_lists, date(2024, 1, 1))
    assert first[0] != daily_word(word_lists, date(2024, 1, 2))[0]
    assert first[1] + 1 == daily_word(word_lists, date(2024, 1, 2))[1]


def test_daily_word_wraps(word_lists: WordLists) -> None:
    """Selection wraps around the answers list using modulo arithmetic."""
    secret, number = daily_word(word_lists, date(2024, 1, 1))
    assert secret == word_lists.answers[number % len(word_lists.answers)]


def test_random_word_is_seeded(word_lists: WordLists) -> None:
    """A seed makes practice words reproducible."""
    assert random_word(word_lists, 42) == random_word(word_lists, 42)
    assert random_word(word_lists, 42) in word_lists.answers


def test_contains_is_case_insensitive(word_lists: WordLists) -> None:
    """Membership checks ignore case."""
    assert word_lists.contains("CRANE")
    assert not word_lists.contains("zzzzz")
