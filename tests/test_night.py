"""What the nightly look makes of the answers of the live services."""

import json
from datetime import UTC, datetime

from proving_ground.live import Look
from proving_ground.night import judge_briefing, judge_services, judge_sources, judge_voice, one_line


def as_body(value):
    return json.dumps(value).encode()


def test_one_line_for_the_recorder():
    assert one_line([Look("a", 1.0), Look("b", 1.0)]) == "Night check: all 2 work."
    assert one_line([Look("a", 1.0), Look("b", 1.0, "is dark")]) == "Night check: 1 of 2 broken: b: is dark"


def test_the_voice_says_what_it_cannot_reach():
    assert judge_voice(as_body({"ok": True, "speech": True, "model": True, "registry_problems": []})) == ""
    wrong = judge_voice(as_body({"ok": True, "speech": False, "registry_problems": ["agent x: no command"]}))
    assert wrong == "cannot reach speech; agent x: no command"
    assert judge_voice(b"<html>") == "is not ok"


def test_crossed_out_sources_and_failed_services_are_named():
    services = [
        {"title": "Voice", "state": "failed", "note": None},
        {"title": "Deck", "state": "on", "note": None},
    ]
    state = {
        "now": "x",
        "gpu": {"ok": False, "why": "timed out"},
        "services": {"ok": True, "value": services},
    }
    assert judge_sources(as_body(state)) == "gpu: timed out"
    assert judge_services(as_body(state)) == "Voice failed"


def test_the_briefing_must_be_of_today_only_after_eight():
    body = as_body({"news": {"ok": True, "value": {"date": "2026-12-28", "items": [{}]}}})
    assert judge_briefing(body, datetime(2026, 12, 29, 7, tzinfo=UTC)) == ""
    assert "2026-12-28" in judge_briefing(body, datetime(2026, 12, 29, 9, tzinfo=UTC))
    assert judge_briefing(as_body({}), datetime(2026, 12, 29, 7, tzinfo=UTC)) == "there is none"
