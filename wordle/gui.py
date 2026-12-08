"""Tkinter front-end that visually mimics the Wordle board.

The window is a 6x5 tile grid plus an on-screen QWERTY keyboard on a dark
theme. All animation is scheduled with ``after()`` so the Tk event loop is
never blocked by a busy wait.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Final

from wordle.engine import WordleGame
from wordle.models import MAX_ATTEMPTS, WORD_LENGTH, GameStatus, InvalidGuessError, LetterState
from wordle.session import GameSession, ResumeState, SessionStore, session_path_for
from wordle.stats import StatsStore, format_stats, share_text
from wordle.words import WordLists, daily_word, random_word

BG: Final = "#121213"
TILE_EMPTY_BORDER: Final = "#3a3a3c"
TILE_FILLED_BORDER: Final = "#565758"
TEXT: Final = "#ffffff"
KEY_BG: Final = "#818384"
CORRECT: Final = "#538d4e"
PRESENT: Final = "#b59f3b"
ABSENT: Final = "#3a3a3c"

STATE_COLORS: Final[dict[LetterState, str]] = {
    LetterState.CORRECT: CORRECT,
    LetterState.PRESENT: PRESENT,
    LetterState.ABSENT: ABSENT,
}

TILE_SIZE: Final = 62
REVEAL_STAGGER_MS: Final = 200
POP_MS: Final = 90
SHAKE_MS: Final = 45
TOAST_MS: Final = 1500
PRAISE: Final = ("Genius", "Magnificent", "Impressive", "Splendid", "Great", "Phew")
KEYBOARD_ROWS: Final = ("qwertyuiop", "asdfghjkl", "zxcvbnm")


class Tile(tk.Frame):
    """A single letter tile that can pop, fill and shake."""

    def __init__(self, master: tk.Misc) -> None:
        """Create an empty tile.

        Args:
            master: The parent widget.
        """
        super().__init__(
            master,
            width=TILE_SIZE,
            height=TILE_SIZE,
            bg=BG,
            highlightbackground=TILE_EMPTY_BORDER,
            highlightthickness=2,
        )
        self.pack_propagate(False)
        self._label = tk.Label(self, text="", bg=BG, fg=TEXT, font=("Helvetica", 28, "bold"))
        self._label.pack(expand=True, fill="both")

    def set_letter(self, letter: str) -> None:
        """Show a pending letter with the filled border and a pop animation.

        Args:
            letter: A single letter, or ``""`` to clear the tile.
        """
        self._label.configure(text=letter.upper())
        border = TILE_FILLED_BORDER if letter else TILE_EMPTY_BORDER
        self.configure(highlightbackground=border)
        if letter:
            self.configure(highlightthickness=3)
            self.after(POP_MS, lambda: self.configure(highlightthickness=2))

    def set_state(self, letter: str, state: LetterState) -> None:
        """Paint the tile in its final scored colour.

        Args:
            letter: The scored letter.
            state: The letter's state.
        """
        color = STATE_COLORS[state]
        self.configure(bg=color, highlightbackground=color, highlightthickness=2)
        self._label.configure(text=letter.upper(), bg=color, fg=TEXT)

    def reset(self) -> None:
        """Return the tile to its empty appearance."""
        self.configure(bg=BG, highlightbackground=TILE_EMPTY_BORDER, highlightthickness=2)
        self._label.configure(text="", bg=BG, fg=TEXT)


class WordleApp:
    """The tkinter application window."""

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
    ) -> None:
        """Build the window and start or resume a game.

        Args:
            words: Loaded word lists.
            practice: Use a random word instead of the daily puzzle.
            hard_mode: Enforce revealed hints.
            forced_word: Debug override for the secret word.
            seed: Seed for reproducible practice words.
            store: Statistics store; defaults to the user's config location.
            session_store: Saved-game store used to remember progress;
                defaults to the user's config location.
        """
        self._words = words
        self._store = store or StatsStore()
        self._practice = practice or forced_word is not None
        self._forced_word = forced_word.strip().lower() if forced_word else None
        self._seed = seed
        self._pending: list[str] = []
        self._animating = False
        self._toast_job: str | None = None

        # Transient modes are never persisted, so a debug board cannot
        # overwrite a real saved game.
        self._transient = self._practice or self._seed is not None
        self._session: GameSession | None = None
        self._state: ResumeState | None = None

        self._root = tk.Tk()
        self._root.title("Wordle Clone")
        self._root.configure(bg=BG)
        self._root.resizable(False, False)
        self._hard_mode_var = tk.BooleanVar(master=self._root, value=hard_mode)

        self._build_menu()
        self._build_header()
        self._build_board()
        self._build_keyboard()
        self._bind_keys()

        if self._transient:
            self._game, self._puzzle_number = self._create_game()
        else:
            self._session = GameSession(
                words,
                session_store or SessionStore(),
                hard_mode=hard_mode,
            )
            self._adopt(self._session.resume_or_start())

        self._update_header()

    # ------------------------------------------------------------------ setup

    def _build_menu(self) -> None:
        """Create the menu bar."""
        menubar = tk.Menu(self._root)
        game_menu = tk.Menu(menubar, tearoff=0)
        game_menu.add_command(label="Today's Puzzle", command=lambda: self._restart(False))
        game_menu.add_command(label="New Word (Endless)", command=self._next_endless)
        game_menu.add_separator()
        game_menu.add_checkbutton(
            label="Hard Mode",
            variable=self._hard_mode_var,
            command=self._toggle_hard_mode,
        )
        game_menu.add_separator()
        game_menu.add_command(label="Quit", command=self._root.destroy)
        menubar.add_cascade(label="Game", menu=game_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Statistics", command=self._show_stats)
        help_menu.add_command(label="How to Play", command=self._show_help)
        menubar.add_cascade(label="Help", menu=help_menu)
        self._root.configure(menu=menubar)

    def _build_header(self) -> None:
        """Create the title and toast labels."""
        header = tk.Frame(self._root, bg=BG)
        header.pack(fill="x", padx=16, pady=(12, 0))
        self._title = tk.Label(header, text="WORDLE", bg=BG, fg=TEXT,
                               font=("Helvetica", 22, "bold"))
        self._title.pack()
        self._toast = tk.Label(header, text="", bg=BG, fg=TEXT,
                               font=("Helvetica", 11, "bold"), pady=4)
        self._toast.pack(pady=(4, 0))

    def _build_board(self) -> None:
        """Create the 6x5 grid of tiles."""
        self._board_frame = tk.Frame(self._root, bg=BG)
        self._board_frame.pack(padx=24, pady=10)
        self._rows: list[tk.Frame] = []
        self._tiles: list[list[Tile]] = []
        for _ in range(MAX_ATTEMPTS):
            row_frame = tk.Frame(self._board_frame, bg=BG)
            row_frame.pack(pady=3)
            row_tiles = []
            for _ in range(WORD_LENGTH):
                tile = Tile(row_frame)
                tile.pack(side="left", padx=3)
                row_tiles.append(tile)
            self._rows.append(row_frame)
            self._tiles.append(row_tiles)

    def _build_keyboard(self) -> None:
        """Create the on-screen keyboard."""
        frame = tk.Frame(self._root, bg=BG)
        frame.pack(padx=16, pady=(6, 16))
        self._keys: dict[str, tk.Button] = {}
        for index, row in enumerate(KEYBOARD_ROWS):
            row_frame = tk.Frame(frame, bg=BG)
            row_frame.pack(pady=3)
            if index == 2:
                self._add_key(row_frame, "ENTER", width=6, command=self._submit)
            for letter in row:
                self._add_key(row_frame, letter.upper(), width=3,
                              command=lambda ch=letter: self._type_letter(ch))
            if index == 2:
                self._add_key(row_frame, "\u232B", width=6, command=self._backspace)

    def _add_key(self, parent: tk.Misc, label: str, *, width: int, command: object) -> None:
        """Create one keyboard button.

        Args:
            parent: The row frame.
            label: Button text; single letters are tracked for recolouring.
            width: Button width in text units.
            command: Callback invoked on click.
        """
        button = tk.Button(
            parent,
            text=label,
            width=width,
            height=2,
            bg=KEY_BG,
            fg=TEXT,
            activebackground=KEY_BG,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            font=("Helvetica", 10, "bold"),
            command=command,  # type: ignore[arg-type]
        )
        button.pack(side="left", padx=2)
        if len(label) == 1 and label.isalpha():
            self._keys[label.lower()] = button

    def _bind_keys(self) -> None:
        """Bind physical keyboard events."""
        self._root.bind("<Key>", self._on_key)
        self._root.bind("<Return>", lambda _event: self._submit())
        self._root.bind("<BackSpace>", lambda _event: self._backspace())

    # ------------------------------------------------------------- game state

    def _create_game(self) -> tuple[WordleGame, int | None]:
        """Create a game for the current mode.

        Returns:
            The game and its daily puzzle number (``None`` for practice).
        """
        allowed = set(self._words.allowed)
        hard = self._hard_mode_var.get()
        if self._forced_word is not None:
            return WordleGame(self._forced_word, allowed, hard), None
        if self._practice:
            return WordleGame(random_word(self._words, self._seed), allowed, hard), None
        secret, number = daily_word(self._words)
        return WordleGame(secret, allowed, hard), number

    def _adopt(self, state: ResumeState) -> None:
        """Display a board supplied by the session layer.

        Restored guesses are painted directly with no reveal animation, since
        the player has already seen them.

        Args:
            state: The resume state to display.
        """
        self._state = state
        self._game = state.game
        self._pending.clear()
        self._puzzle_number = (
            state.saved.puzzle_number if state.saved.mode == "daily" else None
        )

        self._clear_board()
        for row, result in enumerate(self._game.history):
            for column, letter in enumerate(result.letters):
                self._tiles[row][column].set_state(letter.letter, letter.state)
        self._refresh_keyboard()
        self._update_header()

        if state.daily_already_done:
            self._show_toast("Today's Wordle is done - try endless mode", duration=4000)
            self._root.after(400, self._prompt_endless)
        elif state.resumed and self._game.attempts_used > 0:
            self._show_toast(
                f"Resumed - {self._game.attempts_used}/{MAX_ATTEMPTS} guesses used"
            )

    def _clear_board(self) -> None:
        """Reset every tile and keyboard key to its empty appearance."""
        for row in self._tiles:
            for tile in row:
                tile.reset()
        for button in self._keys.values():
            button.configure(bg=KEY_BG)

    def _update_header(self) -> None:
        """Refresh the title to reflect mode and puzzle number."""
        if self._state is not None:
            raw = self._state.puzzle_label
            if raw.startswith("Endless"):
                label = raw.replace("Endless #", "ENDLESS #")
            elif raw == "Practice":
                label = "PRACTICE"
            else:
                label = f"WORDLE #{raw}"
        else:
            label = "PRACTICE" if self._puzzle_number is None else f"WORDLE #{self._puzzle_number}"
        if self._hard_mode_var.get():
            label += "  \u2022 HARD"
        self._title.configure(text=label)

    def _restart(self, practice: bool) -> None:
        """Start a new game and clear the board.

        Args:
            practice: ``True`` for a random word, ``False`` for the daily word.
        """
        if self._animating:
            return
        self._forced_word = None
        self._seed = None
        self._pending.clear()

        if practice and self._session is not None:
            # "New practice game" continues the endless run.
            self._next_endless()
            return

        if self._session is not None:
            self._session.set_hard_mode(self._hard_mode_var.get())
            self._adopt(self._session.resume_or_start())
            return

        self._practice = practice
        self._game, self._puzzle_number = self._create_game()
        self._clear_board()
        self._hide_toast()
        self._update_header()

    def _next_endless(self) -> None:
        """Start the next endless word."""
        if self._session is None or self._state is None:
            self._practice = True
            self._pending.clear()
            self._game, self._puzzle_number = self._create_game()
            self._clear_board()
            self._update_header()
            return
        self._session.set_hard_mode(self._hard_mode_var.get())
        self._adopt(self._session.next_endless(self._state.saved))

    def _prompt_endless(self) -> None:
        """Ask whether to start an endless word when the daily is finished."""
        if messagebox.askyesno(
            "Daily puzzle complete",
            "You've already solved today's Wordle.\n\n"
            "Would you like to keep playing with random words in endless mode?",
            parent=self._root,
        ):
            self._next_endless()

    def _toggle_hard_mode(self) -> None:
        """Apply the hard-mode toggle.

        Changing the setting mid-game would retroactively invalidate guesses,
        so it only takes effect on a fresh board.
        """
        if self._game.attempts_used == 0:
            if self._session is not None and self._state is not None:
                self._session.set_hard_mode(self._hard_mode_var.get())
                self._state.saved.hard_mode = self._hard_mode_var.get()
                self._game = WordleGame(
                    self._state.saved.secret,
                    set(self._words.allowed),
                    self._hard_mode_var.get(),
                )
                self._session.save_current(self._state.saved)
            else:
                self._game, self._puzzle_number = self._create_game()
            self._update_header()
        else:
            self._hard_mode_var.set(self._game.hard_mode)
            self._show_toast("Hard mode can only change before the first guess")
        self._update_header()

    # ----------------------------------------------------------------- typing

    def _on_key(self, event: tk.Event) -> None:
        """Handle a physical key press.

        Args:
            event: The Tk key event.
        """
        char = event.char
        if len(char) == 1 and char.isalpha() and char.isascii():
            self._type_letter(char.lower())

    def _type_letter(self, letter: str) -> None:
        """Append a letter to the active row.

        Args:
            letter: The lowercase letter typed.
        """
        if self._animating or self._game.is_over or len(self._pending) >= WORD_LENGTH:
            return
        self._pending.append(letter)
        row = self._game.attempts_used
        self._tiles[row][len(self._pending) - 1].set_letter(letter)

    def _backspace(self) -> None:
        """Remove the last pending letter."""
        if self._animating or self._game.is_over or not self._pending:
            return
        self._pending.pop()
        row = self._game.attempts_used
        self._tiles[row][len(self._pending)].set_letter("")

    def _submit(self) -> None:
        """Validate and play the pending guess."""
        if self._animating or self._game.is_over:
            return
        word = "".join(self._pending)
        row = self._game.attempts_used
        try:
            result = self._game.guess(word)
        except InvalidGuessError as error:
            self._show_toast(str(error))
            self._shake(row)
            return
        if self._session is not None and self._state is not None:
            self._session.record_guess(self._state.saved, self._game, result.guess)
        self._pending.clear()
        self._reveal(row, result.letters, 0)

    # ------------------------------------------------------------- animations

    def _reveal(self, row: int, letters: tuple, index: int) -> None:
        """Reveal the tiles of a row one at a time.

        Args:
            row: Board row index.
            letters: The scored ``LetterResult`` tuple for that row.
            index: Which tile to reveal on this tick.
        """
        self._animating = True
        if index >= len(letters):
            self._animating = False
            self._refresh_keyboard()
            if self._game.is_over:
                self._root.after(250, self._finish)
            return
        result = letters[index]
        self._tiles[row][index].set_state(result.letter, result.state)
        self._root.after(REVEAL_STAGGER_MS, lambda: self._reveal(row, letters, index + 1))

    def _shake(self, row: int, step: int = 0) -> None:
        """Shake a row horizontally to signal an invalid guess.

        Args:
            row: Board row index.
            step: Current animation step.
        """
        offsets = (6, -6, 4, -4, 2, 0)
        if step >= len(offsets):
            self._rows[row].pack_configure(padx=0)
            return
        self._rows[row].pack_configure(padx=(max(0, offsets[step]), max(0, -offsets[step])))
        self._root.after(SHAKE_MS, lambda: self._shake(row, step + 1))

    def _refresh_keyboard(self) -> None:
        """Recolour keyboard buttons from the game's keyboard states."""
        for letter, state in self._game.keyboard_states.items():
            button = self._keys.get(letter)
            if button is not None:
                button.configure(bg=STATE_COLORS[state])

    def _show_toast(self, message: str, *, duration: int = TOAST_MS) -> None:
        """Show a transient message that auto-hides.

        Args:
            message: Text to display.
            duration: How long to show it, in milliseconds.
        """
        if self._toast_job is not None:
            self._root.after_cancel(self._toast_job)
        self._toast.configure(text=message)
        self._toast_job = self._root.after(duration, self._hide_toast)

    def _hide_toast(self) -> None:
        """Clear the toast label."""
        self._toast_job = None
        self._toast.configure(text="")

    # -------------------------------------------------------------- end state

    def _finish(self) -> None:
        """Record stats and show the end-of-game dialog."""
        won = self._game.status is GameStatus.WON
        if won:
            self._show_toast(PRAISE[self._game.attempts_used - 1])
        else:
            self._show_toast(self._game.reveal_answer().upper())

        self._store.record_game(
            self._game.status,
            self._game.attempts_used,
            puzzle_number=self._puzzle_number,
        )
        if self._session is not None and self._state is not None:
            label = self._state.puzzle_label
            self._state.saved.finished = True
            self._session.save_current(self._state.saved)
        else:
            label = "Practice" if self._puzzle_number is None else str(self._puzzle_number)
        grid = share_text(label, self._game.history, self._game.status,
                          hard_mode=self._game.hard_mode)
        self._show_end_dialog(won, grid)

    def _show_end_dialog(self, won: bool, grid: str) -> None:
        """Display the result dialog with stats, share grid and actions.

        Args:
            won: Whether the player won.
            grid: The rendered share text.
        """
        dialog = tk.Toplevel(self._root)
        dialog.title("You win!" if won else "Game over")
        dialog.configure(bg=BG)
        dialog.transient(self._root)
        dialog.resizable(False, False)

        headline = ("Solved in "
                    f"{self._game.attempts_used}/{MAX_ATTEMPTS}") if won else \
            f"The word was {self._game.reveal_answer().upper()}"
        tk.Label(dialog, text=headline, bg=BG, fg=TEXT,
                 font=("Helvetica", 15, "bold")).pack(padx=24, pady=(18, 8))
        tk.Label(dialog, text=format_stats(self._store.load()), bg=BG, fg=TEXT,
                 justify="left", font=("Courier New", 10)).pack(padx=24, anchor="w")
        tk.Label(dialog, text=grid, bg=BG, fg=TEXT, justify="center",
                 font=("Courier New", 12)).pack(padx=24, pady=12)

        buttons = tk.Frame(dialog, bg=BG)
        buttons.pack(pady=(0, 18))

        def copy_grid() -> None:
            """Copy the share grid to the clipboard."""
            self._root.clipboard_clear()
            self._root.clipboard_append(grid)
            self._show_toast("Copied to clipboard")

        def play_again() -> None:
            """Close the dialog and start the next endless word."""
            dialog.destroy()
            self._next_endless()

        for text, action in (("Copy", copy_grid), ("New word", play_again),
                             ("Close", dialog.destroy)):
            tk.Button(buttons, text=text, command=action, bg=KEY_BG, fg=TEXT,
                      relief="flat", borderwidth=0, width=10,
                      font=("Helvetica", 10, "bold")).pack(side="left", padx=6)

    def _show_stats(self) -> None:
        """Show the statistics dialog."""
        messagebox.showinfo("Statistics", format_stats(self._store.load()), parent=self._root)

    def _show_help(self) -> None:
        """Show the how-to-play dialog."""
        messagebox.showinfo(
            "How to Play",
            "Guess the 5-letter word in 6 tries.\n\n"
            "Green: right letter, right spot.\n"
            "Yellow: right letter, wrong spot.\n"
            "Gray: letter is not in the word.\n\n"
            "In hard mode every revealed hint must be reused.",
            parent=self._root,
        )

    def run(self) -> int:
        """Run the Tk main loop.

        Returns:
            Always ``0``; the process exit code for a clean shutdown.
        """
        self._root.mainloop()
        return 0


def run_gui(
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
    app = WordleApp(
        words,
        practice=practice,
        hard_mode=hard_mode,
        forced_word=forced_word,
        seed=seed,
        store=StatsStore(stats_path) if stats_path else None,
        session_store=SessionStore(session_path_for(stats_path)),
    )
    return app.run()
