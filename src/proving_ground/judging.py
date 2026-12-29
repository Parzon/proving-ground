"""Compare what came with what was expected. Values in, sentences out: no network, no clock.

Every sentence says what was expected and what came instead, because it goes into the report as it is.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from proving_ground.phone import Talk
from proving_ground.sound import likeness

LEAST_LIKENESS = 0.7
"""Below this, a spoken sentence was not what stands in the turn. Correct ones reach 0.8 and more."""

SHORT_SENTENCE = 12
"""In sentences with fewer letters one misheard word weighs too much."""


def judge_talk(talk: Talk, expected: Mapping[str, Any], patience: float = 1.0) -> list[str]:
    """What is wrong with an answer of the voice. `patience` stretches all time limits: a busy machine is slower, and
    that is nobody's mistake."""
    if not talk.turn:
        return [f"there was no turn, the service answered {talk.status}"]
    turn, wrong = talk.turn, []
    for word in ("state", "kind"):
        if word in expected and turn[word] not in str(expected[word]).split("|"):
            wrong.append(f"expected {word} {expected[word]!r}, it is {turn[word]!r}{_because(turn)}")
    if "agents" in expected:
        used = sorted({step["agent"] for step in turn["steps"] if step["agent"] != "voice"})
        if used != sorted(expected["agents"]):
            wrong.append(
                f"expected the agents {sorted(expected['agents'])}, asked were {used}, heard was {turn['heard']!r}"
            )
    if "tap" in expected and (turn["confirm"] or {}).get("tap") is not expected["tap"]:
        wrong.append(f"expected a question with tap {expected['tap']}, it is {turn['confirm']}")
    if "heard" in expected and likeness(expected["heard"], turn["heard"]) < LEAST_LIKENESS:
        wrong.append(f"said was {expected['heard']!r}, heard was {turn['heard']!r}")
    if "problem" in expected and not re.search(expected["problem"], turn["problem"] or "", re.IGNORECASE):
        wrong.append(f"expected the problem {expected['problem']!r}, it is {turn['problem']!r}")
    asked = (turn["confirm"] or {}).get("text", "")
    wrong += judge_text(f"{turn['text']} {asked} {talk.spoken}", expected)
    only_spoken = {"answers": expected.get("spoken", ()), "never": expected.get("never_spoken", ())}
    wrong += judge_text(talk.spoken, only_spoken)
    wrong += _judge_times(talk, expected, patience)
    return wrong


def _because(turn: Mapping[str, Any]) -> str:
    problem = f", problem: {turn['problem']}" if turn.get("problem") else ""
    return f"; heard {turn['heard']!r}, answered {turn['text'][:160]!r}{problem}"


def _judge_times(talk: Talk, expected: Mapping[str, Any], patience: float) -> list[str]:
    wrong = []
    within, starts_within = (expected.get(word, 1e9) * patience for word in ("within", "starts_within"))
    if "starts_within" in expected and talk.first_sound is None:
        wrong.append("no sound came")
    elif (talk.first_sound or 0) > starts_within:
        wrong.append(
            f"the first sound came after {talk.first_sound:.1f} s, allowed are {starts_within:.1f} s now"
        )
    if talk.ended > within:
        wrong.append(f"it took {talk.ended:.1f} s, allowed are {within:.1f} s now")
    return wrong


def judge_text(text: str, expected: Mapping[str, Any]) -> list[str]:
    """`answers`: every pattern must be found; `never`: none may be."""
    wrong = [
        f"the answer should hold {pattern!r}, it was {text[:200]!r}"
        for pattern in expected.get("answers", ())
        if not re.search(pattern, text, re.IGNORECASE)
    ]
    for pattern in expected.get("never", ()):
        found = re.search(pattern, text, re.IGNORECASE)
        if found:
            wrong.append(f"the answer must not say {found[0]!r}, it was {text[:200]!r}")
    return wrong


def judge_sounds(sounds: Sequence[tuple[str, str]]) -> list[str]:
    """Pairs of what should have been spoken and what was heard in the sound."""
    return [
        f"the sound does not say what is written: {written!r}, heard {heard!r}"
        for written, heard in sounds
        if len(written) >= SHORT_SENTENCE and likeness(written, heard) < LEAST_LIKENESS
    ]


def doubled(actions: Sequence[Mapping[str, Any]]) -> list[str]:
    """Actions that began more than once for the same request: the worst thing that can happen."""
    seen: dict[tuple[Any, ...], int] = {}
    for action in actions:
        if action.get("event") == "begun":
            key = (action.get("agent"), action.get("turn"))
            seen[key] = seen.get(key, 0) + 1
    return [f"{agent} did the same request {count} times" for (agent, _), count in seen.items() if count > 1]
