"""Looks at the live services that change nothing: is it up, does it answer, how fast."""

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

SECONDS = 10.0


@dataclass(frozen=True)
class Look:
    """One look at one service. `problem` is "" when all is well."""

    what: str
    seconds: float
    problem: str = ""


def look(what: str, address: str, judge: Callable[[bytes], str], most_seconds: float) -> Look:
    """GET `address`. `judge` says what is wrong with the body, "" for nothing."""
    began = time.monotonic()
    try:
        with urllib.request.urlopen(address, timeout=SECONDS) as answer:  # noqa: S310  addresses from the settings
            body = answer.read()
    except urllib.error.HTTPError as error:
        return Look(what, time.monotonic() - began, f"answers with {error.code}")
    except OSError as error:
        return Look(what, time.monotonic() - began, f"does not answer: {error}")
    seconds = time.monotonic() - began
    problem = judge(body)
    if not problem and seconds > most_seconds:
        problem = f"took {seconds:.1f} s, allowed are {most_seconds:g} s"
    return Look(what, seconds, problem)


def as_object(body: bytes) -> dict[str, Any]:
    """The body as a JSON object, {} when it is none."""
    try:
        value = json.loads(body)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def model_id(address: str) -> str:
    """The name of the language model that answers now, "" when none does."""
    try:
        with urllib.request.urlopen(f"{address}/v1/models", timeout=SECONDS) as answer:  # noqa: S310
            data = as_object(answer.read()).get("data") or [{}]
    except OSError:
        return ""
    return str(data[0].get("id", ""))
