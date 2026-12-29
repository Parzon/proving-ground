"""Start, kill and restart the programs under test, each behind the fence."""

import contextlib
import os
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

START_SECONDS = 45.0
STOP_SECONDS = 10.0


def descendants(number: int) -> list[int]:
    """The process ids of everything that this process has started, and what that has started."""
    found: list[int] = []
    for path in Path(f"/proc/{number}/task").glob("*/children"):
        with contextlib.suppress(OSError):
            for child in path.read_text().split():
                found += [int(child), *descendants(int(child))]
    return found


class ProgramError(Exception):
    """A program under test did not start. str() says which one and ends with its last words."""


@dataclass(frozen=True)
class Fence:
    """What a program may open. See `fence`."""

    read: tuple[Path, ...] = ()
    write: tuple[Path, ...] = ()
    connect: tuple[int, ...] = ()
    listen: tuple[int, ...] = ()

    def command(self, program: Sequence[str]) -> list[str]:
        """The arguments that start `program` behind this fence."""
        given: list[str] = []
        for option, values in (
            ("--read", self.read),
            ("--write", self.write),
            ("--connect", self.connect),
            ("--listen", self.listen),
        ):
            for value in values:
                given += [option, str(value)]
        return [sys.executable, "-m", "proving_ground.fence", *given, "--", *program]


@dataclass
class Program:
    """One service. `health` is an address that answers 200 when it is ready, "" when there is none."""

    name: str
    command: Sequence[str]
    environment: Mapping[str, str]
    fence: Fence
    log: Path
    health: str = ""
    _process: "subprocess.Popen[bytes] | None" = field(default=None, repr=False)

    @property
    def is_running(self) -> bool:
        """Whether its process is there."""
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        """Start it and wait until it is ready. Raises ProgramError."""
        if self.is_running:
            return
        # the fence itself is a module of this package; what it starts gets its own PYTHONPATH from `env`
        own = f"PYTHONPATH={self.environment.get('PYTHONPATH', '')}"
        command = self.fence.command(["/usr/bin/env", own, *self.command])
        environment = {**self.environment, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        with self.log.open("ab") as log:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                env=environment,
                cwd=self.log.parent,
                start_new_session=True,
            )
        os.setpriority(os.PRIO_PROCESS, self._process.pid, 10)
        self._wait_until_ready()

    def _wait_until_ready(self) -> None:
        end = time.monotonic() + START_SECONDS
        while time.monotonic() < end:
            if not self.is_running:
                raise ProgramError(f"{self.name} ended at the start: {self.last_words()}")
            if not self.health or self._is_healthy():
                return
            time.sleep(0.05)
        raise ProgramError(f"{self.name} was not ready after {START_SECONDS:g} seconds: {self.last_words()}")

    def _is_healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self.health, timeout=5) as answer:  # noqa: S310  an address of the lab
                return bool(answer.status == 200)
        except OSError:
            return False

    def kill(self) -> None:
        """End it and all it has started without any warning, as a power cut does. What it has started may have a
        process group of its own, so everything below it is looked up first."""
        below = descendants(self._process.pid) if self._process else []
        self._end(signal.SIGKILL)
        for number in below:
            with contextlib.suppress(ProcessLookupError):
                os.kill(number, signal.SIGKILL)

    def stop(self) -> None:
        """Ask it to end, as systemd does; by force when it does not."""
        self._end(signal.SIGTERM)

    def _end(self, sign: int) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        for each in (sign, signal.SIGKILL):
            try:
                os.killpg(process.pid, each)
                process.wait(STOP_SECONDS)
            except (ProcessLookupError, PermissionError):
                process.wait(STOP_SECONDS)
                return
            except subprocess.TimeoutExpired:
                continue

    def last_words(self) -> str:
        """The end of its log, in one line."""
        try:
            lines = self.log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        except OSError:
            return "it wrote nothing"
        return " / ".join(lines[-3:])[-400:] or "it wrote nothing"
