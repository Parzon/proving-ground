"""What was tried and how it ended: one JSON line for each scenario, written as soon as it is known.

From these lines come "since when is it broken" and "what is left to do of the run that was cut off".
"""

import fcntl
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

WORKS, SHAKY, BROKEN, WAITS, SPOILT = "works", "shaky", "broken", "waits", "spoilt"
STATES = (WORKS, SHAKY, BROKEN, WAITS, SPOILT)
"""shaky: failed, and worked when it was tried again. waits: needs a part that is not there yet.
spoilt: the test itself could not be carried out, which says nothing about the projects."""


@dataclass(frozen=True)
class Result:
    """One scenario, tried once or twice, on the commits in `versions`."""

    run: str
    at: str
    scenario: str
    title: str
    group: str
    state: str
    versions: Mapping[str, str]
    problems: tuple[str, ...] = ()
    seconds: float = 0.0
    model: str = ""
    times: tuple[tuple[str, float, float], ...] = ()
    """For each spoken request: how it was decided, seconds to the first sound and to the first word of the answer."""

    folder: str = ""
    load: float = 0.0
    """How many programs wanted to run at the time, as `uptime` says it."""


def add(path: Path, result: Result) -> None:
    """Write one line, whole and on disk before this returns."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        if file.tell() and not _ends_with_newline(path):
            file.write(b"\n")  # the power went in the middle of the line before
        file.write(json.dumps(asdict(result)).encode() + b"\n")
        file.flush()
        os.fsync(file.fileno())


def _ends_with_newline(path: Path) -> bool:
    with path.open("rb") as file:
        file.seek(-1, os.SEEK_END)
        return file.read(1) == b"\n"


def read(path: Path) -> list[Result]:
    """All results, oldest first. A line that a power cut left half written is passed over."""
    found = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else ():
        try:
            found.append(_result(json.loads(line)))
        except (ValueError, TypeError, KeyError):
            continue
    return found


def _result(value: dict[str, Any]) -> Result:
    value["problems"] = tuple(value["problems"])
    value["times"] = tuple((str(how), float(first), float(answer)) for how, first, answer in value["times"])
    return Result(**value)


@dataclass(frozen=True)
class History:
    """The past of one scenario. `last_good` and `first_bad` are results or None."""

    last_good: Result | None = None
    first_bad: Result | None = None
    """The oldest failure since `last_good`."""


def history(results: Iterable[Result], scenario: str) -> History:
    """Since when a scenario is broken. Attempts that say nothing (waits, spoilt) are left out."""
    last_good: Result | None = None
    first_bad: Result | None = None
    for result in results:
        if result.scenario != scenario or result.state not in (WORKS, SHAKY, BROKEN):
            continue
        if result.state == BROKEN:
            first_bad = first_bad or result
        else:
            last_good, first_bad = result, None
    return History(last_good, first_bad)


@dataclass(frozen=True)
class Unfinished:
    """A run that was cut off: its name and the scenarios that are done."""

    run: str
    done: frozenset[str] = field(default_factory=frozenset)


def unfinished(
    results: Iterable[Result], wanted: Iterable[str], versions: Mapping[str, str]
) -> Unfinished | None:
    """The newest run, when it was on the same commits and some of `wanted` are missing in it."""
    listed = list(results)
    if not listed:
        return None
    run = listed[-1].run
    if any(not each.versions.items() <= versions.items() for each in listed if each.run == run):
        return None
    done = frozenset(result.scenario for result in listed if result.run == run and result.state != SPOILT)
    return Unfinished(run, done) if set(wanted) - done and done <= set(wanted) else None
