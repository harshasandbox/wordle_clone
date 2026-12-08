"""Data models shared by the game engine and every front-end.

This module holds only plain data types: enums, frozen dataclasses and the
exception used to reject a guess. It performs no I/O and has no dependencies
outside the standard library so that it can be imported from anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

WORD_LENGTH: int = 5
"""Number of letters in every secret word and guess."""

MAX_ATTEMPTS: int = 6
"""Number of guesses a player gets per game."""


class LetterState(Enum):
    """Score assigned to a single letter of a guess.

    Attributes:
        CORRECT: Right letter in the right position (green).
        PRESENT: Letter occurs in the secret but at another position (yellow).
        ABSENT: Letter does not occur in the secret (gray).
    """

    CORRECT = "correct"
    PRESENT = "present"
    ABSENT = "absent"

    @property
    def rank(self) -> int:
        """Return the precedence used for keyboard colouring.

        Higher wins, so a green key is never downgraded to yellow or gray.

        Returns:
            ``3`` for :attr:`CORRECT`, ``2`` for :attr:`PRESENT`, ``1`` for
            :attr:`ABSENT`.
        """
        return {LetterState.CORRECT: 3, LetterState.PRESENT: 2, LetterState.ABSENT: 1}[self]

    @property
    def emoji(self) -> str:
        """Return the emoji square used by the share grid."""
        return {
            LetterState.CORRECT: "\U0001F7E9",  # green square
            LetterState.PRESENT: "\U0001F7E8",  # yellow square
            LetterState.ABSENT: "\u2B1B",  # black square
        }[self]


@dataclass(frozen=True)
class LetterResult:
    """A single scored letter.

    Attributes:
        letter: The lowercase guessed letter.
        state: How the letter compares to the secret word.
    """

    letter: str
    state: LetterState


@dataclass(frozen=True)
class GuessResult:
    """The outcome of one complete guess.

    Attributes:
        guess: The normalized (lowercase) guessed word.
        letters: Per-position scores, in guess order.
        is_win: ``True`` when the guess equals the secret word.
    """

    guess: str
    letters: tuple[LetterResult, ...]
    is_win: bool

    @property
    def states(self) -> tuple[LetterState, ...]:
        """Return just the :class:`LetterState` values, in guess order."""
        return tuple(result.state for result in self.letters)

    @property
    def emoji_row(self) -> str:
        """Return the guess rendered as a row of emoji squares."""
        return "".join(result.state.emoji for result in self.letters)


class GameStatus(Enum):
    """Lifecycle state of a game."""

    IN_PROGRESS = auto()
    WON = auto()
    LOST = auto()

    @property
    def is_over(self) -> bool:
        """Return ``True`` when no further guesses are accepted."""
        return self is not GameStatus.IN_PROGRESS


class InvalidGuessError(Exception):
    """Raised when a guess is rejected without consuming a turn.

    The exception message is always human readable and safe to show directly
    in a UI (for example ``"Not in word list"`` or ``"2nd letter must be R"``).
    """
