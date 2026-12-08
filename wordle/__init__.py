"""A dependency-free Wordle clone.

The package is split into UI-agnostic layers:

* :mod:`wordle.models` – plain data types shared by everything.
* :mod:`wordle.words` – word-list loading and secret-word selection.
* :mod:`wordle.engine` – pure game logic (no I/O, no printing).
* :mod:`wordle.stats` – persistent statistics and share-grid rendering.
* :mod:`wordle.cli` / :mod:`wordle.gui` – the two front-ends.

This is an educational clone; it uses no New York Times branding or assets.
"""

from __future__ import annotations

from wordle.models import (
    MAX_ATTEMPTS,
    WORD_LENGTH,
    GameStatus,
    GuessResult,
    InvalidGuessError,
    LetterResult,
    LetterState,
)

__all__ = [
    "MAX_ATTEMPTS",
    "WORD_LENGTH",
    "GameStatus",
    "GuessResult",
    "InvalidGuessError",
    "LetterResult",
    "LetterState",
    "__version__",
]

__version__ = "1.0.0"
