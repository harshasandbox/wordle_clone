# PROMPT: Build a NYT Wordle Clone in Python

## Role
You are a senior Python engineer. Build a complete, runnable Wordle clone that replicates
the New York Times Wordle game mechanics and UX as closely as practical.

## Objective
Create a playable Wordle game in Python with BOTH:
1. A terminal (CLI) version — zero third-party dependencies.
2. A GUI version using `tkinter` (standard library) that visually mimics the NYT board.

Make the game logic a shared, UI-agnostic core module used by both front-ends.

---

## 1. Game Rules (must match NYT exactly)

- Secret word: 5 letters, English, one per day (daily mode) or random (practice mode).
- Player has 6 guesses.
- Every guess must be a valid 5-letter word from the allowed-guesses list.
  Invalid/short words are rejected WITHOUT consuming a guess (show a shake + toast).
- After each guess, each letter gets a state:
  - `CORRECT`  (green)  – right letter, right position
  - `PRESENT`  (yellow) – letter is in the word but wrong position
  - `ABSENT`   (gray)   – letter not in the word
- **Duplicate-letter handling is critical.** Use the two-pass algorithm:
  1. First pass: mark all exact-position matches as CORRECT and consume those letters
     from a frequency counter of the secret word.
  2. Second pass: for remaining letters, mark PRESENT only if the counter for that
     letter is still > 0, then decrement; otherwise ABSENT.
  - Example: secret `ALLOY`, guess `LULLS` → `L`=PRESENT, `U`=ABSENT, `L`=CORRECT,
    `L`=ABSENT (both L's already accounted for), `S`=ABSENT.
- Keyboard letter colors use "best state wins" precedence: CORRECT > PRESENT > ABSENT.
  A letter already green must never downgrade to yellow/gray.
- Win: guess equals secret → show win message. Loss after 6 guesses → reveal the answer.
- "Hard mode" option: any revealed hint (green letters must stay in position, yellow
  letters must be reused somewhere) is mandatory in subsequent guesses.

---

## 2. Word Lists

- `data/answers.txt` – candidate solution words (one lowercase 5-letter word per line).
- `data/allowed_guesses.txt` – larger superset of valid guesses (includes all answers).
- Loader must: strip whitespace, lowercase, reject non-alphabetic and non-5-length
  entries, deduplicate, and raise a clear error if a file is missing or empty.
- Ship a small embedded fallback list (~50 words) so the app still runs if data files
  are absent. Do NOT download word lists at runtime (offline-first).

### 2a. Where the word lists come from (IMPORTANT — read before implementing)

Python has **no built-in English word list**, and Windows has no `/usr/share/dict/words`.
The two files above must be supplied by the developer. Pick ONE of these strategies:

| Option | Source | Pros | Cons |
|---|---|---|---|
| A (recommended) | Hand-curated/generated list committed to `data/` | Offline, stdlib-only, no legal ambiguity | You must produce the list once |
| B | The original Wordle lists (~2,315 answers, ~12,972 allowed guesses) that shipped in the pre-NYT JavaScript bundle; widely mirrored on GitHub | Exact NYT parity | Copyright/ToS grey area; don't fetch at runtime; attribute the source |
| C | A public-domain/open-licensed dictionary (e.g. SCOWL, ENABLE, `words_alpha`) filtered to 5-letter words | Large, clearly licensed | Includes obscure words; needs filtering for the *answers* list |
| D | `nltk.corpus.words`, `english-words`, or `wordfreq` on PyPI | Trivial to get | Breaks the "stdlib only" constraint; `wordfreq` is best if frequency-ranked answers are wanted |

Rules regardless of option:
- Generate the files **ahead of time** and commit them; never download during gameplay.
- Keep `answers.txt` restricted to common, well-known words (frequency-filtered) so the
  game is fair; `allowed_guesses.txt` can be permissive and must be a strict superset.
- Record the chosen source and its license in `README.md` and in a `data/SOURCES.md` note.
- The code must treat the lists as pluggable data: allow overriding paths via
  `--answers <path>` / `--allowed <path>` CLI flags or env vars, so lists can be swapped
  without code changes.

---

## 3. Daily Word Selection (NYT behavior)

- Use a fixed epoch date (e.g. `2021-06-19`) as "puzzle #0".
- `puzzle_number = (today_local_date - EPOCH).days`
- `answer = answers[puzzle_number % len(answers)]`
- Same answer for everyone on the same calendar day; deterministic and reproducible.
- Practice mode uses `random.choice(answers)` with an optional `--seed` for tests.

---

## 4. Architecture / File Layout

```
wordle_app/
├── wordle/
│   ├── __init__.py
│   ├── models.py        # LetterState enum, LetterResult, GuessResult dataclasses
│   ├── words.py         # word list loading, validation, daily/random selection
│   ├── engine.py        # WordleGame class — pure logic, no I/O, no printing
│   ├── stats.py         # persistent stats + share-grid generation
│   ├── cli.py           # terminal UI (ANSI colors)
│   └── gui.py           # tkinter UI
├── data/
│   ├── answers.txt
│   ├── allowed_guesses.txt
│   └── SOURCES.md       # provenance + license of the word lists
├── tests/
│   ├── test_engine.py
│   ├── test_words.py
│   └── test_stats.py
├── main.py              # entry point with argparse
├── requirements.txt     # empty / stdlib only (note pytest as dev dep)
└── README.md
```

### Core API to implement (`wordle/engine.py`)

```python
class LetterState(Enum):
    CORRECT = "correct"
    PRESENT = "present"
    ABSENT  = "absent"

@dataclass(frozen=True)
class LetterResult:
    letter: str
    state: LetterState

@dataclass(frozen=True)
class GuessResult:
    guess: str
    letters: tuple[LetterResult, ...]
    is_win: bool

class GameStatus(Enum):
    IN_PROGRESS = auto(); WON = auto(); LOST = auto()

class InvalidGuessError(Exception):
    """Raised with a human-readable reason; does not consume a turn."""

class WordleGame:
    MAX_ATTEMPTS = 6
    WORD_LENGTH  = 5

    def __init__(self, secret: str, allowed_guesses: set[str],
                 hard_mode: bool = False) -> None: ...

    @property
    def status(self) -> GameStatus: ...
    @property
    def attempts_used(self) -> int: ...
    @property
    def attempts_left(self) -> int: ...
    @property
    def history(self) -> list[GuessResult]: ...
    @property
    def keyboard_states(self) -> dict[str, LetterState]: ...

    def validate(self, guess: str) -> str:
        """Normalize + validate; raise InvalidGuessError with a reason."""

    def guess(self, word: str) -> GuessResult:
        """Validate, score, append to history, update status/keyboard."""

    def reveal_answer(self) -> str: ...
```

Rules for the engine:
- Must be deterministic, side-effect free, and fully unit-testable.
- Must NOT print, read input, or touch the filesystem.
- Raise `InvalidGuessError` for: wrong length, non-alphabetic, not in allowed list,
  already-guessed word (optional), hard-mode violations (with a specific message like
  `"2nd letter must be R"` / `"Guess must contain E"`).
- Calling `guess()` after the game is over raises `RuntimeError`.

---

## 5. CLI Requirements (`wordle/cli.py`)

- Render the board after every guess as a 6×5 grid using ANSI background colors
  (green `\033[42m`, yellow `\033[43m`, gray `\033[100m`), uppercase letters, padded.
- Show a QWERTY keyboard below the board, colored by `keyboard_states`.
- Prompt loop: read guess, strip, uppercase for display, handle `EOF`/`Ctrl+C` gracefully.
- Commands: `:quit`, `:help`, `:new`, `:stats`.
- Auto-disable colors if `NO_COLOR` env var is set or stdout is not a TTY
  (fall back to characters: `[A]` correct, `(A)` present, ` A ` absent).
- Must work on Windows terminals — enable VT processing on Windows before printing ANSI
  (e.g. `os.system("")` or a `ctypes` `SetConsoleMode` call); no third-party `colorama`.

## 6. GUI Requirements (`wordle/gui.py`, tkinter)

- 6×5 grid of tiles, ~62×62 px, 2px border, centered, dark NYT-like theme:
  - background `#121213`, empty tile border `#3a3a3c`, text `#ffffff`
  - correct `#538d4e`, present `#b59f3b`, absent `#3a3a3c`
- On-screen QWERTY keyboard (3 rows) with `ENTER` and `⌫` keys; buttons recolor
  after each guess.
- Physical keyboard bindings: `A–Z`, `Return`, `BackSpace`.
- Animations (use `after()` scheduling, no busy loops):
  - tile "pop" on letter entry (brief size/border change)
  - sequential reveal of the 5 tiles (~200 ms stagger)
  - row shake on invalid guess
- Toast/message label for errors ("Not in word list", "Not enough letters") that
  auto-hides after ~1.5 s.
- End-of-game dialog with stats, the share grid, a "Copy" button, and "Play again".
- Menu bar: New Game (daily / practice), Hard Mode toggle, Statistics, How to Play.

## 7. Stats & Share (`wordle/stats.py`)

- Persist JSON to a platform-appropriate path
  (`%APPDATA%/wordle_clone/stats.json` on Windows, `~/.config/wordle_clone/` otherwise).
- Track: `games_played`, `games_won`, `win_percentage`, `current_streak`,
  `max_streak`, `guess_distribution` (1–6), `last_completed_puzzle_number`.
- Prevent double-counting the same daily puzzle; practice games don't affect streaks.
- Handle corrupt/missing JSON by resetting to defaults without crashing.
- Write atomically (temp file + `os.replace`) to avoid corruption on crash.
- Share text format:
  ```
  Wordle 1234 4/6

  ⬛🟨⬛⬛⬛
  ⬛⬛🟨🟩⬛
  🟨⬛⬛🟩⬛
  🟩🟩🟩🟩🟩
  ```
  Use `X/6` for a loss, append `*` for hard mode.

## 8. Entry Point (`main.py`)

```
python main.py                  # GUI, daily puzzle
python main.py --cli            # terminal version
python main.py --practice       # random word
python main.py --hard           # hard mode
python main.py --word CRANE     # force a secret (debug/testing)
python main.py --seed 42        # deterministic random
python main.py --stats          # print stats and exit
python main.py --answers <path> --allowed <path>   # swap word lists
```
Use `argparse`, validate conflicting flags, exit with clear messages and proper codes.

---

## 9. Code Quality Requirements

- Python 3.10+; standard library only (`tkinter`, `argparse`, `json`, `random`,
  `datetime`, `collections`, `dataclasses`, `enum`, `pathlib`).
- Full type hints on all public functions; `from __future__ import annotations`.
- Docstrings (Google style) on every module, class, and public method.
- PEP 8, 4-space indent, max line length 100.
- No globals or mutable module state; no `eval`/`exec`; no bare `except:`.
- Separate concerns strictly: logic (`engine`) ↔ data (`words`, `stats`) ↔ UI (`cli`, `gui`).

## 10. Tests (`pytest`)

Cover at minimum:
- All-correct guess → 5× CORRECT, `is_win=True`, status `WON`.
- All-absent guess.
- Duplicate letters in guess, single in secret (`LULLS` vs `ALLOY`).
- Duplicate letters in secret, single in guess.
- Case-insensitivity and surrounding-whitespace normalization.
- Invalid guesses (too short, too long, digits, not in word list) raise
  `InvalidGuessError` and do NOT increment `attempts_used`.
- Loss after exactly 6 wrong guesses → status `LOST`, answer revealed.
- `guess()` after game over raises `RuntimeError`.
- Keyboard state precedence never downgrades (green stays green).
- Hard-mode enforcement: rejects dropping a green/yellow hint.
- Word loader: rejects malformed lines, dedupes, errors on missing/empty file,
  verifies `answers ⊆ allowed_guesses`.
- Daily word is stable for a fixed date and differs across days.
- Stats: streak increments, resets on loss, guess distribution, corrupt-file recovery.
- Share-grid emoji output matches expected string.

## 11. Deliverables

1. All files listed in the layout above, complete and runnable — no `TODO`s, no stubs.
2. `README.md` with: features, requirements, install/run instructions for Windows
   PowerShell, CLI flags table, how to swap word lists, word-list provenance/license,
   how to run tests, screenshots section placeholder, and a short "how scoring works"
   explanation.
3. A one-paragraph summary of design decisions and any trade-offs made.

## 12. Constraints

- Offline-only: no network calls, no API keys, no external word-list downloads.
- Cross-platform, but verified for Windows 10/11 + PowerShell.
- Do not use `input()` or `print()` anywhere inside `wordle/engine.py`.
- Keep each file under ~400 lines; split helpers if needed.
- This is a clone for learning purposes; do not reuse NYT branding, logos, or assets.
