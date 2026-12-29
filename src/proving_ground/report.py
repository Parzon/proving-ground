"""The report: what a busy person must know in twenty seconds, then what a builder needs to repeat it. Pure text."""

import os
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from statistics import median
from zoneinfo import ZoneInfo

from proving_ground.results import BROKEN, SHAKY, SPOILT, WAITS, WORKS, History, Result

MOST_PROBLEMS = 3
MOST_LETTERS = 330


def report(results: Sequence[Result], histories: Mapping[str, History], zone: ZoneInfo) -> str:
    """The report of one run. The first lines are the answer; everything after them is for repairing."""
    if not results:
        return "Nothing has been tried yet.\n"
    by_state = {
        state: [r for r in results if r.state == state] for state in (BROKEN, SHAKY, SPOILT, WAITS, WORKS)
    }
    lines = [headline(results), ""]
    for result in by_state[BROKEN]:
        lines.append(f"  BROKEN  {result.title}  ({since(histories.get(result.scenario), zone)})")
    lines += [f"  SHAKY   {result.title}  (failed once, then worked)" for result in by_state[SHAKY]]
    lines += _in_groups(by_state[WORKS])
    if by_state[BROKEN] or by_state[SHAKY]:
        lines += ["", "To repair", "---------"]
        for result in (*by_state[BROKEN], *by_state[SHAKY]):
            lines += _details(result)
    if by_state[SPOILT]:
        lines += ["", "The test itself did not work (says nothing about the projects)"]
        lines += [f"- {r.scenario}: {_short(r.problems[0])}" for r in by_state[SPOILT]]
    if by_state[WAITS]:
        lines += ["", "Waits for a part that is not there yet"]
        lines += [f"- {r.scenario}: {r.problems[0]}" for r in by_state[WAITS]]
    lines += ["", *_measured(results), *_tested(results)]
    return "\n".join(lines) + "\n"


def headline(results: Sequence[Result]) -> str:
    """One sentence: "41 of 45 work, 3 are broken, 1 is shaky."."""
    number = Counter(result.state for result in results)
    tried = number[WORKS] + number[BROKEN] + number[SHAKY]
    if not tried:
        return "Nothing could be tried."
    parts = [f"{number[WORKS]} of {tried} work" if number[WORKS] < tried else f"All {tried} work"]
    parts += [
        f"{number[state]} {word}" for state, word in ((BROKEN, "broken"), (SHAKY, "shaky")) if number[state]
    ]
    if number[WAITS]:
        parts.append(f"{number[WAITS]} wait for a part")
    if number[SPOILT]:
        parts.append(f"{number[SPOILT]} could not be tested")
    return ", ".join(parts) + "."


def since(past: History | None, zone: ZoneInfo) -> str:
    """Since when it is broken, and on which commits it worked last."""
    if past is None or past.first_bad is None:
        return "new"
    first = datetime.fromisoformat(past.first_bad.at).astimezone(zone)
    if past.last_good is None:
        return f"never worked, first tried {first:%d %b %H:%M}"
    changed = [
        f"{name} {past.last_good.versions[name]} -> {commit}"
        for name, commit in past.first_bad.versions.items()
        if past.last_good.versions.get(name, commit) != commit
    ]
    return f"since {first:%d %b %H:%M}" + (
        f", after {', '.join(changed)}" if changed else ", no project had changed"
    )


def repeat(result: Result) -> str:
    """The command that plays this scenario again on the same commits."""
    at = "".join(f" --at {name}={commit}" for name, commit in result.versions.items())
    return f"proving-ground run --only {result.scenario}{at}"


def _in_groups(works: Sequence[Result]) -> list[str]:
    number = Counter(result.group for result in works)
    return (
        ["", "  works   " + ", ".join(f"{group}: {count}" for group, count in number.items())]
        if works
        else []
    )


def _details(result: Result) -> list[str]:
    problems = [f"  {_short(problem)}" for problem in result.problems[:MOST_PROBLEMS]]
    folder = [f"  logs and files: {result.folder}"] if result.folder else []
    return ["", f"{result.scenario} ({result.state})", *problems, f"  repeat: {repeat(result)}", *folder]


def _short(text: str) -> str:
    return text if len(text) <= MOST_LETTERS else text[:MOST_LETTERS] + " ..."


def _measured(results: Sequence[Result]) -> list[str]:
    lines = [_busy(results)]
    for how, words in (("at once", "agent chosen at once"), ("model", "agent chosen by the model")):
        times = [(first, answer) for result in results for kind, first, answer in result.times if kind == how]
        if times:
            first, answer = median(t[0] for t in times), median(t[1] for t in times)
            slowest = max(t[1] for t in times)
            lines.append(
                f"End of speech to first sound, {words}: {first:.1f} s; to the answer {answer:.1f} s, "
                f"slowest {slowest:.1f} s ({len(times)} requests)"
            )
    return lines


def _busy(results: Sequence[Result]) -> str:
    loads = [result.load for result in results if result.load]
    if not loads:
        return "How busy the machine was is not known."
    return f"The machine had a load of {min(loads):.0f} to {max(loads):.0f} on {os.cpu_count()} processors; times are to be read with that."


def _tested(results: Sequence[Result]) -> list[str]:
    together = {name: commit for result in results for name, commit in result.versions.items()}
    versions = ", ".join(f"{name} {commit}" for name, commit in together.items())
    models = sorted({result.model for result in results if result.model})
    return [f"Tested: {versions}. Language model: {', '.join(models) or 'none'}. Run {results[-1].run}."]
