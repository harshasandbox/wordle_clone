"""Tests for statistics persistence and share-grid rendering."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wordle.engine import WordleGame
from wordle.models import GameStatus, LetterState
from wordle.stats import (
    StatsStore,
    Statistics,
    default_stats_path,
    format_stats,
    share_text,
)


@pytest.fixture()
def store(tmp_path: Path) -> StatsStore:
    """Return a store backed by a temporary file."""
    return StatsStore(tmp_path / "stats.json")


def test_defaults_when_file_missing(store: StatsStore) -> None:
    """A missing file yields zeroed statistics."""
    stats = store.load()
    assert stats.games_played == 0
    assert stats.win_percentage == 0
    assert stats.guess_distribution == {str(n): 0 for n in range(1, 7)}


def test_save_and_load_round_trip(store: StatsStore) -> None:
    """Saved statistics are read back unchanged."""
    stats = Statistics(games_played=3, games_won=2, current_streak=2, max_streak=2)
    assert store.save(stats) is True
    loaded = store.load()
    assert loaded.games_played == 3
    assert loaded.games_won == 2
    assert loaded.win_percentage == 67


def test_save_is_atomic_and_leaves_no_temp_files(store: StatsStore) -> None:
    """Only the stats file remains after a save."""
    store.save(Statistics(games_played=1, games_won=1))
    assert sorted(p.name for p in store.path.parent.iterdir()) == ["stats.json"]


def test_corrupt_file_resets_to_defaults(store: StatsStore) -> None:
    """Invalid JSON is replaced by defaults instead of raising."""
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text("{not json at all", encoding="utf-8")
    assert store.load().games_played == 0


def test_partially_invalid_file_is_sanitised(store: StatsStore) -> None:
    """Bad field types fall back to defaults field by field."""
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(
        json.dumps(
            {
                "games_played": 5,
                "games_won": "many",
                "current_streak": -3,
                "guess_distribution": {"1": 2, "2": "x", "9": 7},
            }
        ),
        encoding="utf-8",
    )
    stats = store.load()
    assert stats.games_played == 5
    assert stats.games_won == 0
    assert stats.current_streak == 0
    assert stats.guess_distribution["1"] == 2
    assert stats.guess_distribution["2"] == 0


def test_record_win_updates_distribution_and_streak(store: StatsStore) -> None:
    """A daily win increments totals, distribution and streaks."""
    stats = store.record_game(GameStatus.WON, 4, puzzle_number=100)
    assert stats.games_played == 1
    assert stats.games_won == 1
    assert stats.guess_distribution["4"] == 1
    assert stats.current_streak == 1
    assert stats.max_streak == 1
    assert stats.last_completed_puzzle_number == 100


def test_consecutive_days_extend_streak(store: StatsStore) -> None:
    """Winning on consecutive days extends the streak."""
    store.record_game(GameStatus.WON, 3, puzzle_number=100)
    store.record_game(GameStatus.WON, 2, puzzle_number=101)
    stats = store.record_game(GameStatus.WON, 5, puzzle_number=102)
    assert stats.current_streak == 3
    assert stats.max_streak == 3


def test_skipped_day_restarts_streak(store: StatsStore) -> None:
    """A gap in days restarts the streak at one but keeps the maximum."""
    store.record_game(GameStatus.WON, 3, puzzle_number=100)
    store.record_game(GameStatus.WON, 3, puzzle_number=101)
    stats = store.record_game(GameStatus.WON, 3, puzzle_number=105)
    assert stats.current_streak == 1
    assert stats.max_streak == 2


def test_loss_resets_streak(store: StatsStore) -> None:
    """A loss zeroes the current streak but preserves the maximum."""
    store.record_game(GameStatus.WON, 3, puzzle_number=100)
    stats = store.record_game(GameStatus.LOST, 6, puzzle_number=101)
    assert stats.current_streak == 0
    assert stats.max_streak == 1
    assert stats.games_played == 2
    assert stats.games_won == 1


def test_same_daily_puzzle_not_double_counted(store: StatsStore) -> None:
    """Replaying a recorded daily puzzle changes nothing."""
    store.record_game(GameStatus.WON, 3, puzzle_number=100)
    stats = store.record_game(GameStatus.WON, 1, puzzle_number=100)
    assert stats.games_played == 1
    assert stats.guess_distribution["1"] == 0


def test_practice_games_do_not_affect_streaks(store: StatsStore) -> None:
    """Practice games count toward totals only."""
    stats = store.record_game(GameStatus.WON, 2, puzzle_number=None)
    assert stats.games_played == 1
    assert stats.guess_distribution["2"] == 1
    assert stats.current_streak == 0
    assert stats.last_completed_puzzle_number is None


def test_record_in_progress_game_rejected(store: StatsStore) -> None:
    """Only finished games can be recorded."""
    with pytest.raises(ValueError):
        store.record_game(GameStatus.IN_PROGRESS, 1, puzzle_number=1)


def test_default_stats_path_is_absolute() -> None:
    """The default path points inside a user config directory."""
    path = default_stats_path()
    assert path.is_absolute()
    assert path.name == "stats.json"
    assert path.parent.name == "wordle_clone"


def test_share_text_matches_expected_grid() -> None:
    """The share grid uses the documented emoji layout."""
    game = WordleGame("alloy", {"alloy", "lulls", "crane", "slate"})
    game.guess("crane")
    game.guess("lulls")
    game.guess("alloy")
    expected = "\n".join(
        [
            "Wordle 1234 3/6",
            "",
            "\u2B1B\u2B1B\U0001F7E8\u2B1B\u2B1B",
            "\U0001F7E8\u2B1B\U0001F7E9\u2B1B\u2B1B",
            "\U0001F7E9\U0001F7E9\U0001F7E9\U0001F7E9\U0001F7E9",
        ]
    )
    assert share_text("1234", game.history, game.status) == expected


def test_share_text_loss_uses_x() -> None:
    """A loss is reported as X/6."""
    game = WordleGame("alloy", {"alloy", "crane"})
    game.guess("crane")
    text = share_text("7", game.history, GameStatus.LOST)
    assert text.startswith("Wordle 7 X/6")


def test_share_text_hard_mode_asterisk() -> None:
    """Hard mode appends an asterisk to the score."""
    game = WordleGame("alloy", {"alloy"}, hard_mode=True)
    game.guess("alloy")
    text = share_text("7", game.history, game.status, hard_mode=True)
    assert text.splitlines()[0] == "Wordle 7 1/6*"


def test_emoji_mapping() -> None:
    """Each state maps to its documented emoji square."""
    assert LetterState.CORRECT.emoji == "\U0001F7E9"
    assert LetterState.PRESENT.emoji == "\U0001F7E8"
    assert LetterState.ABSENT.emoji == "\u2B1B"


def test_format_stats_includes_distribution() -> None:
    """The text summary lists every attempt bucket."""
    text = format_stats(Statistics(games_played=2, games_won=1))
    assert "STATISTICS" in text
    assert "GUESS DISTRIBUTION" in text
    for attempt in range(1, 7):
        assert f"  {attempt} " in text
