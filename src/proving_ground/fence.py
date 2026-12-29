"""Run a program that can only write into the test's own folder and only reach the test's own ports.

The programs under test are the real ones, and by default they write into the owner's real folders. A wrong setting
must not be able to do that. So the kernel (Landlock, no special rights needed) enforces it for the program and for
everything it starts:

    python3 -m proving_ground.fence --read DIR --write DIR --connect PORT --listen PORT -- PROGRAM ARGUMENTS

What is not named cannot be opened; other TCP ports cannot be reached. The program ends when its starter ends.
Not covered: UDP, and Unix sockets given by a path (`programs` hides the one of systemd).
"""

import argparse
import ctypes
import os
import signal
import struct
import sys
from collections.abc import Sequence
from pathlib import Path

CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
RULE_PATH, RULE_PORT = 1, 2
VERSION_QUESTION = 1
LEAST_VERSION = 6
"""From this version on, TCP ports, abstract sockets and signals are covered too (Linux 6.12)."""

EXECUTE, READ_FILE, READ_FOLDER = 1 << 0, 1 << 2, 1 << 3
READ = EXECUTE | READ_FILE | READ_FOLDER
EVERYTHING = (1 << 16) - 1
ONLY_FILES = EXECUTE | (1 << 1) | READ_FILE | (1 << 14) | (1 << 15)
"""The rights that can be given for something that is not a folder: execute, write, read, truncate, control."""

LISTEN, CONNECT = 1, 2
ABSTRACT_SOCKETS, SIGNALS = 1, 2
SET_DEATH_SIGNAL, NO_NEW_RIGHTS = 1, 38

SYSTEM_READ = ("/usr", "/bin", "/lib", "/lib64", "/etc", "/proc", "/sys", "/opt/local-ai/nightshift")
SYSTEM_WRITE = ("/dev",)


class FenceError(OSError):
    """The kernel did not put up the fence. The program must not be started then."""


def _call(number: int, *values: object) -> int:
    libc = ctypes.CDLL(None, use_errno=True)
    result = libc.syscall(ctypes.c_long(number), *values)
    if result < 0:
        code = ctypes.get_errno()
        raise FenceError(code, f"Landlock call {number} failed: {os.strerror(code)}")
    return int(result)


def landlock_version() -> int:
    """What the kernel offers; 0 without Landlock."""
    try:
        return _call(CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(VERSION_QUESTION))
    except FenceError:
        return 0


def put_up(
    read: Sequence[Path], write: Sequence[Path], connect: Sequence[int], listen: Sequence[int]
) -> None:
    """Fence this process in, for good. Paths that do not exist are left out. Raises FenceError."""
    if landlock_version() < LEAST_VERSION:
        raise FenceError(0, "this kernel has no Landlock version 6; nothing is started without the fence")
    rules = struct.pack("QQQ", EVERYTHING, LISTEN | CONNECT, ABSTRACT_SOCKETS | SIGNALS)
    ruleset = _call(CREATE_RULESET, rules, ctypes.c_size_t(len(rules)), ctypes.c_uint32(0))
    for paths, rights in ((read, READ), (write, EVERYTHING)):
        for path in paths:
            if path.exists():
                _allow_path(ruleset, path, rights)
    for ports, right in ((connect, CONNECT), (listen, LISTEN)):
        for port in ports:
            rule = struct.pack("QQ", right, port)
            _call(ADD_RULE, ctypes.c_int(ruleset), ctypes.c_int(RULE_PORT), rule, ctypes.c_uint32(0))
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(NO_NEW_RIGHTS, 1, 0, 0, 0):
        raise FenceError(ctypes.get_errno(), "the process could not give up new rights")
    _call(RESTRICT_SELF, ctypes.c_int(ruleset), ctypes.c_uint32(0))
    os.close(ruleset)


def _allow_path(ruleset: int, path: Path, rights: int) -> None:
    handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
    try:
        allowed = rights if path.is_dir() else rights & ONLY_FILES
        rule = struct.pack("=Qi", allowed, handle)
        _call(ADD_RULE, ctypes.c_int(ruleset), ctypes.c_int(RULE_PATH), rule, ctypes.c_uint32(0))
    finally:
        os.close(handle)


def main(argv: Sequence[str] | None = None) -> int:
    """Put up the fence and become the program."""
    parser = argparse.ArgumentParser(prog="proving_ground.fence", description=__doc__)
    parser.add_argument("--read", action="append", default=[], type=Path)
    parser.add_argument("--write", action="append", default=[], type=Path)
    parser.add_argument("--connect", action="append", default=[], type=int)
    parser.add_argument("--listen", action="append", default=[], type=int)
    parser.add_argument("program", nargs="+")
    given = parser.parse_args(argv)
    ctypes.CDLL(None).prctl(SET_DEATH_SIGNAL, signal.SIGKILL, 0, 0, 0)
    try:
        put_up(
            [*map(Path, SYSTEM_READ), *given.read],
            [*map(Path, SYSTEM_WRITE), *given.write],
            given.connect,
            given.listen,
        )
        os.execvp(given.program[0], given.program)  # noqa: S606  no shell on purpose
    except OSError as error:
        sys.stderr.write(f"fence: {error}\n")
        return 126


if __name__ == "__main__":
    sys.exit(main())
