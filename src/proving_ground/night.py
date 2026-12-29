"""The short version for every night: only looks at the live services, changes nothing, takes about a minute.

It sends GET requests, one sentence to the speech service (which keeps nothing), and one very short question to the
language model, when that has a free place. Its result is one line, for the flight recorder.
"""

import json
import subprocess
import time
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from proving_ground.live import Look, as_object, look, model_id
from proving_ground.settings import Settings
from proving_ground.sound import Sound, SoundError, likeness

SENTENCE = "The kettle is on the stove, and the train leaves at nine."
RECORDER = Path("~/.local/bin/recorder")
MODEL_SECONDS = 90.0


def night(settings: Settings, writes_note: bool) -> int:
    """Look at everything once, print it, and with `writes_note` add one line to the flight recorder."""
    looks = all_looks(settings, datetime.now(ZoneInfo(settings.time_zone)))
    with (settings.own / "nights.jsonl").open("a", encoding="utf-8") as file:
        entry = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "looks": [vars(each) for each in looks],
        }
        file.write(json.dumps(entry) + "\n")
    for each in looks:
        _say(f"{'BROKEN ' if each.problem else 'works  '} {each.what} ({each.seconds:.1f} s) {each.problem}")
    line = one_line(looks)
    _say(line)
    if writes_note:
        subprocess.run([str(RECORDER.expanduser()), "note", line], timeout=60, check=True)
    return 1 if any(each.problem for each in looks) else 0


def _say(text: str) -> None:
    print(text)  # noqa: T201  this is the command's answer


def one_line(looks: Sequence[Look]) -> str:
    """ "Night check: all 9 work." or "Night check: 1 of 9 broken: cockpit does not answer"."""
    wrong = [each for each in looks if each.problem]
    if not wrong:
        return f"Night check: all {len(looks)} work."
    named = "; ".join(f"{each.what}: {each.problem}"[:120] for each in wrong)
    return f"Night check: {len(wrong)} of {len(looks)} broken: {named}"


def all_looks(settings: Settings, now: datetime) -> list[Look]:
    """Every look, one after the other."""
    live = settings.live
    state = f"{live['cockpit']}/api/state"
    looks = [
        look(
            "Apple Bridge",
            f"{live['bridge']}/health",
            lambda body: "" if body.strip() == b"ok" else "is not ok",
            2,
        ),
        look("voice", f"{live['voice']}/health", judge_voice, 5),
        look("cockpit", state, lambda body: "" if as_object(body) else "gives no state", 5),
        look("sources of the cockpit", state, judge_sources, 5),
        look("services and queues", state, judge_services, 5),
        look("today's briefing", state, lambda body: judge_briefing(body, now), 5),
    ]
    looks.append(_timed("speech, there and back", lambda: _speech(Sound(live["speech"], settings.sounds))))
    looks.append(_timed("language model", lambda: _model(live["model"])))
    looks.append(_timed("flight recorder", _recorder))
    return looks


def judge_voice(body: bytes) -> str:
    """What the orchestrator says about itself."""
    health = as_object(body)
    if not health.get("ok"):
        return "is not ok"
    away = [name for name in ("speech", "model", "similarity") if health.get(name) is False]
    problems = [str(each) for each in health.get("registry_problems") or []]
    return "; ".join([*(f"cannot reach {name}" for name in away), *problems])


def judge_sources(body: bytes) -> str:
    """The sections of the cockpit that are crossed out."""
    wrong = [
        f"{name}: {section.get('why')}"
        for name, section in as_object(body).items()
        if isinstance(section, dict) and section.get("ok") is False
    ]
    return "; ".join(wrong)


def judge_services(body: bytes) -> str:
    """Services that failed or keep restarting, and queues whose files cannot be read."""
    state = as_object(body)
    services = [
        f"{each['title']} {each.get('note') or each['state']}"
        for each in _value(state, "services")
        if each.get("state") == "failed" or each.get("note") == "keeps restarting"
    ]
    queues = [
        f"queue {each['name']}: {each['problem']}" for each in _value(state, "queues") if each.get("problem")
    ]
    return "; ".join([*services, *queues])


def judge_briefing(body: bytes, now: datetime) -> str:
    """After eight in the morning there must be one of today; before that, yesterday's is right."""
    news = (as_object(body).get("news") or {}).get("value") or {}
    if not news.get("items"):
        return "there is none"
    if now.hour >= 8 and news.get("date") != f"{now:%Y-%m-%d}":
        return f"the newest is of {news.get('date')}"
    return ""


def _value(state: dict[str, Any], section: str) -> list[dict[str, Any]]:
    value = (state.get(section) or {}).get("value")
    return [each for each in value if isinstance(each, dict)] if isinstance(value, list) else []


def _timed(what: str, check: Callable[[], str]) -> Look:
    began = time.monotonic()
    try:
        problem = check()
    except (OSError, SoundError, ValueError, subprocess.SubprocessError) as error:
        problem = f"{type(error).__name__}: {error}"
    return Look(what, time.monotonic() - began, problem)


def _speech(sound: Sound) -> str:
    heard = sound.heard(sound.speak(SENTENCE, "af_heart"))
    return "" if likeness(SENTENCE, heard) > 0.8 else f"said {SENTENCE!r}, heard {heard!r}"


def _model(address: str) -> str:
    """One word from the model. All places taken is no fault: it works for somebody else."""
    name = model_id(address)
    if not name:
        return "does not answer"
    with urllib.request.urlopen(f"{address}/slots", timeout=10) as answer:  # noqa: S310
        slots = json.load(answer)
    if all(slot.get("is_processing") for slot in slots):
        return ""
    question = {"model": name, "max_tokens": 200, "reasoning_effort": "low"}
    question["messages"] = [{"role": "user", "content": "Say only the word: ready"}]  # type: ignore[assignment]
    request = urllib.request.Request(  # noqa: S310
        f"{address}/v1/chat/completions", json.dumps(question).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=MODEL_SECONDS) as answer:  # noqa: S310
        said = json.load(answer)["choices"][0]["message"].get("content") or ""
    return "" if "ready" in said.lower() else f"asked for one word, it said {said[:60]!r}"


def _recorder() -> str:
    done = subprocess.run(
        [str(RECORDER.expanduser()), "last", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return "" if done.returncode == 0 else done.stderr.strip()[-200:]
