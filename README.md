# Wordle Clone

A complete, offline Wordle clone in pure Python with **two front-ends** sharing one
UI-agnostic game engine:

* a **tkinter GUI** that mimics the familiar dark board, and
* a **terminal UI** with ANSI colours that works in Windows PowerShell.

> Built for learning. It uses no New York Times branding, logos, assets, or word lists.

---

## Features

* 6 guesses, 5-letter words, green / yellow / gray scoring.
* Correct **duplicate-letter handling** via the two-pass algorithm
  (`ALLOY` vs `LULLS` → yellow, gray, green, gray, gray).
* **Keyboard colouring** with best-state-wins precedence — a green key never downgrades.
* **Daily puzzle**: everyone gets the same word on the same calendar day, derived
  deterministically from a fixed epoch. Plus a random **practice mode**.
* **Resume where you left off**: quit mid-game and your board — guesses, colours
  and keyboard — comes back exactly as you left it.
* **Endless mode**: once today's puzzle is solved, keep playing unlimited random
  words with a running round counter, in both the GUI and the CLI.
* **Hard mode**: every revealed hint becomes mandatory, with specific rejection
  messages such as `3rd letter must be A` or `Guess must contain E`.
* Invalid guesses are rejected **without consuming a turn** (shake + toast in the GUI).
* **Persistent statistics**: games played, win %, current/max streak, guess
  distribution. Atomic writes; corrupt files self-heal.
* **Share grid** in the familiar emoji format, with a Copy button in the GUI.
* GUI animations: tile pop, staggered row reveal, row shake, auto-hiding toasts.
* 100% standard library — nothing to install, no network access ever.

---

## Requirements

* **Python 3.10 or newer**
* **tkinter** for the GUI (bundled with the official python.org Windows installer).
  Missing tkinter is detected and reported; use `--cli` instead.
* `pytest` only if you want to run the tests.

Check your setup:

```powershell
python --version
python -c "import tkinter; print('tkinter OK')"
```

---

## Install & run (Windows PowerShell)

```powershell
cd c:\Users\haka4886\harsha\Tabnine_training\wordle_app

# GUI, today's puzzle
python main.py

# Terminal version
python main.py --cli

# Random word instead of the daily puzzle
python main.py --practice

# Hard mode
python main.py --cli --hard
```

There is no install step — no virtual environment or `pip install` is required to play.

---

## CLI flags

| Flag | Description |
| --- | --- |
| *(none)* | Launch the tkinter GUI with today's daily puzzle |
| `--cli` | Play in the terminal instead of a GUI |
| `--practice` | Use a random word instead of today's puzzle |
| `--hard` | Hard mode: every revealed hint must be reused |
| `--word WORD` | Force the secret word (debug/testing); implies practice mode |
| `--seed N` | Seed the random word for reproducible practice games; implies `--practice` |
| `--stats` | Print statistics and exit |
| `--answers PATH` | Use an alternative answers list |
| `--allowed PATH` | Use an alternative allowed-guesses list |
| `--stats-file PATH` | Override where statistics are stored |

Conflicting flags are rejected with a usage message. Exit codes: `0` success,
`2` bad usage, `3` word-list error, `4` tkinter unavailable.

### Terminal commands

While playing with `--cli`:

| Command | Effect |
| --- | --- |
| `:help` | Show the rules |
| `:new` | Start a fresh game |
| `:stats` | Print statistics |
| `:share` | Print the emoji share grid |
| `:quit` | Reveal the answer and exit |

`Ctrl+C` and `Ctrl+D` / `Ctrl+Z` exit cleanly.

---

## How scoring works

Scoring is a **two-pass** algorithm, which is the only way to get duplicate letters
right. Marking letters in a single left-to-right pass over-reports yellows.

1. **Pass one — greens.** Walk the guess and mark every position where the guessed
   letter equals the secret letter as `CORRECT`. Each match *consumes* one copy of that
   letter from a `Counter` of the secret word.
2. **Pass two — yellows and grays.** Walk the remaining positions. A letter becomes
   `PRESENT` only while unconsumed copies of it remain in the counter, decrementing as
   it goes; otherwise it is `ABSENT`.

Worked example — secret `alloy`, guess `lulls`:

| Position | Letter | Result | Why |
| --- | --- | --- | --- |
| 1 | `L` | 🟨 present | `alloy` has two `L`s; one is still unclaimed |
| 2 | `U` | ⬛ absent | no `U` in `alloy` |
| 3 | `L` | 🟩 correct | exact positional match (claimed in pass one) |
| 4 | `L` | ⬛ absent | both `L`s are already accounted for |
| 5 | `S` | ⬛ absent | no `S` in `alloy` |

The on-screen keyboard uses **best-state-wins** precedence
(`CORRECT` > `PRESENT` > `ABSENT`), so once a key turns green it can never be repainted
yellow or gray by a later guess.

---

## Daily word selection

```
puzzle_number = (today_local - 2021-06-19).days
answer        = answers[puzzle_number % len(answers)]
```

Deterministic, reproducible and identical for every player on a given calendar day.
Dates before the epoch clamp to puzzle 0. Practice mode uses `random.choice` instead,
seedable with `--seed` for tests.

---

## Swapping word lists

The lists are pluggable data — no code changes needed. Either pass paths:

```powershell
python main.py --answers my_answers.txt --allowed my_allowed.txt
```

…or set environment variables:

```powershell
$env:WORDLE_ANSWERS = "my_answers.txt"
$env:WORDLE_ALLOWED = "my_allowed.txt"
python main.py
```

Format: UTF-8 plain text, one word per line, `#` for comments. The loader lowercases,
trims, drops anything that is not exactly five ASCII letters, and deduplicates.
`answers` must be a subset of `allowed`; any stragglers are merged in automatically.
A missing or empty file raises a clear error, and if the bundled `data/` files are
absent entirely the app falls back to a list derived from its own answers file (or a
small hand-written list if even that is unreadable) so it still runs.

Regenerate the allowed list after editing the answers:

```powershell
python tools\build_allowed.py
```

### Word-list provenance

`data/answers.txt` is a curated list of 1,140 common English five-letter words;
`data/allowed_guesses.txt` is a generated 2,171-word superset. The original pre-NYT
Wordle lists are deliberately **not** used, and no third-party word list is embedded in
the source code. Full provenance and licensing details are in
[`data/SOURCES.md`](data/SOURCES.md).

---

## Statistics

Stored as JSON at:

* **Windows:** `%APPDATA%\wordle_clone\stats.json`
* **Other:** `$XDG_CONFIG_HOME/wordle_clone/stats.json`, else `~/.config/wordle_clone/`

Writes go to a temp file followed by `os.replace`, so a crash mid-save cannot corrupt
the file. A corrupt or hand-edited file resets to defaults instead of crashing.
Replaying the same daily puzzle never double-counts, and practice games update totals
without touching streaks.

```powershell
python main.py --stats
```

---

## Saved games & endless mode

Progress lives in `session.json`, right next to `stats.json`:

* **Windows:** `%APPDATA%\wordle_clone\session.json`
* **Other:** `$XDG_CONFIG_HOME/wordle_clone/session.json`, else `~/.config/wordle_clone/`

The file stores only *inputs* — the secret word, the raw guesses, the mode and the
endless round counter. On load, those guesses are **replayed through the engine**, so
every colour is recomputed from scratch. A hand-edited file therefore cannot fabricate
a win, and unusable guesses are skipped rather than crashing the app.

Behaviour at startup:

| Saved board | What happens |
| --- | --- |
| Unfinished daily from today | Resumed with all tiles and keys restored |
| Finished daily from today | You are offered endless mode |
| Daily from an earlier day | Discarded; today's puzzle starts fresh |
| Unfinished practice / endless | Resumed regardless of the date |

Only genuine daily puzzles feed the streak counters. The debug flags `--practice`,
`--word` and `--seed` are **never saved**, so experimenting cannot overwrite a real game.

Reaching endless mode:

* **GUI:** *Game → New Word (Endless)*, or the **New word** button on the result dialog.
* **CLI:** answer `Y` at the `Play a new word in endless mode?` prompt, or type `:new`.

---

## Running the tests

```powershell
python -m pip install pytest
python -m pytest tests -v
```

Coverage includes: all-green and all-gray guesses, duplicate letters in the guess and
in the secret, case/whitespace normalisation, every invalid-guess path (and proof they
do not consume a turn), loss after exactly six guesses, `guess()` after game over,
keyboard precedence, hard-mode enforcement, word-loader edge cases and the
answers ⊆ allowed invariant, daily-word stability, streak behaviour, corrupt-stats
recovery, and exact share-grid output.

---

## Project layout

```
wordle_app/
├── wordle/
│   ├── __init__.py       # public re-exports
│   ├── models.py         # LetterState, LetterResult, GuessResult, GameStatus
│   ├── words.py          # list loading, validation, daily/random selection
│   ├── engine.py         # WordleGame — pure logic, no I/O
│   ├── stats.py          # persistent stats + share grid
│   ├── session.py        # saved games, resume, endless mode
│   ├── cli.py            # terminal UI (ANSI)
│   └── gui.py            # tkinter UI
├── data/
│   ├── answers.txt
│   ├── allowed_guesses.txt
│   └── SOURCES.md
├── tools/
│   └── build_allowed.py  # offline generator for the allowed list
├── tests/
│   ├── conftest.py
│   ├── test_engine.py
│   ├── test_words.py
│   ├── test_stats.py
│   └── test_session.py
├── main.py
├── requirements.txt
├── .gitignore
├── LICENSE
└── README.md
```

---

## Screenshots

### tkinter GUI

Dark board, on-screen keyboard coloured by `keyboard_states`, staggered tile reveal.

![Wordle clone running in the tkinter GUI](docs/screenshot-gui.png)

### Terminal UI

ANSI-coloured 6×5 board with a QWERTY keyboard underneath; works in Windows PowerShell.

![Wordle clone running in the terminal with ANSI colours](docs/screenshot-cli.png)

---

## Design decisions and trade-offs

The central decision was to isolate all game rules in `wordle/engine.py` as a pure,
side-effect-free class that never prints, reads input, or touches the filesystem — the
GUI and CLI are interchangeable clients that merely render whatever the engine returns,
which is what makes the rules exhaustively unit-testable without mocking a UI. Scoring
uses the two-pass `Counter` algorithm because the naive single pass silently
mis-handles duplicate letters, the single most common bug in Wordle clones. Validation
is deliberately separated from mutation: `validate()` raises `InvalidGuessError` with a
UI-ready message and changes nothing, so a rejected guess cannot consume a turn no
matter which front-end is driving. Trade-offs: the bundled answer list is ~1,140
curated words rather than the original ~2,315, so daily answers will not match the real
game — accepted deliberately to avoid the copyright grey area, and mitigated by making
lists swappable through flags and environment variables. Hard mode is locked once the
first guess is played, since toggling mid-game would retroactively invalidate history.
GUI animation uses `after()` chaining rather than threads, which keeps the Tk event
loop responsive at the cost of slightly verbose recursive callbacks, and input is
blocked during a reveal to prevent races. Finally, failing to save statistics returns
`False` instead of raising — losing a streak is annoying, but crashing a finished game
is worse.

---

## License

Released under the [MIT License](LICENSE) — free to use, modify and redistribute with
attribution. Word-list provenance is documented separately in
[`data/SOURCES.md`](data/SOURCES.md); no third-party word list is embedded in the source.

This is an independent, educational project. It is not affiliated with, endorsed by, or
derived from The New York Times Company or its Wordle game, and contains none of its
branding, logos, assets or word lists.
