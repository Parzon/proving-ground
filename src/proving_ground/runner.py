"""Run scenarios one after the other, each in a house of its own, and note how it ended.

A scenario that fails is tried once more: the language model and the timing of a busy machine are not the same twice,
and "always broken" is another message than "sometimes". Both attempts count; a second success makes it "shaky".
"""

import json
import os
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from proving_ground.acting import Stage
from proving_ground.browser import BrowserError
from proving_ground.judging import doubled, judge_sounds
from proving_ground.lab import SERVICES, Lab, Order, agent_ids
from proving_ground.phone import PhoneError
from proving_ground.programs import ProgramError
from proving_ground.results import BROKEN, SHAKY, SPOILT, WAITS, WORKS, Result
from proving_ground.scenario import Scenario
from proving_ground.settings import Settings
from proving_ground.snapshot import Build
from proving_ground.sound import Sound, SoundError
from proving_ground.world import World, count

TROUBLE = ("model", "speech", "kill", "damage")
ERROR_IN_LOG = re.compile(r"^(Traceback \(most recent call last\)|ERROR.*|CRITICAL.*)", re.MULTILINE)


@dataclass(frozen=True)
class Attempt:
    """One performance of a scenario."""

    problems: tuple[str, ...]
    seconds: float
    times: tuple[tuple[str, float, float], ...] = ()
    folder: str = ""
    is_spoilt: bool = False


def try_scenario(
    scenario: Scenario,
    perform: Callable[[Scenario], Attempt],
    missing: Callable[[Scenario], str],
    blank: Result,
) -> Result:
    """The result of a scenario; `blank` has what is the same for the whole run; of its
    versions only those of the projects that take part are kept. `perform` is called once or twice."""
    used = {*(SERVICES[service] for service in scenario.services), *scenario.guests}
    versions = {project: commit for project, commit in blank.versions.items() if project in used}
    result = replace(
        blank, scenario=scenario.id, title=scenario.title, group=scenario.group, versions=versions
    )
    load = round(os.getloadavg()[0], 1)
    result = replace(result, at=datetime.now(UTC).isoformat(timespec="seconds"), load=load)
    why = missing(scenario)
    if why:
        return replace(result, state=WAITS, problems=(why,))
    first = perform(scenario)
    if not first.problems:
        return _with(result, WORKS, first)
    second = perform(scenario)
    if first.is_spoilt and second.is_spoilt:
        return _with(result, SPOILT, second)
    if not second.problems:
        return replace(_with(result, SHAKY, second), problems=first.problems, folder=first.folder)
    if first.is_spoilt or second.is_spoilt:
        return _with(result, BROKEN, first if second.is_spoilt else second)
    before = tuple(
        f"the first time: {problem}" for problem in first.problems if problem not in second.problems
    )
    return _with(result, BROKEN, replace(second, problems=second.problems + before))


def _with(result: Result, state: str, attempt: Attempt) -> Result:
    seconds = round(attempt.seconds, 1)
    return replace(
        result,
        state=state,
        problems=attempt.problems,
        seconds=seconds,
        times=attempt.times,
        folder=attempt.folder,
    )


def order_of(scenario: Scenario) -> Order:
    """What the house of this scenario needs."""
    is_as_installed = scenario.registry == "installed"
    return Order(scenario.services, scenario.guests, is_as_installed, scenario.clock, scenario.clock_zone)


def missing_part(scenario: Scenario, builds: Mapping[str, Build]) -> str:
    """What a scenario needs and is not there yet, "" when it can be played."""
    for service in scenario.services:
        if SERVICES[service] not in builds:
            return f"needs {SERVICES[service]}, which has no program on this commit"
    for guest in scenario.guests:
        if guest not in builds or not (builds[guest].folder / "docs/agent.toml").exists():
            return f"needs {guest}, which has no agent on this commit"
    if not scenario.agents:
        return ""
    entries = (builds["orchestrator"].folder / "agents.toml").read_text(encoding="utf-8")
    absent = sorted(set(scenario.agents) - agent_ids(entries))
    return f"needs the agent {', '.join(absent)}, which the orchestrator does not know yet" if absent else ""


def perform(scenario: Scenario, settings: Settings, builds: Mapping[str, Build], sound: Sound) -> Attempt:
    """Play a scenario once in a new house."""
    began = time.monotonic()
    folder = ""
    try:
        with Lab(settings, builds, order_of(scenario)) as lab:
            folder = str(lab.world.root)
            stage = Stage(lab, sound, scenario)
            try:
                problems = _play(stage, scenario, began)
            finally:
                errors = stage.close_devices()
            problems += errors
            problems += _always(stage, sound)
            away = _who_was_away(stage)
    except (SoundError, ProgramError, OSError) as error:
        return Attempt(
            (f"{type(error).__name__}: {error}",), time.monotonic() - began, (), folder, is_spoilt=True
        )
    if problems and away:
        problems = [f"{away} went away in the middle, for everybody", *problems]
    return Attempt(
        tuple(problems), time.monotonic() - began, _times(stage), folder, is_spoilt=bool(problems and away)
    )


def _who_was_away(stage: Stage) -> str:
    """The live service that all tests share and that was restarted meanwhile, "" when none was. It says nothing about
    the projects. A speech service of the house's own is killed by the scenario itself and does not count."""
    names = {"model": "the language model", "speech": "the speech service"}
    shared = [name for name in names if name not in stage.lab.programs]
    return " and ".join(names[name] for name in shared if stage.lab.links[name].seen.away)


def _play(stage: Stage, scenario: Scenario, began: float) -> list[str]:
    """The steps in order. The first one that goes wrong ends it: what comes after it would only confuse."""
    for number, step in enumerate(scenario.steps, start=1):
        if time.monotonic() - began > scenario.seconds:
            return [f"step {number} ({step}): the scenario took longer than {scenario.seconds:g} s"]
        try:
            problems = stage.do(step)
        except (PhoneError, BrowserError) as error:
            problems = [str(error)]
        if problems:
            return [f"step {number} ({step}): {problem}" for problem in problems]
    return []


def _always(stage: Stage, sound: Sound) -> list[str]:
    """What must be true after every scenario, whatever it was about. Where something was broken on purpose, a program
    may write into its log that it met an error."""
    world = stage.lab.world
    is_troubled = any(step.verb in TROUBLE for step in stage.scenario.steps)
    problems = doubled(actions_of(world))
    for name, program in stage.lab.programs.items():
        if name not in stage.meant_to_end and not program.is_running:
            problems.append(f"{SERVICES[name]} has ended by itself: {program.last_words()}")
        log = program.log.read_text(encoding="utf-8", errors="replace") if program.log.exists() else ""
        if not is_troubled and (found := ERROR_IN_LOG.search(log)):
            problems.append(f"an error is in the log of {SERVICES[name]}: {log[found.start() :][:300]!r}")
    if not _somebody_is_listening(stage) and (left := count(world, "recordings")):
        problems.append(f"{left} recordings of the owner's voice were kept")
    spoken = {text: wav for talk in stage.talks for _, text, wav in talk.sounds}
    return problems + judge_sounds([(text, sound.heard(wav)) for text, wav in spoken.items()])


def _somebody_is_listening(stage: Stage) -> bool:
    return any(talk.turn.get("state") == "hearing" for talk in stage.talks)


def actions_of(world: World) -> list[dict[str, Any]]:
    """What the stand-in agents have noted."""
    lines = world.actions.read_text(encoding="utf-8").splitlines() if world.actions.exists() else []
    return [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]


def _times(stage: Stage) -> tuple[tuple[str, float, float], ...]:
    """For each spoken answer: how the agent was chosen ("model" or "at once"), the first sound, the first word of the
    answer. An agent that was chosen at once may still ask the model itself."""
    found = []
    for talk in stage.talks:
        marks = talk.turn.get("marks") or {}
        if talk.first_sound is None or talk.first_answer is None or "decided" not in marks:
            continue
        by_model = marks["decided"] - marks.get("heard", 0) > 400
        found.append(
            ("model" if by_model else "at once", round(talk.first_sound, 2), round(talk.first_answer, 2))
        )
    return tuple(found)


def new_run() -> str:
    """The name of a run: the time at which it began."""
    return f"{datetime.now(UTC):%Y%m%d-%H%M%S}"


def choose(scenarios: Sequence[Scenario], only: Sequence[str]) -> list[Scenario]:
    """The scenarios whose id or group is in `only`; all when it is empty. Raises ValueError for an unknown name."""
    names = {each.id for each in scenarios} | {each.group for each in scenarios}
    if unknown := sorted(set(only) - names):
        raise ValueError(f"there is no scenario or group called {', '.join(unknown)}")
    return [each for each in scenarios if not only or each.id in only or each.group in only]
