"""Persistent statistics and share-grid rendering.

Statistics live in a small JSON file under a platform-appropriate config
directory. Writes are atomic (temp file plus :func:`os.replace`) so a crash
mid-save cannot corrupt the file, and a corrupt or missing file silently
resets to defaults rather than crashing the game.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from wordle.models import MAX_ATTEMPTS, GameStatus, GuessResult

APP_DIR_NAME = "wordle_clone"
STATS_FILE_NAME = "stats.json"


def default_stats_path() -> Path:
    """Return the platform-appropriate path of the statistics file.

    Returns:
        ``%APPDATA%/wordle_clone/stats.json`` on Windows, otherwise
        ``$XDG_CONFIG_HOME/wordle_clone/stats.json`` falling back to
        ``~/.config/wordle_clone/stats.json``.
    """
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR_NAME / STATS_FILE_NAME


def atomic_write_json(path: Path, data: Any) -> bool:
    """Write JSON to ``path`` atomically.

    The payload is written to a temporary file in the same directory, flushed
    and fsynced, then moved into place with :func:`os.replace`. A crash can
    therefore never leave a half-written file behind.

    Args:
        path: Destination file; parent directories are created as needed.
        data: Any JSON-serialisable object.

    Returns:
        ``True`` on success, ``False`` if the write failed (for example a
        read-only directory). Never raises, because losing persisted state
        must not interrupt a game.
    """
    payload = json.dumps(data, indent=2, sort_keys=True)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            temp_name = handle.name
        os.replace(temp_name, path)
        return True
    except OSError:
        return False


@dataclass
class Statistics:
    """Aggregate play statistics.

    Attributes:
        games_played: Total completed games that counted toward stats.
        games_won: How many of those were wins.
        current_streak: Consecutive daily wins up to the last completed day.
        max_streak: Best ``current_streak`` ever reached.
        guess_distribution: Wins keyed by attempt count (``"1"``–``"6"``).
        last_completed_puzzle_number: Highest daily puzzle already recorded, or
            ``None`` if no daily puzzle has been completed.
    """

    games_played: int = 0
    games_won: int = 0
    current_streak: int = 0
    max_streak: int = 0
    guess_distribution: dict[str, int] = field(
        default_factory=lambda: {str(n): 0 for n in range(1, MAX_ATTEMPTS + 1)}
    )
    last_completed_puzzle_number: int | None = None

    @property
    def games_lost(self) -> int:
        """Return the number of completed games that were losses."""
        return self.games_played - self.games_won

    @property
    def win_percentage(self) -> int:
        """Return the win rate as a rounded whole percentage."""
        if self.games_played == 0:
            return 0
        return round(self.games_won * 100 / self.games_played)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable snapshot including derived fields."""
        data = asdict(self)
        data["win_percentage"] = self.win_percentage
        return data

    @classmethod
    def from_dict(cls, data: Any) -> "Statistics":
        """Rebuild statistics from untrusted JSON data.

        Unknown keys are ignored and malformed values fall back to defaults,
        so a hand-edited or truncated file can never raise.

        Args:
            data: The parsed JSON value.

        Returns:
            A :class:`Statistics` instance.
        """
        stats = cls()
        if not isinstance(data, dict):
            return stats

        for name in ("games_played", "games_won", "current_streak", "max_streak"):
            value = data.get(name)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                setattr(stats, name, value)

        last = data.get("last_completed_puzzle_number")
        if isinstance(last, int) and not isinstance(last, bool) and last >= 0:
            stats.last_completed_puzzle_number = last

        distribution = data.get("guess_distribution")
        if isinstance(distribution, dict):
            for attempt in range(1, MAX_ATTEMPTS + 1):
                value = distribution.get(str(attempt), distribution.get(attempt))
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    stats.guess_distribution[str(attempt)] = value

        # Keep the object internally consistent even if the file was not.
        stats.games_won = min(stats.games_won, stats.games_played)
        stats.max_streak = max(stats.max_streak, stats.current_streak)
        return stats


class StatsStore:
    """Load, update and save :class:`Statistics`.

    Attributes:
        path: Location of the backing JSON file.
    """

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        """Create a store.

        Args:
            path: Override for the statistics file; defaults to
                :func:`default_stats_path`.
        """
        self.path = Path(path) if path is not None else default_stats_path()

    def load(self) -> Statistics:
        """Read statistics from disk.

        Returns:
            The stored statistics, or fresh defaults when the file is missing,
            unreadable or corrupt.
        """
        try:
            raw = self.path.read_text(encoding="utf-8")
        except (FileNotFoundError, OSError):
            return Statistics()
        try:
            return Statistics.from_dict(json.loads(raw))
        except (json.JSONDecodeError, ValueError):
            return Statistics()

    def save(self, stats: Statistics) -> bool:
        """Write statistics atomically.

        Args:
            stats: The statistics to persist.

        Returns:
            ``True`` on success, ``False`` when the write failed (for example
            a read-only home directory). Failing to save never raises, because
            losing stats must not end a game.
        """
        return atomic_write_json(self.path, stats.to_dict())

    def record_game(
        self,
        status: GameStatus,
        attempts_used: int,
        *,
        puzzle_number: int | None = None,
    ) -> Statistics:
        """Record a finished game and persist the result.

        Practice games (``puzzle_number is None``) update totals and the guess
        distribution but never touch streaks. A daily puzzle that has already
        been recorded is ignored, so replaying it cannot inflate the stats.

        Args:
            status: Must be :attr:`~wordle.models.GameStatus.WON` or
                :attr:`~wordle.models.GameStatus.LOST`.
            attempts_used: Guesses taken; only meaningful for a win.
            puzzle_number: The daily puzzle index, or ``None`` for practice.

        Returns:
            The updated statistics (unchanged when the game was skipped).

        Raises:
            ValueError: If ``status`` is still in progress.
        """
        if not status.is_over:
            raise ValueError("Only finished games can be recorded.")

        stats = self.load()
        is_daily = puzzle_number is not None
        if is_daily:
            last = stats.last_completed_puzzle_number
            if last is not None and puzzle_number is not None and puzzle_number <= last:
                return stats

        won = status is GameStatus.WON
        stats.games_played += 1
        if won:
            stats.games_won += 1
            key = str(min(max(attempts_used, 1), MAX_ATTEMPTS))
            stats.guess_distribution[key] = stats.guess_distribution.get(key, 0) + 1

        if is_daily and puzzle_number is not None:
            previous = stats.last_completed_puzzle_number
            if won:
                consecutive = previous is not None and puzzle_number == previous + 1
                stats.current_streak = stats.current_streak + 1 if consecutive else 1
                stats.max_streak = max(stats.max_streak, stats.current_streak)
            else:
                stats.current_streak = 0
            stats.last_completed_puzzle_number = puzzle_number

        self.save(stats)
        return stats


def share_text(
    puzzle_label: str,
    history: Iterable[GuessResult],
    status: GameStatus,
    *,
    hard_mode: bool = False,
) -> str:
    """Render the spoiler-free share grid.

    Args:
        puzzle_label: Puzzle identifier, for example ``"1234"`` or
            ``"Practice"``.
        history: The scored guesses in play order.
        status: Final game status; a loss is reported as ``X/6``.
        hard_mode: When ``True``, an asterisk is appended to the score.

    Returns:
        A multi-line string: a header line, a blank line, then one emoji row
        per guess.
    """
    rows = [result.emoji_row for result in history]
    score = f"{len(rows)}/{MAX_ATTEMPTS}" if status is GameStatus.WON else f"X/{MAX_ATTEMPTS}"
    header = f"Wordle {puzzle_label} {score}{'*' if hard_mode else ''}"
    return "\n".join([header, "", *rows])


def format_stats(stats: Statistics) -> str:
    """Render statistics as plain text for the CLI and dialogs.

    Args:
        stats: The statistics to render.

    Returns:
        A multi-line summary including a bar chart of the guess distribution.
    """
    lines = [
        "STATISTICS",
        f"  Played {stats.games_played}   Win % {stats.win_percentage}"
        f"   Current streak {stats.current_streak}   Max streak {stats.max_streak}",
        "",
        "GUESS DISTRIBUTION",
    ]
    peak = max(stats.guess_distribution.values(), default=0)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        count = stats.guess_distribution.get(str(attempt), 0)
        width = 0 if peak == 0 else max(1, round(count * 20 / peak)) if count else 0
        lines.append(f"  {attempt} {'#' * width} {count}")
    return "\n".join(lines)
