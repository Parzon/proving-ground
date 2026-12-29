"""Another time of day for the programs of one house, to see them go over midnight. The C part is in clock.c."""

import hashlib
import subprocess
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path

SOURCE = Path(__file__).with_name("clock.c")


class ClockError(OSError):
    """The small library cannot be made. str() says why."""


def clock_shift(now: datetime, clock: str) -> timedelta:
    """How far the clock of the programs is ahead, so that it shows `clock` ("23:59:40") now. Whole seconds."""
    if not clock:
        return timedelta(0)
    hour, minute, second = (int(part) for part in clock.split(":"))
    wanted = now.replace(hour=hour, minute=minute, second=second, microsecond=0)
    ahead = wanted - now.replace(microsecond=0)
    return ahead if ahead > timedelta(0) else ahead + timedelta(days=1)


def make_library(folder: Path) -> Path:
    """The compiled clock.c, made once for each version of it."""
    path = folder / f"clock-{hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:10]}.so"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        being_made = path.with_suffix(".part")
        command = ["gcc", "-shared", "-fPIC", "-O2", "-o", str(being_made), str(SOURCE), "-ldl"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        if done.returncode:
            raise ClockError(f"gcc: {done.stderr.strip()[-300:]}")
        being_made.rename(path)
    return path


def environment(shift: timedelta, folder: Path) -> Mapping[str, str]:
    """What a program must find in its environment so that its clock is `shift` ahead; {} for no shift."""
    if not shift:
        return {}
    return {"LD_PRELOAD": str(make_library(folder)), "PROVING_SHIFT": f"{shift.total_seconds():.0f}"}
