"""Command-line entry point for the Wordle clone.

Examples:
    python main.py                  # GUI, daily puzzle
    python main.py --cli            # terminal version
    python main.py --practice       # random word
    python main.py --hard           # hard mode
    python main.py --word crane     # force a secret (debug/testing)
    python main.py --seed 42        # deterministic random word
    python main.py --stats          # print statistics and exit
"""

from __future__ import annotations

import argparse
import sys

from wordle.models import WORD_LENGTH
from wordle.stats import StatsStore, format_stats
from wordle.words import WordListError, WordLists, load_word_lists

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_DATA_ERROR = 3
EXIT_GUI_UNAVAILABLE = 4


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser.

    Returns:
        A configured :class:`argparse.ArgumentParser`.
    """
    parser = argparse.ArgumentParser(
        prog="wordle",
        description="A Wordle clone with a tkinter GUI and a terminal UI.",
        epilog="Runs fully offline; no word lists are ever downloaded.",
    )
    parser.add_argument("--cli", action="store_true", help="play in the terminal instead of a GUI")
    parser.add_argument("--practice", action="store_true",
                        help="use a random word instead of today's puzzle")
    parser.add_argument("--hard", action="store_true",
                        help="hard mode: revealed hints must be reused")
    parser.add_argument("--word", metavar="WORD",
                        help=f"force the secret word ({WORD_LENGTH} letters, debug only)")
    parser.add_argument("--seed", type=int, metavar="N",
                        help="seed the random word for reproducible practice games")
    parser.add_argument("--stats", action="store_true", help="print statistics and exit")
    parser.add_argument("--answers", metavar="PATH", help="path to an answers word list")
    parser.add_argument("--allowed", metavar="PATH",
                        help="path to an allowed-guesses word list")
    parser.add_argument("--stats-file", metavar="PATH",
                        help="override the statistics file location")
    return parser


def validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject nonsensical flag combinations.

    Args:
        parser: The parser, used to emit a usage error.
        args: The parsed arguments.
    """
    if args.word is not None:
        candidate = args.word.strip().lower()
        if len(candidate) != WORD_LENGTH or not candidate.isalpha() or not candidate.isascii():
            parser.error(f"--word must be exactly {WORD_LENGTH} alphabetic letters")
        args.word = candidate
        if args.seed is not None:
            parser.error("--word and --seed cannot be combined")
    if args.seed is not None and not args.practice:
        # A seed only influences random selection, which is practice-only.
        args.practice = True


def load_lists(args: argparse.Namespace) -> WordLists:
    """Load the word lists requested on the command line.

    Args:
        args: The parsed arguments.

    Returns:
        The validated word lists.

    Raises:
        SystemExit: With :data:`EXIT_DATA_ERROR` if a list cannot be loaded.
    """
    try:
        return load_word_lists(args.answers, args.allowed)
    except WordListError as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(EXIT_DATA_ERROR) from error


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the requested front-end.

    Args:
        argv: Argument list; defaults to ``sys.argv[1:]``.

    Returns:
        A process exit code.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    validate_args(parser, args)

    if args.stats:
        print(format_stats(StatsStore(args.stats_file).load()))
        return EXIT_OK

    words = load_lists(args)
    options = {
        "practice": args.practice,
        "hard_mode": args.hard,
        "forced_word": args.word,
        "seed": args.seed,
        "stats_path": args.stats_file,
    }

    if args.cli:
        from wordle.cli import run_cli

        return run_cli(words, **options)

    try:
        from wordle.gui import run_gui
    except ImportError as error:
        print(
            f"error: tkinter is not available ({error}). Re-run with --cli.",
            file=sys.stderr,
        )
        return EXIT_GUI_UNAVAILABLE
    return run_gui(words, **options)


if __name__ == "__main__":
    raise SystemExit(main())
