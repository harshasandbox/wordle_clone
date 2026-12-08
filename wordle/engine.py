"""Pure Wordle game logic.

This module is deliberately free of I/O: it never prints, reads input, or
touches the filesystem, which makes it fully deterministic and unit-testable.
Front-ends drive it through :class:`WordleGame` and render whatever it returns.
"""

from __future__ import annotations

from collections import Counter

from wordle.models import (
    MAX_ATTEMPTS,
    WORD_LENGTH,
    GameStatus,
    GuessResult,
    InvalidGuessError,
    LetterResult,
    LetterState,
)

_ORDINALS: tuple[str, ...] = ("1st", "2nd", "3rd", "4th", "5th", "6th")


def _ordinal(index: int) -> str:
    """Return a human-readable ordinal for a zero-based position.

    Args:
        index: Zero-based position within a guess.

    Returns:
        For example ``"2nd"`` for ``index == 1``.
    """
    if index < len(_ORDINALS):
        return _ORDINALS[index]
    return f"{index + 1}th"


def score_guess(guess: str, secret: str) -> tuple[LetterResult, ...]:
    """Score a guess against a secret word using the two-pass algorithm.

    The first pass locks in exact-position matches and consumes those letters
    from a frequency counter of the secret. The second pass marks a letter
    ``PRESENT`` only while unconsumed copies remain, which gives the correct
    behaviour for duplicate letters (secret ``alloy`` vs guess ``lulls`` →
    present, absent, correct, absent, absent).

    Args:
        guess: A lowercase word of length :data:`~wordle.models.WORD_LENGTH`.
        secret: The lowercase secret word of the same length.

    Returns:
        One :class:`~wordle.models.LetterResult` per position, in guess order.

    Raises:
        ValueError: If the two words have different lengths.
    """
    if len(guess) != len(secret):
        raise ValueError("Guess and secret must be the same length.")

    states: list[LetterState] = [LetterState.ABSENT] * len(guess)
    remaining = Counter(secret)

    for index, letter in enumerate(guess):
        if letter == secret[index]:
            states[index] = LetterState.CORRECT
            remaining[letter] -= 1

    for index, letter in enumerate(guess):
        if states[index] is LetterState.CORRECT:
            continue
        if remaining[letter] > 0:
            states[index] = LetterState.PRESENT
            remaining[letter] -= 1

    return tuple(LetterResult(letter=letter, state=state) for letter, state in zip(guess, states))


class WordleGame:
    """A single Wordle game.

    The game owns the secret word, the guess history and the derived keyboard
    colouring. It validates every guess before scoring it, so an illegal guess
    never consumes a turn.

    Attributes:
        MAX_ATTEMPTS: Number of guesses allowed.
        WORD_LENGTH: Required guess length.
    """

    MAX_ATTEMPTS: int = MAX_ATTEMPTS
    WORD_LENGTH: int = WORD_LENGTH

    def __init__(
        self,
        secret: str,
        allowed_guesses: set[str] | frozenset[str],
        hard_mode: bool = False,
        *,
        reject_repeats: bool = False,
    ) -> None:
        """Initialise a game.

        Args:
            secret: The secret word; normalized to lowercase.
            allowed_guesses: Every word accepted as a guess. The secret is
                added automatically so it is always guessable.
            hard_mode: When ``True``, revealed hints become mandatory.
            reject_repeats: When ``True``, guessing the same word twice is an
                :class:`~wordle.models.InvalidGuessError`.

        Raises:
            ValueError: If ``secret`` is not a 5-letter alphabetic word.
        """
        normalized = secret.strip().lower()
        if len(normalized) != self.WORD_LENGTH or not normalized.isalpha():
            raise ValueError(f"Secret must be {self.WORD_LENGTH} alphabetic letters: {secret!r}")

        self._secret = normalized
        self._allowed: frozenset[str] = frozenset(allowed_guesses) | {normalized}
        self._hard_mode = hard_mode
        self._reject_repeats = reject_repeats
        self._history: list[GuessResult] = []
        self._keyboard: dict[str, LetterState] = {}
        self._status = GameStatus.IN_PROGRESS

    # ------------------------------------------------------------------ state

    @property
    def secret_length(self) -> int:
        """Return the length of the secret word."""
        return len(self._secret)

    @property
    def hard_mode(self) -> bool:
        """Return ``True`` when hard-mode constraints are enforced."""
        return self._hard_mode

    @property
    def status(self) -> GameStatus:
        """Return the current :class:`~wordle.models.GameStatus`."""
        return self._status

    @property
    def is_over(self) -> bool:
        """Return ``True`` when the game has been won or lost."""
        return self._status.is_over

    @property
    def attempts_used(self) -> int:
        """Return how many guesses have been scored."""
        return len(self._history)

    @property
    def attempts_left(self) -> int:
        """Return how many guesses remain."""
        return self.MAX_ATTEMPTS - len(self._history)

    @property
    def history(self) -> list[GuessResult]:
        """Return a copy of the scored guesses, oldest first."""
        return list(self._history)

    @property
    def keyboard_states(self) -> dict[str, LetterState]:
        """Return a copy of the best-known state for each guessed letter.

        Precedence is ``CORRECT > PRESENT > ABSENT``, so a green key is never
        downgraded by a later guess.
        """
        return dict(self._keyboard)

    # ------------------------------------------------------------- validation

    def validate(self, guess: str) -> str:
        """Normalize and validate a guess without scoring it.

        Args:
            guess: Raw user input; surrounding whitespace and case are ignored.

        Returns:
            The normalized lowercase guess.

        Raises:
            InvalidGuessError: With a UI-ready reason when the guess is the
                wrong length, non-alphabetic, unknown, a repeat (when
                configured), or violates a hard-mode constraint.
        """
        word = guess.strip().lower()
        if not word:
            raise InvalidGuessError("Not enough letters")
        if not word.isalpha() or not word.isascii():
            raise InvalidGuessError("Letters only")
        if len(word) != self.WORD_LENGTH:
            if len(word) < self.WORD_LENGTH:
                raise InvalidGuessError("Not enough letters")
            raise InvalidGuessError("Too many letters")
        if word not in self._allowed:
            raise InvalidGuessError("Not in word list")
        if self._reject_repeats and any(result.guess == word for result in self._history):
            raise InvalidGuessError("Already guessed")
        if self._hard_mode:
            violation = self._hard_mode_violation(word)
            if violation is not None:
                raise InvalidGuessError(violation)
        return word

    def _hard_mode_violation(self, word: str) -> str | None:
        """Check a guess against every hint revealed so far.

        Greens must stay in place and yellows must be reused somewhere in the
        guess, counting duplicates.

        Args:
            word: A normalized guess.

        Returns:
            A specific error message, or ``None`` when the guess is legal.
        """
        for previous in self._history:
            for index, result in enumerate(previous.letters):
                if result.state is LetterState.CORRECT and word[index] != result.letter:
                    return f"{_ordinal(index)} letter must be {result.letter.upper()}"

        required: Counter[str] = Counter()
        for previous in self._history:
            counts: Counter[str] = Counter()
            for result in previous.letters:
                if result.state in (LetterState.CORRECT, LetterState.PRESENT):
                    counts[result.letter] += 1
            for letter, count in counts.items():
                required[letter] = max(required[letter], count)

        available = Counter(word)
        for letter, count in sorted(required.items()):
            if available[letter] < count:
                return f"Guess must contain {letter.upper()}"
        return None

    # ------------------------------------------------------------------- play

    def guess(self, word: str) -> GuessResult:
        """Validate, score and record a guess.

        Args:
            word: Raw user input.

        Returns:
            The :class:`~wordle.models.GuessResult` for this turn.

        Raises:
            RuntimeError: If the game is already over.
            InvalidGuessError: If the guess is rejected; ``attempts_used`` is
                left unchanged.
        """
        if self.is_over:
            raise RuntimeError("Game is already over.")

        normalized = self.validate(word)
        letters = score_guess(normalized, self._secret)
        result = GuessResult(
            guess=normalized,
            letters=letters,
            is_win=normalized == self._secret,
        )
        self._history.append(result)
        self._update_keyboard(letters)

        if result.is_win:
            self._status = GameStatus.WON
        elif self.attempts_left == 0:
            self._status = GameStatus.LOST
        return result

    def _update_keyboard(self, letters: tuple[LetterResult, ...]) -> None:
        """Merge a scored guess into the keyboard map using best-state-wins.

        Args:
            letters: The scored letters of the guess just played.
        """
        for result in letters:
            current = self._keyboard.get(result.letter)
            if current is None or result.state.rank > current.rank:
                self._keyboard[result.letter] = result.state

    def reveal_answer(self) -> str:
        """Return the secret word.

        Intended for end-of-game display; the caller decides when it is fair
        to show.
        """
        return self._secret
