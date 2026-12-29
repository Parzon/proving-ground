"""Playing scenarios: what counts as broken, shaky, spoilt or waiting."""

import pytest

from proving_ground.results import BROKEN, SHAKY, SPOILT, WAITS, WORKS, Result
from proving_ground.runner import Attempt, choose, missing_part, try_scenario
from proving_ground.scenario import Scenario, Step
from proving_ground.snapshot import Build

GOOD, BAD = Attempt((), 1.0), Attempt(("it is dark",), 1.0)
LOST = Attempt(("no speech service",), 1.0, is_spoilt=True)
BLANK = Result("r", "", "", "", "", "", {})


def scenario(name="a", **more):
    return Scenario(name, name.upper(), more.pop("group", "g"), (Step("pause", 1),), **more)


@pytest.mark.parametrize(
    ("attempts", "state"),
    [
        ([GOOD], WORKS),
        ([BAD, GOOD], SHAKY),
        ([BAD, BAD], BROKEN),
        ([LOST, LOST], SPOILT),
        ([BAD, LOST], BROKEN),
    ],
)
def test_a_failure_is_tried_once_more(attempts, state):
    left = list(attempts)
    result = try_scenario(scenario(), lambda _: left.pop(0), lambda _: "", BLANK)
    assert (result.state, left) == (state, [])
    assert bool(result.problems) == (state != WORKS)


def test_two_different_failures_are_both_told():
    left = [BAD, Attempt(("it is cold",), 1.0)]
    result = try_scenario(scenario(), lambda _: left.pop(0), lambda _: "", BLANK)
    assert result.problems == ("it is cold", "the first time: it is dark")


def test_what_waits_is_not_played():
    result = try_scenario(scenario(), lambda _: pytest.fail("played"), lambda _: "needs the tutor", BLANK)
    assert (result.state, result.problems) == (WAITS, ("needs the tutor",))


def test_a_missing_agent_or_program_is_named(tmp_path):
    (tmp_path / "agents.toml").write_text('[[agent]]\nid = "day"\n')
    builds = {"orchestrator": Build("orchestrator", "c", tmp_path)}
    assert missing_part(scenario(agents=("day",)), builds) == ""
    assert "tutor" in missing_part(scenario(agents=("tutor", "day")), builds)
    assert "home-inbox" in missing_part(scenario(services=("bridge",)), builds)


def test_only_the_projects_that_take_part_are_named():
    blank = Result("r", "", "", "", "", "", {"orchestrator": "a", "home-inbox": "b", "the-tutor": "c"})
    played = scenario(services=("bridge",), guests=("the-tutor",))
    result = try_scenario(played, lambda _: GOOD, lambda _: "", blank)
    assert result.versions == {"home-inbox": "b", "the-tutor": "c"}


def test_scenarios_are_chosen_by_name_or_group():
    listed = [scenario("a"), scenario("b", group="h"), scenario("c")]
    assert choose(listed, []) == listed
    assert [each.id for each in choose(listed, ["h", "c"])] == ["b", "c"]
    with pytest.raises(ValueError, match="zebra"):
        choose(listed, ["zebra"])
