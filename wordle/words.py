"""Word-list loading, validation and secret-word selection.

Two lists drive the game:

* ``answers`` – the candidate solutions, restricted to common words.
* ``allowed_guesses`` – a permissive superset accepted as input.

Lists are plain text files (one lowercase word per line) that are read from
disk at startup. Nothing is ever downloaded: if the files are missing, a small
offline fallback keeps the game playable.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from wordle.models import WORD_LENGTH

EPOCH: date = date(2021, 6, 19)
"""Date of puzzle number 0, mirroring the original Wordle launch window."""

ENV_ANSWERS = "WORDLE_ANSWERS"
ENV_ALLOWED = "WORDLE_ALLOWED"

DATA_DIR: Path = Path(__file__).resolve().parent.parent / "data"
DEFAULT_ANSWERS_PATH: Path = DATA_DIR / "answers.txt"
DEFAULT_ALLOWED_PATH: Path = DATA_DIR / "allowed_guesses.txt"

FALLBACK_SIZE = 60
"""Target number of words in the offline fallback list."""

EMERGENCY_WORDS: tuple[str, ...] = (
    # Grouped by theme rather than sorted alphabetically, so this list is
    # plainly a short hand-written set rather than a slice of a dictionary.
    # Weather and sky
    "cloud", "storm", "sunny", "frost", "flood",
    # Water and landscape
    "river", "beach", "stone", "field", "grass",
    # Plants
    "plant", "briar", "maple", "fruit", "wheat",
    # Creatures
    "horse", "mouse", "sheep", "robin", "snail",
    # Buildings and places
    "house", "tower", "porch", "attic", "plaza",
    # Food and drink
    "bread", "honey", "spice", "juice", "olive",
    # Tools and objects
    "brush", "clock", "knife", "chair", "spoon",
    # Movement
    "climb", "drift", "march", "swing", "reach",
    # Describing things
    "quiet", "brave", "sharp", "plain", "eager",
    # Colour and light
    "amber", "white", "shine", "gleam", "blaze",
    # Measure and number
    "third", "dozen", "eight", "depth", "width",
    # Thought and speech
    "think", "story", "proof", "voice", "quote",
)
"""Hand-written last-resort list, used only if no word file can be read."""


class WordListError(Exception):
    """Raised when a word list cannot be loaded or is unusable."""


def fallback_words() -> tuple[str, ...]:
    """Return the offline fallback word list.

    The list is derived from the project's own ``data/answers.txt`` so that no
    third-party word list is embedded in the source code. Words are sampled at
    a fixed stride rather than taken from the front of the file, which gives a
    varied but fully deterministic selection. If that file cannot be read, the
    hand-written :data:`EMERGENCY_WORDS` are returned instead.

    Returns:
        At most :data:`FALLBACK_SIZE` five-letter words. Never empty.
    """
    try:
        words = load_word_file(DEFAULT_ANSWERS_PATH)
    except WordListError:
        return EMERGENCY_WORDS

    if len(words) <= FALLBACK_SIZE:
        return words
    stride = len(words) // FALLBACK_SIZE
    return tuple(words[index] for index in range(0, len(words), stride))[:FALLBACK_SIZE]


@dataclass(frozen=True)
class WordLists:
    """A validated pair of word lists.

    Attributes:
        answers: Ordered, deduplicated candidate solutions.
        allowed: Every word accepted as a guess (a superset of ``answers``).
        source: Human-readable description of where the lists came from.
    """

    answers: tuple[str, ...]
    allowed: frozenset[str]
    source: str

    def __post_init__(self) -> None:
        """Validate the invariants of the pair.

        Raises:
            WordListError: If ``answers`` is empty or not a subset of
                ``allowed``.
        """
        if not self.answers:
            raise WordListError("Answer list is empty.")
        missing = sorted(set(self.answers) - self.allowed)
        if missing:
            raise WordListError(
                f"{len(missing)} answer(s) missing from the allowed-guess list, "
                f"e.g. {', '.join(missing[:5])}."
            )

    def contains(self, word: str) -> bool:
        """Return ``True`` when ``word`` is an acceptable guess."""
        return word.lower() in self.allowed


def normalize(raw: str) -> str | None:
    """Normalize a single raw line from a word list.

    Args:
        raw: A line as read from a file.

    Returns:
        The lowercase word, or ``None`` when the line is a comment, blank, not
        alphabetic, or not exactly :data:`~wordle.models.WORD_LENGTH` letters.
    """
    word = raw.strip().lower()
    if not word or word.startswith("#"):
        return None
    if len(word) != WORD_LENGTH or not word.isalpha() or not word.isascii():
        return None
    return word


def load_word_file(path: str | os.PathLike[str]) -> tuple[str, ...]:
    """Load, clean and deduplicate a word-list file.

    Args:
        path: Path to a UTF-8 text file holding one word per line.

    Returns:
        Deduplicated words in first-seen order.

    Raises:
        WordListError: If the file is missing, unreadable, or contains no
            usable 5-letter words.
    """
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise WordListError(f"Word list not found: {file_path}") from exc
    except OSError as exc:
        raise WordListError(f"Could not read word list {file_path}: {exc}") from exc

    seen: dict[str, None] = {}
    for line in text.splitlines():
        word = normalize(line)
        if word is not None:
            seen.setdefault(word, None)

    if not seen:
        raise WordListError(f"Word list {file_path} contains no valid 5-letter words.")
    return tuple(seen)


def load_word_lists(
    answers_path: str | os.PathLike[str] | None = None,
    allowed_path: str | os.PathLike[str] | None = None,
    *,
    allow_fallback: bool = True,
) -> WordLists:
    """Load both word lists, falling back to a derived list if needed.

    Resolution order for each path is: explicit argument, environment variable
    (:data:`ENV_ANSWERS` / :data:`ENV_ALLOWED`), then the bundled ``data/``
    file.

    Args:
        answers_path: Override for the answers file.
        allowed_path: Override for the allowed-guesses file.
        allow_fallback: When ``True`` (default) a missing or broken list is
            replaced by :func:`fallback_words` instead of raising.

    Returns:
        The validated :class:`WordLists`.

    Raises:
        WordListError: If a list cannot be loaded and ``allow_fallback`` is
            ``False``, or if an explicitly requested file is unusable.
    """
    explicit_answers = answers_path is not None
    explicit_allowed = allowed_path is not None
    answers_file = Path(answers_path or os.environ.get(ENV_ANSWERS) or DEFAULT_ANSWERS_PATH)
    allowed_file = Path(allowed_path or os.environ.get(ENV_ALLOWED) or DEFAULT_ALLOWED_PATH)

    try:
        answers = load_word_file(answers_file)
        source = f"answers: {answers_file}"
    except WordListError:
        if explicit_answers or not allow_fallback:
            raise
        answers = fallback_words()
        source = "answers: built-in fallback list"

    try:
        allowed_words = set(load_word_file(allowed_file))
        source += f", allowed: {allowed_file}"
    except WordListError:
        if explicit_allowed or not allow_fallback:
            raise
        allowed_words = set(answers)
        source += ", allowed: built-in fallback list"

    # The allowed list must always be a superset so every answer is guessable.
    allowed_words.update(answers)
    return WordLists(answers=answers, allowed=frozenset(allowed_words), source=source)


def puzzle_number(today: date | None = None, epoch: date = EPOCH) -> int:
    """Return the puzzle number for a calendar date.

    Args:
        today: The local date to compute for; defaults to today.
        epoch: The date treated as puzzle ``0``.

    Returns:
        A non-negative puzzle index. Dates before ``epoch`` clamp to ``0``.
    """
    current = today or date.today()
    return max(0, (current - epoch).days)


def date_for_puzzle(number: int, epoch: date = EPOCH) -> date:
    """Return the calendar date on which a puzzle number is played.

    Args:
        number: The puzzle index.
        epoch: The date treated as puzzle ``0``.

    Returns:
        ``epoch + number`` days.
    """
    return epoch + timedelta(days=number)


def daily_word(words: WordLists, today: date | None = None) -> tuple[str, int]:
    """Pick the deterministic answer for a given day.

    Args:
        words: The loaded word lists.
        today: The local date; defaults to today.

    Returns:
        A ``(secret, puzzle_number)`` pair. Every player gets the same secret
        on the same calendar day.
    """
    number = puzzle_number(today)
    return words.answers[number % len(words.answers)], number


def random_word(words: WordLists, seed: int | None = None) -> str:
    """Pick a random answer for practice mode.

    Args:
        words: The loaded word lists.
        seed: Optional seed for reproducible selection in tests.

    Returns:
        A secret word chosen uniformly from ``words.answers``.
    """
    rng = random.Random(seed)
    return rng.choice(words.answers)
