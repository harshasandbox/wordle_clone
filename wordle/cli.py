"""Terminal front-end with ANSI colours.

Rendering degrades gracefully: when ``NO_COLOR`` is set or stdout is not a
TTY, tiles fall back to ``[A]`` / ``(A)`` / `` A `` so the board stays readable
in pipes and log files. On Windows, virtual-terminal processing is enabled
before any escape sequence is printed, so no third-party colour library is
needed.
"""

from __future__ import annotations

import os
import sys
from typing import Callable

from wordle.engine import WordleGame
from wordle.models import GameStatus, InvalidGuessError, LetterState
from wordle.session import GameSession, ResumeState, SessionStore, session_path_for
from wordle.stats import StatsStore, format_stats, share_text
from wordle.words import WordLists, random_word

RESET = "\033[0m"
BOLD = "\033[1m"
_BACKGROUNDS: dict[LetterState, str] = {
    LetterState.CORRECT: "\033[42m\033[30m",
    LetterState.PRESENT: "\033[43m\033[30m",
    LetterState.ABSENT: "\033[100m\033[97m",
}
_PLAIN: dict[LetterState, tuple[str, str]] = {
    LetterState.CORRECT: ("[", "]"),
    LetterState.PRESENT: ("(", ")"),
    LetterState.ABSENT: (" ", " "),
}
KEYBOARD_ROWS: tuple[str, ...] = ("qwertyuiop", "asdfghjkl", "zxcvbnm")

HELP_TEXT = """
Guess the 5-letter word in 6 tries. After each guess the tiles show how close
you were:
  green  - right letter, right spot
  yellow - right letter, wrong spot
  gray   - letter is not in the word

Your progress is saved automatically, so you can quit and pick up where you
left off. Once today's puzzle is done you can keep playing random words in
endless mode.

Commands: :help  :new (new endless word)  :stats  :share  :quit
""".strip()


def enable_windows_ansi() -> None:
    """Enable ANSI escape handling on legacy Windows consoles.

    Uses ``SetConsoleMode`` with ``ENABLE_VIRTUAL_TERMINAL_PROCESSING`` and
    silently does nothing on non-Windows platforms or if the call fails.
    """
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except (ImportError, OSError, AttributeError):
        pass


def colors_enabled(stream: object | None = None) -> bool:
    """Decide whether ANSI colours should be used.

    Args:
        stream: The output stream to test; defaults to ``sys.stdout``.

    Returns:
        ``False`` when ``NO_COLOR`` is set or the stream is not a TTY.
    """
    if os.environ.get("NO_COLOR"):
        return False
    target = stream if stream is not None else sys.stdout
    isatty = getattr(target, "isatty", None)
    return bool(isatty and isatty())


class CliRenderer:
    """Turns game state into printable strings.

    Attributes:
        use_color: Whether ANSI sequences are emitted.
    """

    def __init__(self, use_color: bool) -> None:
        """Create a renderer.

        Args:
            use_color: ``True`` to emit ANSI colours, ``False`` for the plain
                bracket notation.
        """
        self.use_color = use_color

    def tile(self, letter: str, state: LetterState | None) -> str:
        """Render one tile.

        Args:
            letter: The letter to show, or a space for an empty tile.
            state: The letter's state, or ``None`` for an unplayed tile.

        Returns:
            A three-character-wide tile string.
        """
        glyph = letter.upper() if letter.strip() else " "
        if state is None:
            return f" {glyph} " if not self.use_color else f"\033[90m[{glyph}]{RESET}"
        if not self.use_color:
            left, right = _PLAIN[state]
            return f"{left}{glyph}{right}"
        return f"{_BACKGROUNDS[state]} {glyph} {RESET}"

    def board(self, game: WordleGame) -> str:
        """Render the full 6x5 board including empty rows.

        Args:
            game: The game to render.

        Returns:
            The board as a multi-line string.
        """
        lines: list[str] = []
        for result in game.history:
            lines.append(" ".join(self.tile(r.letter, r.state) for r in result.letters))
        for _ in range(game.attempts_left):
            lines.append(" ".join(self.tile(" ", None) for _ in range(game.WORD_LENGTH)))
        return "\n".join(f"  {line}" for line in lines)

    def keyboard(self, game: WordleGame) -> str:
        """Render a QWERTY keyboard coloured by the game's keyboard states.

        Args:
            game: The game whose keyboard states are used.

        Returns:
            Three indented keyboard rows.
        """
        states = game.keyboard_states
        lines: list[str] = []
        for indent, row in zip(("  ", "   ", "     "), KEYBOARD_ROWS):
            keys = [self.tile(letter, states.get(letter)) for letter in row]
            lines.append(indent + "".join(keys))
        return "\n".join(lines)


class CliApp:
    """Interactive terminal game loop.

    Attributes:
        words: The loaded word lists.
        store: Statistics store used for recording finished games.
    """

    def __init__(
        self,
        words: WordLists,
        *,
        practice: bool = False,
        hard_mode: bool = False,
        forced_word: str | None = None,
        seed: int | None = None,
        store: StatsStore | None = None,
        session_store: SessionStore | None = None,
        input_fn: Callable[[str], str] = input,
    ) -> None:
        """Create the app.

        Args:
            words: Loaded word lists.
            practice: Use a random word instead of the daily puzzle.
            hard_mode: Enforce revealed hints.
            forced_word: Debug override for the secret word.
            seed: Seed for reproducible practice words.
            store: Statistics store; defaults to the user's config location.
            session_store: Saved-game store used to remember progress;
                defaults to the user's config location.
            input_fn: Injection point for tests; defaults to :func:`input`.
        """
        self.words = words
        self.store = store or StatsStore()
        self._practice = practice or forced_word is not None
        self._hard_mode = hard_mode
        self._forced_word = forced_word.strip().lower() if forced_word else None
        self._seed = seed
        self._input = input_fn
        self._renderer = CliRenderer(colors_enabled())

        # Transient modes (--practice, --word, --seed) are never persisted, so
        # a debug board can't overwrite a real saved game.
        self._transient = self._practice or self._seed is not None
        self._session: GameSession | None = None
        self._state: ResumeState | None = None
        self._label = "Practice"
        self._resumed = False
        self._daily_done = False

        if self._transient:
            self._game, self._puzzle_number = self._new_transient_game()
        else:
            self._session = GameSession(
                words,
                session_store or SessionStore(),
                hard_mode=hard_mode,
            )
            self._load_from_session(self._session.resume_or_start())

    def _load_from_session(self, state: ResumeState) -> None:
        """Adopt a board produced by the session layer.

        Args:
            state: The :class:`~wordle.session.ResumeState` to display.
        """
        self._state = state
        self._game = state.game
        self._label = state.puzzle_label
        self._resumed = state.resumed
        self._daily_done = state.daily_already_done
        # Only true daily puzzles feed the streak counters.
        self._puzzle_number = (
            state.saved.puzzle_number if state.saved.mode == "daily" else None
        )

    def _new_transient_game(self) -> tuple[WordleGame, int | None]:
        """Create an unsaved game for practice or debug flags.

        Returns:
            The game and its daily puzzle number (always ``None`` here).
        """
        if self._forced_word is not None:
            return WordleGame(self._forced_word, set(self.words.allowed), self._hard_mode), None
        secret = random_word(self.words, self._seed)
        return WordleGame(secret, set(self.words.allowed), self._hard_mode), None

    @property
    def _puzzle_label(self) -> str:
        """Return the label used in the share text."""
        if self._state is not None:
            return self._state.puzzle_label
        return "Practice" if self._puzzle_number is None else str(self._puzzle_number)

    def run(self) -> int:
        """Run the interactive loop until the player quits.

        Returns:
            A process exit code: ``0`` for a normal exit.
        """
        enable_windows_ansi()
        self._print_title()

        if self._daily_done:
            # Today's daily is already complete; show it, then offer endless.
            self._draw()
            print(f"  You've already finished today's Wordle "
                  f"({self._game.reveal_answer().upper()}).")
            print("  Daily puzzles reset at midnight.\n")
            if not self._offer_next_word(first_prompt=True):
                return 0

        elif self._resumed and self._game.attempts_used > 0:
            print(f"  Resuming your game - {self._game.attempts_used} of "
                  f"{self._game.MAX_ATTEMPTS} guesses used.\n")
            self._draw()
        else:
            self._draw()

        while True:
            try:
                raw = self._input(f"Guess {self._game.attempts_used + 1}/"
                                  f"{self._game.MAX_ATTEMPTS} > ")
            except (EOFError, KeyboardInterrupt):
                print("\nProgress saved. Thanks for playing!")
                return 0

            command = raw.strip().lower()
            if command.startswith(":"):
                if self._handle_command(command):
                    return 0
                continue
            if not command:
                continue

            try:
                result = self._game.guess(command)
            except InvalidGuessError as error:
                print(f"  ! {error}")
                continue

            if self._session is not None and self._state is not None:
                self._session.record_guess(self._state.saved, self._game, result.guess)

            self._draw()
            if self._game.is_over:
                self._finish()
                if not self._offer_next_word():
                    return 0

    def _print_title(self) -> None:
        """Print the banner for the current board."""
        if self._state is not None:
            label = self._state.puzzle_label
            title = f"WORDLE {label}" if label.startswith("Endless") else f"WORDLE #{label}"
            if label == "Practice":
                title = "WORDLE (practice)"
        else:
            title = "WORDLE (practice)"
        suffix = " (hard mode)" if self._hard_mode else ""
        bold = BOLD if self._renderer.use_color else ""
        reset = RESET if self._renderer.use_color else ""
        print(f"\n{bold}{title}{suffix}{reset}")
        print("Type :help for commands.\n")

    def _handle_command(self, command: str) -> bool:
        """Execute a ``:`` command.

        Args:
            command: The lowercase command including its colon.

        Returns:
            ``True`` when the app should exit.
        """
        if command in (":quit", ":q", ":exit"):
            print(f"The word was {self._game.reveal_answer().upper()}. Bye!")
            return True
        if command in (":help", ":h", ":?"):
            print(HELP_TEXT)
        elif command in (":new", ":n"):
            if self._session is not None and self._state is not None:
                self._load_from_session(self._session.next_endless(self._state.saved))
            else:
                self._forced_word = None
                self._seed = None
                self._game, self._puzzle_number = self._new_transient_game()
            print("New word started.")
            self._draw()
        elif command in (":stats", ":s"):
            print(format_stats(self.store.load()))
        elif command == ":share":
            print(share_text(self._puzzle_label, self._game.history,
                             self._game.status, hard_mode=self._hard_mode))
        else:
            print(f"  ! Unknown command {command}. Try :help")
        return False

    def _draw(self) -> None:
        """Print the board and keyboard."""
        print()
        print(self._renderer.board(self._game))
        print()
        print(self._renderer.keyboard(self._game))
        print()

    def _finish(self) -> None:
        """Announce the result, record stats and print the share grid."""
        if self._game.status is GameStatus.WON:
            praise = ("Genius", "Magnificent", "Impressive", "Splendid", "Great", "Phew")
            print(f"  {praise[self._game.attempts_used - 1]}! "
                  f"Solved in {self._game.attempts_used}.")
        else:
            print(f"  Out of guesses. The word was {self._game.reveal_answer().upper()}.")

        self.store.record_game(
            self._game.status,
            self._game.attempts_used,
            puzzle_number=self._puzzle_number,
        )
        print()
        print(share_text(self._puzzle_label, self._game.history,
                         self._game.status, hard_mode=self._hard_mode))
        print()

    def _offer_next_word(self, *, first_prompt: bool = False) -> bool:
        """Offer another word in endless mode after a board finishes.

        Args:
            first_prompt: ``True`` when called at startup because today's
                daily puzzle was already complete, which changes the wording.

        Returns:
            ``True`` when a new board was started and play should continue.
        """
        question = (
            "Play a new word in endless mode? [Y/n] "
            if first_prompt
            else "Play another word? [Y/n] "
        )
        try:
            answer = self._input(question).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if answer in ("n", "no", "q", "quit"):
            print("Thanks for playing!")
            return False

        if self._session is not None and self._state is not None:
            self._load_from_session(self._session.next_endless(self._state.saved))
        else:
            # Practice and debug modes keep producing unsaved random words.
            self._forced_word = None
            self._seed = None
            self._game, self._puzzle_number = self._new_transient_game()

        self._print_title()
        self._draw()
        return True


def run_cli(
    words: WordLists,
    *,
    practice: bool = False,
    hard_mode: bool = False,
    forced_word: str | None = None,
    seed: int | None = None,
    stats_path: str | None = None,
) -> int:
    """Entry point used by :mod:`main`.

    Args:
        words: Loaded word lists.
        practice: Use a random word instead of the daily puzzle.
        hard_mode: Enforce revealed hints.
        forced_word: Debug override for the secret word.
        seed: Seed for reproducible practice words.
        stats_path: Override for the statistics file.

    Returns:
        A process exit code.
    """
    app = CliApp(
        words,
        practice=practice,
        hard_mode=hard_mode,
        forced_word=forced_word,
        seed=seed,
        store=StatsStore(stats_path) if stats_path else None,
        session_store=SessionStore(session_path_for(stats_path)),
    )
    return app.run()
