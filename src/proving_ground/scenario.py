"""Read scenarios: what the owner says and does, and what must be true. See scenarios/README.md for the words.

A mistake in the file is found when it is read, with the scenario and the step, and not in the middle of a run.
"""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from proving_ground.devices import GESTURES
from proving_ground.lab import GUESTS, SERVICES
from proving_ground.link import LOSE_ANSWER, LOSE_REQUEST, STATES
from proving_ground.sound import NOISES, VOICES
from proving_ground.world import THINGS

_ANSWER = {
    "agents",
    "state",
    "kind",
    "answers",
    "never",
    "within",
    "starts_within",
    "tap",
    "problem",
    "spoken",
    "never_spoken",
}
_DEVICE = {"device", "session", "listens", "follow"}
_SPOKEN = {"voice", "noise", "heard", "spoke_ago"}
_COUNT = {"with", "is", "within", "stays"}

PEOPLE_SAY = ("yes", "no", "stop", "up", "down", "left", "on", "off", "go")
"""The words of which there are recordings of real people."""

VERBS: dict[str, set[str]] = {
    # to the voice
    "say": _ANSWER | _DEVICE | _SPOKEN,
    "type": _ANSWER | _DEVICE,
    "silence": _ANSWER | _DEVICE,
    "press": _ANSWER | _DEVICE | {"times", "status"},
    "news": {"items", "answers", "never", "within", "device", "together_with", "abandon"},
    "look": _ANSWER | _DEVICE,
    "door": {"answers", "never", "within", "status", "origin"},
    "choices": {"at_least"},
    # with devices
    "app": {"hears", "noise", "mode", "text"},
    "app_shows": {"within", "gone"},
    "app_is": {"within"},
    "room": {"voice", "noise", "answers", "never", "talks"},
    "meeting": set(),
    "script": set(),
    # to the Apple Bridge
    "note": {"voice", "noise", "status", "times"},
    "notes": set(),
    "send": {"status", "times"},
    "link": {"status", "times"},
    "ask": {"answers", "never", "within", "status"},
    "today": {"answers", "never"},
    # what must be true
    "count": _COUNT,
    "cockpit": _COUNT,
    "jobs": _COUNT,
    "record": _COUNT,
    "lamp": {"is", "within", "stays"},
    "orders": {"is", "within", "stays"},
    "people_answer": {"clips", "at_least", "at_most"},
    "people": {"understood_as", "at_least"},
    # trouble
    "kill": set(),
    "start": set(),
    "model": set(),
    "speech": set(),
    "phone": set(),
    "hub": set(),
    "lose": set(),
    "damage": set(),
    "work": {"seconds", "kill_after"},
    "pause": set(),
    "until": {"within"},
    "together": set(),
    "then": set(),
}
"""Every step has exactly one of these words; beside it stand the words that it allows."""

VALUES: dict[str, tuple[str, ...]] = {
    "kill": tuple(SERVICES),
    "start": tuple(SERVICES),
    "model": STATES,
    "speech": STATES,
    "phone": STATES,
    "hub": (*STATES, "deaf"),
    "lose": (LOSE_REQUEST, LOSE_ANSWER),
    "press": ("yes", "no", "stop"),
    "damage": ("facts", "newest turn", "newest record", "recorder", "journal"),
    "people": PEOPLE_SAY,
    "people_answer": PEOPLE_SAY,
    "count": tuple(THINGS),
    "app": ("open", *GESTURES),
    "app_is": ("speaking", "silent", "listening", "deaf"),
    "voice": VOICES,
    "noise": (*NOISES, "television"),
}


MOST_SHOWN = 70
"""Letters of a step in the report: enough to find it."""


class ScenarioError(ValueError):
    """The file has a mistake. str() says where and what."""


@dataclass(frozen=True)
class Step:
    """One thing the owner does, one check, or one piece of trouble."""

    verb: str
    value: Any
    options: Mapping[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        if self.verb in ("together", "then"):
            return f"{self.verb}: {', '.join(map(str, self.value))}"
        shown = str(self.value)
        shown = shown if len(shown) <= MOST_SHOWN else f"{shown[:MOST_SHOWN]} ..."
        return f"{self.verb} {shown!r}"


@dataclass(frozen=True)
class Scenario:
    """One story. `agents` must be in the orchestrator's registry, otherwise it waits for them."""

    id: str
    title: str
    group: str
    steps: tuple[Step, ...]
    services: tuple[str, ...] = ("voice",)
    agents: tuple[str, ...] = ()
    guests: tuple[str, ...] = ()
    registry: str = ""
    """ "installed": with a copy of the registry that the owner's voice uses today."""
    clock: str = ""
    clock_zone: str = ""
    seconds: float = 90.0
    uses_model: bool = False


def read_scenarios(folder: Path) -> list[Scenario]:
    """All scenarios of the files in `folder`, in order. Raises ScenarioError for the first mistake."""
    found: list[Scenario] = []
    for path in sorted(folder.glob("*.toml")):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            raise ScenarioError(f"{path.name}: {error}") from error
        group = data.get("group", path.stem)
        found += [_scenario(entry, group, path.name) for entry in data.get("scenario", [])]
    twice = {each.id for each in found if [other.id for other in found].count(each.id) > 1}
    if twice:
        raise ScenarioError(f"two scenarios have the same id: {', '.join(sorted(twice))}")
    return found


def _scenario(entry: dict[str, Any], group: str, file: str) -> Scenario:
    name = entry.get("id", "")
    where = f"{file}, {name or 'a scenario without an id'}"
    known = {
        "id",
        "title",
        "steps",
        "services",
        "agents",
        "clock",
        "clock_zone",
        "seconds",
        "uses_model",
        "guests",
        "registry",
    }
    if unknown := set(entry) - known:
        raise ScenarioError(f"{where}: unknown word: {', '.join(sorted(unknown))}")
    if (
        not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(name))
        or not entry.get("title")
        or not entry.get("steps")
    ):
        raise ScenarioError(f"{where}: needs an id such as good-morning, a title and steps")
    services = tuple(entry.get("services", ["voice"]))
    if wrong := set(services) - set(SERVICES):
        raise ScenarioError(f"{where}: there is no service {', '.join(sorted(wrong))}")
    guests = tuple(entry.get("guests", ()))
    if wrong := set(guests) - set(GUESTS):
        raise ScenarioError(f"{where}: there is no guest {', '.join(sorted(wrong))}")
    if not re.fullmatch(r"(\d\d:\d\d:\d\d)?", entry.get("clock", "")):
        raise ScenarioError(f"{where}: clock must look like 23:59:40")
    steps = tuple(
        _step(step, f"{where}, step {number}") for number, step in enumerate(entry["steps"], start=1)
    )
    lists = {"services": services, "agents": tuple(entry.get("agents", ())), "guests": guests}
    return Scenario(**{**entry, "group": group, "steps": steps, **lists})


def _step(entry: Any, where: str) -> Step:
    if not isinstance(entry, dict):
        raise ScenarioError(f"{where}: a step looks like {{ say = '...' }}")
    verbs = [word for word in entry if word in VERBS]
    # "record" and "together" are verbs only; "model", "speech" and "phone" too, so there is no doubt which one leads
    if len(verbs) != 1:
        raise ScenarioError(f"{where}: needs exactly one of {', '.join(VERBS)}")
    verb = verbs[0]
    options = {word: value for word, value in entry.items() if word != verb}
    if unknown := set(options) - VERBS[verb]:
        raise ScenarioError(f"{where}: {verb} does not take {', '.join(sorted(unknown))}")
    for word, value in {verb: entry[verb], **options}.items():
        if word in VALUES and value not in VALUES[word]:
            raise ScenarioError(f"{where}: {word} cannot be {value!r}; use one of {', '.join(VALUES[word])}")
    if "understood_as" in options:
        _check_pattern(options["understood_as"], where)
    for word in ("answers", "never", "spoken", "never_spoken"):
        for pattern in options.get(word, []):
            _check_pattern(pattern, where)
    if verb in ("together", "then"):
        return Step(verb, tuple(_step(each, where) for each in entry[verb]))
    return Step(verb, entry[verb], options)


def _check_pattern(pattern: str, where: str) -> None:
    try:
        re.compile(pattern)
    except re.error as error:
        raise ScenarioError(f"{where}: {pattern!r} is not a pattern: {error}") from error
