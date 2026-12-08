"""Tests for saved-game persistence, resume and endless mode."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from wordle.engine import WordleGame
from wordle.models import GameStatus
from wordle.session import (
    MODE_DAILY,
    MODE_ENDLESS,
    SCHEMA_VERSION,
    SESSION_FILE_NAME,
    GameSession,
    SavedGame,
    SessionStore,
    default_session_path,
    session_path_for,
)
from wordle.words import WordLists, daily_word


ANSWERS: tuple[str, ...] = ("crane", "slate", "pride", "ghost", "lumen")

#: Valid guesses that are never answers, so guessing them can never win.
NEVER_ANSWER = ("tares", "adieu", "sorry", "lulls", "alloy")


@pytest.fixture()
def words() -> WordLists:
    """Return a small deterministic word list."""
    return WordLists(
        answers=ANSWERS,
        allowed=frozenset(ANSWERS + NEVER_ANSWER),
        source="test",
    )


@pytest.fixture()
def store(tmp_path: Path) -> SessionStore:
    """Return a store backed by a temporary file."""
    return SessionStore(tmp_path / SESSION_FILE_NAME)


TODAY = date(2024, 5, 17)


# ---------------------------------------------------------------- SavedGame

def test_round_trip_preserves_every_field(store: SessionStore) -> None:
    """A saved board reloads with identical values."""
    saved = SavedGame(
        secret="crane",
        guesses=["slate", "pride"],
        mode=MODE_ENDLESS,
        hard_mode=True,
        puzzle_number=None,
        day=TODAY.isoformat(),
        endless_round=3,
        finished=False,
    )
    assert store.save(saved) is True

    loaded = store.load()
    assert loaded is not None
    assert loaded == saved


def test_load_returns_none_when_file_missing(tmp_path: Path) -> None:
    """A missing file is simply "no saved game"."""
    assert SessionStore(tmp_path / "nope.json").load() is None


def test_load_returns_none_on_corrupt_json(store: SessionStore) -> None:
    """Unparseable JSON is treated as no saved game, not an error."""
    store.path.write_text("{not json at all", encoding="utf-8")
    assert store.load() is None


def test_load_rejects_unknown_schema_version(store: SessionStore) -> None:
    """A future schema version is ignored rather than mis-read."""
    payload = SavedGame(secret="crane", day=TODAY.isoformat()).to_dict()
    payload["version"] = SCHEMA_VERSION + 1
    store.path.write_text(json.dumps(payload), encoding="utf-8")
    assert store.load() is None


@pytest.mark.parametrize(
    "secret",
    ["", "four", "toolong", "cr4ne", "crané"],
)
def test_load_rejects_malformed_secret(store: SessionStore, secret: str) -> None:
    """Only real five-letter ASCII words are accepted as secrets."""
    payload = SavedGame(secret="crane", day=TODAY.isoformat()).to_dict()
    payload["secret"] = secret
    store.path.write_text(json.dumps(payload), encoding="utf-8")
    assert store.load() is None


def test_load_rejects_malformed_guess(store: SessionStore) -> None:
    """A bad entry in the guess list invalidates the whole snapshot."""
    payload = SavedGame(secret="crane", guesses=["slate"], day=TODAY.isoformat()).to_dict()
    payload["guesses"] = ["slate", 42]
    store.path.write_text(json.dumps(payload), encoding="utf-8")
    assert store.load() is None


def test_load_rejects_unknown_mode(store: SessionStore) -> None:
    """Modes outside the known set are rejected."""
    payload = SavedGame(secret="crane", day=TODAY.isoformat()).to_dict()
    payload["mode"] = "tournament"
    store.path.write_text(json.dumps(payload), encoding="utf-8")
    assert store.load() is None


def test_clear_removes_file_and_tolerates_absence(store: SessionStore) -> None:
    """Clearing is idempotent."""
    store.save(SavedGame(secret="crane", day=TODAY.isoformat()))
    assert store.path.exists()
    store.clear()
    assert not store.path.exists()
    store.clear()  # must not raise


# ------------------------------------------------------------- resume logic

def test_first_run_starts_todays_daily(words: WordLists, store: SessionStore) -> None:
    """With no saved file the daily puzzle begins."""
    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.resumed is False
    assert state.daily_already_done is False
    assert state.saved.mode == MODE_DAILY
    assert state.saved.secret == daily_word(words)[0]
    assert state.game.attempts_used == 0
    assert store.load() is not None


def test_unfinished_daily_is_resumed_with_history(
    words: WordLists, store: SessionStore
) -> None:
    """Saved guesses are replayed so the board looks untouched."""
    secret, number = daily_word(words)
    store.save(SavedGame(
        secret=secret,
        guesses=["tares", "adieu"],
        mode=MODE_DAILY,
        puzzle_number=number,
        day=TODAY.isoformat(),
    ))

    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.resumed is True
    assert state.daily_already_done is False
    assert state.game.attempts_used == 2
    assert [r.guess for r in state.game.history] == ["tares", "adieu"]


def test_scoring_is_recomputed_not_trusted(words: WordLists, store: SessionStore) -> None:
    """Replay derives states from the engine, so the file cannot fake a win."""
    secret, number = daily_word(words)
    store.save(SavedGame(
        secret=secret,
        guesses=["tares"],
        mode=MODE_DAILY,
        puzzle_number=number,
        day=TODAY.isoformat(),
    ))

    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.game.status is GameStatus.IN_PROGRESS
    fresh = WordleGame(secret, set(words.allowed), False)
    expected = fresh.guess("tares")
    assert state.game.history[0].letters == expected.letters


def test_finished_daily_flags_already_done(words: WordLists, store: SessionStore) -> None:
    """Solving today's daily makes the UI offer endless mode."""
    secret, number = daily_word(words)
    store.save(SavedGame(
        secret=secret,
        guesses=[secret],
        mode=MODE_DAILY,
        puzzle_number=number,
        day=TODAY.isoformat(),
    ))

    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.daily_already_done is True
    assert state.game.is_over is True


def test_stale_daily_is_discarded(words: WordLists, store: SessionStore) -> None:
    """Yesterday's board never blocks today's puzzle."""
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    store.save(SavedGame(
        secret="ghost",
        guesses=["slate"],
        mode=MODE_DAILY,
        puzzle_number=1,
        day=yesterday,
    ))

    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.resumed is False
    assert state.daily_already_done is False
    assert state.saved.day == TODAY.isoformat()
    assert state.game.attempts_used == 0


def test_unfinished_endless_resumes_across_days(
    words: WordLists, store: SessionStore
) -> None:
    """Endless boards are not tied to a date."""
    store.save(SavedGame(
        secret="ghost",
        guesses=["tares"],
        mode=MODE_ENDLESS,
        day=(TODAY - timedelta(days=9)).isoformat(),
        endless_round=4,
    ))

    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.resumed is True
    assert state.saved.mode == MODE_ENDLESS
    assert state.game.attempts_used == 1


def test_finished_endless_starts_a_new_word(words: WordLists, store: SessionStore) -> None:
    """A completed endless board rolls straight into the next one."""
    store.save(SavedGame(
        secret="ghost",
        guesses=["ghost"],
        mode=MODE_ENDLESS,
        day=TODAY.isoformat(),
        endless_round=2,
    ))

    state = GameSession(words, store).resume_or_start(TODAY)

    assert state.saved.mode == MODE_ENDLESS
    assert state.game.attempts_used == 0


def test_replay_skips_invalid_stored_guesses(
    words: WordLists, store: SessionStore
) -> None:
    """A hand-edited file with unusable guesses still loads."""
    secret, number = daily_word(words)
    saved = SavedGame(
        secret=secret,
        guesses=["tares", "zzzzz", "adieu"],
        mode=MODE_DAILY,
        puzzle_number=number,
        day=TODAY.isoformat(),
    )
    store.path.write_text(json.dumps(saved.to_dict()), encoding="utf-8")

    state = GameSession(words, store).resume_or_start(TODAY)

    assert [r.guess for r in state.game.history] == ["tares", "adieu"]
    assert state.saved.guesses == ["tares", "adieu"]


def test_hard_mode_preference_applies_to_new_boards(
    words: WordLists, store: SessionStore
) -> None:
    """A new board honours the session's hard-mode setting."""
    state = GameSession(words, store, hard_mode=True).resume_or_start(TODAY)

    assert state.game.hard_mode is True
    assert state.saved.hard_mode is True


# ------------------------------------------------------------ endless mode

def test_next_endless_increments_after_finished_round(
    words: WordLists, store: SessionStore
) -> None:
    """Completing an endless word advances the counter."""
    session = GameSession(words, store)
    previous = SavedGame(
        secret="ghost",
        guesses=["ghost"],
        mode=MODE_ENDLESS,
        day=TODAY.isoformat(),
        endless_round=1,
        finished=True,
    )

    state = session.next_endless(previous, TODAY)

    assert state.saved.endless_round == 2
    assert state.puzzle_label == "Endless #3"


def test_next_endless_from_daily_keeps_counter(
    words: WordLists, store: SessionStore
) -> None:
    """Switching from the daily puzzle starts at the first endless round."""
    session = GameSession(words, store)
    previous = SavedGame(
        secret="crane",
        guesses=["crane"],
        mode=MODE_DAILY,
        puzzle_number=7,
        day=TODAY.isoformat(),
        finished=True,
    )

    state = session.next_endless(previous, TODAY)

    assert state.saved.mode == MODE_ENDLESS
    assert state.saved.endless_round == 0
    assert state.puzzle_label == "Endless #1"
    assert state.saved.puzzle_number is None


def test_next_endless_reads_store_when_no_previous(
    words: WordLists, store: SessionStore
) -> None:
    """Omitting the previous board falls back to the saved one."""
    store.save(SavedGame(
        secret="ghost",
        guesses=["ghost"],
        mode=MODE_ENDLESS,
        day=TODAY.isoformat(),
        endless_round=5,
        finished=True,
    ))

    state = GameSession(words, store).next_endless(None, TODAY)

    assert state.saved.endless_round == 6


def test_endless_board_is_persisted_immediately(
    words: WordLists, store: SessionStore
) -> None:
    """The new endless word survives a crash before the first guess."""
    state = GameSession(words, store).next_endless(None, TODAY)

    reloaded = store.load()
    assert reloaded is not None
    assert reloaded.secret == state.saved.secret
    assert reloaded.mode == MODE_ENDLESS


# ------------------------------------------------------------- persistence

def test_record_guess_persists_progress(words: WordLists, store: SessionStore) -> None:
    """Each accepted guess is written straight to disk."""
    session = GameSession(words, store)
    state = session.resume_or_start(TODAY)

    state.game.guess("tares")
    session.record_guess(state.saved, state.game, "tares")

    reloaded = store.load()
    assert reloaded is not None
    assert reloaded.guesses == ["tares"]
    assert reloaded.finished is False


def test_record_guess_marks_finish(words: WordLists, store: SessionStore) -> None:
    """Winning flips the finished flag on disk."""
    session = GameSession(words, store)
    state = session.resume_or_start(TODAY)
    secret = state.saved.secret

    state.game.guess(secret)
    session.record_guess(state.saved, state.game, secret)

    reloaded = store.load()
    assert reloaded is not None
    assert reloaded.finished is True


def test_save_current_persists_direct_edits(
    words: WordLists, store: SessionStore
) -> None:
    """Non-guess changes, such as hard mode, can be saved too."""
    session = GameSession(words, store)
    state = session.resume_or_start(TODAY)

    state.saved.hard_mode = True
    assert session.save_current(state.saved) is True

    reloaded = store.load()
    assert reloaded is not None
    assert reloaded.hard_mode is True


def test_set_hard_mode_only_affects_future_boards(
    words: WordLists, store: SessionStore
) -> None:
    """Toggling the preference does not rewrite the active board."""
    session = GameSession(words, store)
    session.resume_or_start(TODAY)
    session.set_hard_mode(True)

    assert store.load().hard_mode is False
    assert session.next_endless(None, TODAY).game.hard_mode is True


# ------------------------------------------------------------------- paths

def test_session_path_sits_beside_stats(tmp_path: Path) -> None:
    """A custom stats path yields a sibling session file."""
    result = session_path_for(tmp_path / "custom" / "stats.json")
    assert result == tmp_path / "custom" / SESSION_FILE_NAME


def test_session_path_for_none_uses_default() -> None:
    """No override means the store picks the platform default."""
    assert session_path_for(None) is None


def test_default_session_path_is_named_session_json() -> None:
    """The default path points at session.json in the app directory."""
    assert default_session_path().name == SESSION_FILE_NAME


def test_puzzle_label_for_daily_and_practice() -> None:
    """Labels match what the share text and titles expect."""
    from wordle.session import ResumeState

    game = WordleGame("crane", {"crane"}, False)
    daily = SavedGame(secret="crane", mode=MODE_DAILY, puzzle_number=42)
    practice = SavedGame(secret="crane", mode="practice", puzzle_number=None)

    assert ResumeState(game, daily, False, False).puzzle_label == "42"
    assert ResumeState(game, practice, False, False).puzzle_label == "Practice"
