"""This project as an agent of the voice: "does everything still work together?" It only reads old results.

One JSON object comes in, JSON lines go out, as the contract of the orchestrator says.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from proving_ground.report import since
from proving_ground.results import BROKEN, SHAKY, WAITS, WORKS, Result, history

MOST_NAMED = 2


def last_run(results: Sequence[Result]) -> list[Result]:
    """The results of the newest run, each scenario once."""
    if not results:
        return []
    return list({each.scenario: each for each in results if each.run == results[-1].run}.values())


def answer(results: Sequence[Result], zone: ZoneInfo) -> dict[str, Any]:
    """What to say, in two short sentences, and what to show."""
    run = last_run(results)
    if not run:
        return {"reply": "I have not tested anything yet."}
    tried = [each for each in run if each.state in (WORKS, SHAKY, BROKEN)]
    broken = [each for each in tried if each.state == BROKEN]
    when = datetime.fromisoformat(run[-1].at).astimezone(zone)
    if not broken:
        first = f"Everything I tried works together: {len(tried)} tests, last run {when:%A at %H:%M}."
        return {"reply": first, "show": _shown(run, results, zone)}
    named = "; ".join(_spoken(each.title) for each in broken[:MOST_NAMED])
    more = f"; and {len(broken) - MOST_NAMED} more" if len(broken) > MOST_NAMED else ""
    first = f"{len(broken)} of {len(tried)} tests fail, last run {when:%A at %H:%M}."
    return {"reply": f"{first} This does not hold: {named}{more}.", "show": _shown(run, results, zone)}


def _spoken(title: str) -> str:
    return title.replace('"', "").replace(";", ",").rstrip(".")


def _shown(run: Sequence[Result], everything: Sequence[Result], zone: ZoneInfo) -> str:
    broken = [
        f"- **{each.title}** ({since(history(everything, each.scenario), zone)})"
        for each in run
        if each.state == BROKEN
    ]
    waits = sum(each.state == WAITS for each in run)
    works = sum(each.state in (WORKS, SHAKY) for each in run)
    return "\n".join([*broken, f"- {works} work, {waits} wait for a part"])


def serve(
    order: str, read: Callable[[], Sequence[Result]], zone: ZoneInfo, emit: Callable[[str], None]
) -> None:
    """Answer one order. Raises ValueError when it is not an order."""
    value = json.loads(order)
    if not isinstance(value, Mapping) or not isinstance(value.get("request"), str):
        raise ValueError("the order must be a JSON object with a request")
    emit(json.dumps({"activity": "Looking at the last test"}))
    emit(json.dumps(answer(read(), zone)))
