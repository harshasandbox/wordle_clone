"""Tests for the pure game engine."""

from __future__ import annotations

import pytest

from wordle.engine import WordleGame, score_guess
from wordle.models import GameStatus, InvalidGuessError, LetterState

CORRECT = LetterState.CORRECT
PRESENT = LetterState.PRESENT
ABSENT = LetterState.ABSENT


def states(guess: str, secret: str) -> list[LetterState]:
    """Return the states of ``guess`` scored against ``secret``."""
    return [result.state for result in score_guess(guess, secret)]


def test_all_correct_wins(allowed: set[str]) -> None:
    """A perfect guess scores all green, wins and ends the game."""
    game = WordleGame("crane", allowed)
    result = game.guess("crane")
    assert result.states == (CORRECT,) * 5
    assert result.is_win is True
    assert game.status is GameStatus.WON
    assert game.attempts_used == 1


def test_all_absent(allowed: set[str]) -> None:
    """A guess sharing no letters with the secret scores all gray."""
    assert states("truth", "mamma") == [ABSENT] * 5


def test_duplicate_in_guess_single_in_secret() -> None:
    """Secret 'alloy' vs guess 'lulls' matches the documented example."""
    assert states("lulls", "alloy") == [PRESENT, ABSENT, CORRECT, ABSENT, ABSENT]


def test_duplicate_in_secret_single_in_guess() -> None:
    """A single guessed letter matches only one copy in the secret."""
    assert states("slate", "lulls") == [PRESENT, PRESENT, ABSENT, ABSENT, ABSENT]


def test_duplicate_letters_both_sides() -> None:
    """Greens are consumed before yellows when both words have duplicates."""
    # secret e-r-a-s-e: 's' and the final 'e' match exactly, which consumes one
    # of the secret's two 'e's, so only the first remaining 'e' can be yellow.
    assert states("geese", "erase") == [ABSENT, PRESENT, ABSENT, CORRECT, CORRECT]


@pytest.mark.parametrize("raw", ["CRANE", "  crane  ", "Crane", "\tcRaNe\n"])
def test_case_and_whitespace_normalized(allowed: set[str], raw: str) -> None:
    """Case and surrounding whitespace are ignored."""
    game = WordleGame("crane", allowed)
    assert game.validate(raw) == "crane"
    assert game.guess(raw).is_win is True


@pytest.mark.parametrize(
    ("guess", "message"),
    [
        ("cran", "Not enough letters"),
        ("", "Not enough letters"),
        ("cranes", "Too many letters"),
        ("cr4ne", "Letters only"),
        ("12345", "Letters only"),
        ("zzzzz", "Not in word list"),
    ],
)
def test_invalid_guesses_do_not_consume_a_turn(
    allowed: set[str], guess: str, message: str
) -> None:
    """Rejected guesses raise with a readable reason and keep the turn."""
    game = WordleGame("crane", allowed)
    with pytest.raises(InvalidGuessError, match=message):
        game.guess(guess)
    assert game.attempts_used == 0
    assert game.status is GameStatus.IN_PROGRESS


def test_repeat_guess_rejected_when_enabled(allowed: set[str]) -> None:
    """Repeated guesses are rejected only when the option is on."""
    game = WordleGame("crane", allowed, reject_repeats=True)
    game.guess("slate")
    with pytest.raises(InvalidGuessError, match="Already guessed"):
        game.guess("slate")
    assert game.attempts_used == 1


def test_loss_after_six_wrong_guesses(allowed: set[str]) -> None:
    """Six wrong guesses end the game as a loss and reveal the answer."""
    game = WordleGame("crane", allowed)
    for word in ("alloy", "lulls", "geese", "abbey", "sassy", "robot"):
        game.guess(word)
    assert game.attempts_used == 6
    assert game.attempts_left == 0
    assert game.status is GameStatus.LOST
    assert game.reveal_answer() == "crane"


def test_guess_after_game_over_raises(allowed: set[str]) -> None:
    """Playing on after the game ends is a programming error."""
    game = WordleGame("crane", allowed)
    game.guess("crane")
    with pytest.raises(RuntimeError):
        game.guess("slate")


def test_keyboard_state_never_downgrades(allowed: set[str]) -> None:
    """A green key stays green even if a later guess scores it lower."""
    game = WordleGame("abbey", allowed)
    game.guess("abbey")
    assert game.keyboard_states["b"] is CORRECT

    game2 = WordleGame("alloy", allowed)
    game2.guess("lulls")
    assert game2.keyboard_states["l"] is CORRECT
    game2.guess("slate")
    assert game2.keyboard_states["l"] is CORRECT


def test_keyboard_absent_recorded(allowed: set[str]) -> None:
    """Letters not in the secret are recorded as absent."""
    game = WordleGame("crane", allowed)
    game.guess("point")
    assert game.keyboard_states["p"] is ABSENT
    assert "z" not in game.keyboard_states


def test_hard_mode_requires_green_position(allowed: set[str]) -> None:
    """Hard mode rejects moving a revealed green letter."""
    game = WordleGame("crane", allowed, hard_mode=True)
    game.guess("slate")  # greens: 'a' at index 2 and 'e' at index 4
    with pytest.raises(InvalidGuessError, match="3rd letter must be A"):
        game.guess("point")
    assert game.attempts_used == 1


def test_hard_mode_requires_yellow_letter(allowed: set[str]) -> None:
    """Hard mode rejects dropping a revealed yellow letter."""
    game = WordleGame("robot", allowed, hard_mode=True)
    game.guess("truth")  # 't' and 'r' present somewhere
    with pytest.raises(InvalidGuessError, match="Guess must contain"):
        game.guess("abbey")
    assert game.attempts_used == 1


def test_hard_mode_allows_valid_follow_up(allowed: set[str]) -> None:
    """A guess honouring every hint is accepted in hard mode."""
    game = WordleGame("crane", allowed, hard_mode=True)
    game.guess("slate")
    assert game.guess("crane").is_win is True


def test_non_hard_mode_allows_dropping_hints(allowed: set[str]) -> None:
    """Normal mode never enforces hints."""
    game = WordleGame("crane", allowed)
    game.guess("slate")
    game.guess("point")
    assert game.attempts_used == 2


@pytest.mark.parametrize("secret", ["cran", "cranes", "cr4ne", ""])
def test_invalid_secret_rejected(allowed: set[str], secret: str) -> None:
    """Constructing a game with a malformed secret fails fast."""
    with pytest.raises(ValueError):
        WordleGame(secret, allowed)


def test_secret_is_always_guessable() -> None:
    """The secret is added to the allowed set automatically."""
    game = WordleGame("crane", set())
    assert game.guess("crane").is_win is True


def test_score_guess_length_mismatch() -> None:
    """Scoring words of different lengths is a programming error."""
    with pytest.raises(ValueError):
        score_guess("crab", "crane")


def test_history_is_a_copy(allowed: set[str]) -> None:
    """Mutating the returned history cannot corrupt the game."""
    game = WordleGame("crane", allowed)
    game.guess("slate")
    history = game.history
    history.clear()
    assert game.attempts_used == 1
