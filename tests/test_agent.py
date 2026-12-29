import json

import pytest
from test_results import ZONE, result

from proving_ground.agent import answer, serve
from proving_ground.results import BROKEN, WAITS


def test_all_well_in_one_sentence():
    said = answer(
        [result("old", BROKEN, run="r0"), result("a", run="r1"), result("b", WAITS, run="r1")], ZONE
    )
    assert said["reply"] == "Everything I tried works together: 1 tests, last run Tuesday at 06:30."


def test_what_is_broken_is_named_without_marks_that_cannot_be_spoken():
    listed = [result(name, BROKEN) for name in "abc"] + [result("d")]
    said = answer(listed, ZONE)
    assert said["reply"].startswith("3 of 4 tests fail")
    assert "The a; The b; and 1 more." in said["reply"]
    assert "*" not in said["reply"]
    assert "never worked" in said["show"]


def test_the_protocol_ends_with_a_reply():
    lines = []
    serve('{"request": "does it work"}', lambda: [], ZONE, lines.append)
    assert [list(json.loads(line)) for line in lines] == [["activity"], ["reply"]]
    with pytest.raises(ValueError, match="request"):
        serve("[]", lambda: [], ZONE, lines.append)
