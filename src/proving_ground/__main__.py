"""Command line entry point."""

import argparse
import sys
from collections.abc import Sequence

from proving_ground import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, run the command, return the exit code."""
    parser = argparse.ArgumentParser(
        prog="proving_ground",
        description="Proves that all the projects of a home server work together, by using them as their owner would.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
