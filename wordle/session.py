"""Saved-game persistence so progress survives restarts.

The statistics file records *aggregate* results, but it cannot answer two
questions the UI needs at startup:

* Did I already finish today's daily puzzle?
* Was I midway through a board when I quit?

:class:`SessionStore` answers both. It saves the secret word, the guesses made
so far and the mode, next to ``stats.json``. Restoring a game simply replays
the stored guesses into a fresh :class:`~wordle.engine.WordleGame`, so the
engine stays free of persistence concerns and no scoring is ever trusted from
disk.

Endless mode builds on the same file: once the daily puzzle is complete, the
player can keep going with fresh random words, and the round counter is
remembered too.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from wordle.engine import WordleGame
from wordle.models import WORD_LENGTH, InvalidGuessError
from wordle.stats import atomic_write_json, default_stats_path
from wordle.words import WordLists, daily_word, random_word

SESSION_FILE_NAME = "session.json"
SCHEMA_VERSION = 1

MODE_DAILY = "daily"
MODE_PRACTICE = "practice"
MODE_ENDLESS = "endless"
_VALID_MODES = frozenset({MODE_DAILY, MODE_PRACTICE, MODE_ENDLESS})


def default_session_path() -> Path:
    """Return the platform-appropriate path of the saved-game file.

    The file sits beside ``stats.json`` in the same ``wordle_clone``
    directory.

    Returns:
        Absolute path to ``session.json``.
    """
    return default_stats_path().parent / SESSION_FILE_NAME


@dataclass
class SavedGame:
    """A snapshot of one board, enough to rebuild it exactly.

    Only inputs are stored — the secret and the raw guesses. Scoring is always
    recomputed by the engine on load, so a hand-edited file cannot fabricate a
    win.

    Attributes:
        secret: The secret word for this board.
        guesses: Guesses already played, in order.
        mode: One of :data:`MODE_DAILY`, :data:`MODE_PRACTICE` or
            :data:`MODE_ENDLESS`.
        hard_mode: Whether the board was started in hard mode.
        puzzle_number: Daily puzzle index, or ``None`` for other modes.
        day: ISO date the board was started, used to expire stale dailies.
        endless_round: How many endless words have been completed.
        finished: ``True`` once the board was won or lost.
    """

    secret: str
    guesses: list[str] = field(default_factory=list)
    mode: str = MODE_DAILY
    hard_mode: bool = False
    puzzle_number: int | None = None
    day: str | None = None
    endless_round: int = 0
    finished: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable snapshot."""
        return {
            "version": SCHEMA_VERSION,
            "secret": self.secret,
            "guesses": list(self.guesses),
            "mode": self.mode,
            "hard_mode": self.hard_mode,
            "puzzle_number": self.puzzle_number,
            "day": self.day,
            "endless_round": self.endless_round,
            "finished": self.finished,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "SavedGame | None":
        """Rebuild a snapshot from untrusted JSON data.

        Args:
            data: The parsed JSON value.

        Returns:
            A :class:`SavedGame`, or ``None`` when the payload is missing,
            malformed or from an unknown schema version.
        """
        if not isinstance(data, dict) or data.get("version") != SCHEMA_VERSION:
            return None

        secret = data.get("secret")
        if not isinstance(secret, str):
            return None
        secret = secret.strip().lower()
        if len(secret) != WORD_LENGTH or not secret.isalpha() or not secret.isascii():
            return None

        raw_guesses = data.get("guesses")
        guesses: list[str] = []
        if isinstance(raw_guesses, list):
            for item in raw_guesses:
                if not isinstance(item, str):
                    return None
                word = item.strip().lower()
                if len(word) != WORD_LENGTH or not word.isalpha():
                    return None
                guesses.append(word)

        mode = data.get("mode")
        if mode not in _VALID_MODES:
            return None

        number = data.get("puzzle_number")
        if number is not None and (not isinstance(number, int) or isinstance(number, bool)):
            return None

        day = data.get("day")
        if day is not None and not isinstance(day, str):
            return None

        round_number = data.get("endless_round", 0)
        if not isinstance(round_number, int) or isinstance(round_number, bool):
            round_number = 0

        return cls(
            secret=secret,
            guesses=guesses,
            mode=mode,
            hard_mode=bool(data.get("hard_mode", False)),
            puzzle_number=number,
            day=day,
            endless_round=max(0, round_number),
            finished=bool(data.get("finished", False)),
        )


class SessionStore:
    """Load and save the current board.

    Attributes:
        path: Location of the backing JSON file.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        """Create a store.

        Args:
            path: Override for the session file. When a statistics path is
                supplied by the caller, pass its sibling here so both files
                stay together.
        """
        self.path = Path(path) if path is not None else default_session_path()

    def load(self) -> SavedGame | None:
        """Read the saved board from disk.

        Returns:
            The saved board, or ``None`` when the file is absent, unreadable
            or corrupt. A corrupt file is treated as "no saved game" rather
            than an error.
        """
        try:
            raw = self.path.read_text(encoding="utf-8")
        except (FileNotFoundError, OSError):
            return None
        try:
            return SavedGame.from_dict(json.loads(raw))
        except (json.JSONDecodeError, ValueError):
            return None

    def save(self, saved: SavedGame) -> bool:
        """Persist a board atomically.

        Args:
            saved: The board snapshot to store.

        Returns:
            ``True`` on success, ``False`` if the write failed.
        """
        return atomic_write_json(self.path, saved.to_dict())

    def clear(self) -> None:
        """Delete the saved board, ignoring a missing file."""
        try:
            self.path.unlink()
        except (FileNotFoundError, OSError):
            pass


@dataclass(frozen=True)
class ResumeState:
    """The game a front-end should show at startup.

    Attributes:
        game: A ready-to-play :class:`~wordle.engine.WordleGame`.
        saved: The snapshot backing ``game``.
        resumed: ``True`` when ``game`` replays a previously saved board.
        daily_already_done: ``True`` when today's daily puzzle is already
            finished, so the UI should offer endless mode instead.
    """

    game: WordleGame
    saved: SavedGame
    resumed: bool
    daily_already_done: bool

    @property
    def puzzle_label(self) -> str:
        """Return the label used in share text and window titles."""
        if self.saved.mode == MODE_ENDLESS:
            return f"Endless #{self.saved.endless_round + 1}"
        if self.saved.puzzle_number is None:
            return "Practice"
        return str(self.saved.puzzle_number)


class GameSession:
    """Decides which board to show and keeps it saved as it is played.

    This is the piece both front-ends share so that "remember my progress"
    and "play a new word" behave identically in the GUI and the CLI.
    """

    def __init__(
        self,
        words: WordLists,
        store: SessionStore,
        *,
        hard_mode: bool = False,
    ) -> None:
        """Create a session.

        Args:
            words: The loaded word lists.
            store: Where boards are persisted.
            hard_mode: Hard-mode preference for newly created boards.
        """
        self._words = words
        self._store = store
        self._hard_mode = hard_mode

    def _build(self, saved: SavedGame) -> WordleGame:
        """Rebuild a game by replaying a snapshot's guesses.

        Invalid or surplus stored guesses are skipped rather than raising, so
        a stale file cannot make the app unlaunchable.

        Args:
            saved: The snapshot to replay.

        Returns:
            A game whose history matches the snapshot.
        """
        game = WordleGame(saved.secret, set(self._words.allowed), saved.hard_mode)
        replayed: list[str] = []
        for word in saved.guesses:
            if game.is_over:
                break
            try:
                game.guess(word)
            except (InvalidGuessError, RuntimeError):
                continue
            replayed.append(word)
        saved.guesses = replayed
        saved.finished = game.is_over
        return game

    def resume_or_start(self, today: date | None = None) -> ResumeState:
        """Return the board to display at startup.

        The decision table is:

        * An unfinished saved board for today (or any unfinished practice or
          endless board) is resumed as-is.
        * A finished daily board for today means the daily is done; the player
          is offered endless mode.
        * Anything older is discarded and today's daily puzzle begins.

        Args:
            today: The local date; defaults to today.

        Returns:
            The :class:`ResumeState` describing what to show.
        """
        current = (today or date.today()).isoformat()
        saved = self._store.load()

        if saved is not None:
            is_stale_daily = saved.mode == MODE_DAILY and saved.day != current
            if not is_stale_daily:
                game = self._build(saved)
                if not game.is_over:
                    self._store.save(saved)
                    return ResumeState(game, saved, resumed=True, daily_already_done=False)
                if saved.mode == MODE_DAILY:
                    # Daily already solved today - offer a fresh endless word.
                    return ResumeState(game, saved, resumed=True, daily_already_done=True)
                return self._start(MODE_ENDLESS, current, saved.endless_round)

        return self._start(MODE_DAILY, current, 0)

    def _start(self, mode: str, day: str, endless_round: int) -> ResumeState:
        """Create and persist a brand-new board.

        Args:
            mode: The mode to start.
            day: Today's ISO date.
            endless_round: Rounds already completed in endless mode.

        Returns:
            A :class:`ResumeState` for the new board.
        """
        if mode == MODE_DAILY:
            secret, number = daily_word(self._words)
        else:
            secret, number = random_word(self._words), None
        saved = SavedGame(
            secret=secret,
            mode=mode,
            hard_mode=self._hard_mode,
            puzzle_number=number,
            day=day,
            endless_round=endless_round,
        )
        self._store.save(saved)
        game = WordleGame(secret, set(self._words.allowed), self._hard_mode)
        return ResumeState(game, saved, resumed=False, daily_already_done=False)

    def next_endless(
        self,
        previous: SavedGame | None = None,
        today: date | None = None,
    ) -> ResumeState:
        """Start the next endless word.

        Args:
            previous: The board just completed, used to advance the round
                counter. When ``None`` the stored board is used.
            today: The local date; defaults to today.

        Returns:
            A :class:`ResumeState` for the new random board.
        """
        source = previous if previous is not None else self._store.load()
        completed = source.endless_round if source is not None else 0
        if source is not None and source.mode == MODE_ENDLESS and source.finished:
            completed += 1
        elif source is not None and source.mode != MODE_ENDLESS:
            completed = source.endless_round
        day = (today or date.today()).isoformat()
        return self._start(MODE_ENDLESS, day, completed)

    def record_guess(self, saved: SavedGame, game: WordleGame, word: str) -> None:
        """Persist a guess that the engine has already accepted.

        Args:
            saved: The snapshot to update.
            game: The game the guess was played against.
            word: The normalized guess.
        """
        saved.guesses.append(word)
        saved.finished = game.is_over
        self._store.save(saved)

    def save_current(self, saved: SavedGame) -> bool:
        """Persist a snapshot the caller changed directly.

        Used for edits that are not guesses, such as flipping hard mode on a
        board where nothing has been played yet.

        Args:
            saved: The snapshot to store.

        Returns:
            ``True`` on success, ``False`` if the write failed.
        """
        return self._store.save(saved)

    def set_hard_mode(self, hard_mode: bool) -> None:
        """Set the hard-mode preference applied to new boards.

        Args:
            hard_mode: ``True`` to enforce revealed hints.
        """
        self._hard_mode = hard_mode


def session_path_for(stats_path: str | Path | None) -> Path | None:
    """Derive a session path that sits beside a statistics path.

    Args:
        stats_path: A custom statistics path, or ``None`` for the default.

    Returns:
        The sibling ``session.json``, or ``None`` when ``stats_path`` is
        ``None`` so the default location is used.
    """
    if stats_path is None:
        return None
    return Path(stats_path).parent / SESSION_FILE_NAME
