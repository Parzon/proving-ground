"""Reading scenarios: the real files are right, and a mistake is named."""

from pathlib import Path

import pytest

from proving_ground.acting import Stage
from proving_ground.scenario import VERBS, ScenarioError, Step, read_scenarios

REAL = Path(__file__).parent.parent / "scenarios"


def read(tmp_path, text):
    (tmp_path / "a.toml").write_text(text)
    return read_scenarios(tmp_path)


def one(steps, more=""):
    return f'[[scenario]]\nid = "a"\ntitle = "A"\n{more}\nsteps = [{steps}]\n'


def test_the_real_scenarios_can_be_read_and_are_at_least_forty():
    assert len(read_scenarios(REAL)) >= 40


def test_every_word_can_be_carried_out():
    assert [verb for verb in VERBS if not hasattr(Stage, f"_{verb}")] == []


def test_every_word_is_explained():
    explained = (REAL / "README.md").read_text()
    assert [verb for verb in VERBS if f"`{verb}`" not in explained] == []


def test_a_scenario_is_read_with_its_steps(tmp_path):
    text = 'group = "g"\n' + one('{ say = "Hello.", voice = "bf_emma", state = "done" }, { pause = 1 }')
    (scenario,) = read(tmp_path, text)
    assert (scenario.group, scenario.services, len(scenario.steps)) == ("g", ("voice",), 2)
    assert scenario.steps[0].options == {"voice": "bf_emma", "state": "done"}


@pytest.mark.parametrize(
    ("text", "names"),
    [
        (one('{ shout = "Hello." }'), "step 1"),
        (one('{ say = "Hello.", colour = "red" }'), "colour"),
        (one('{ say = "Hello.", voice = "my own" }'), "my own"),
        (one('{ say = "Hello.", answers = ["("] }'), "pattern"),
        (one('{ count = "elephants" }'), "elephants"),
        (one('{ together = [{ kill = "the king" }] }'), "the king"),
        (one("{ pause = 1 }", 'services = ["kitchen"]'), "kitchen"),
        (one("{ pause = 1 }", 'clock = "midnight"'), "clock"),
        (one("{ pause = 1 }", "tired = true"), "tired"),
        (one(""), "steps"),
        (one("{ pause = 1 }") * 2, "same id"),
        ("not toml", "a.toml"),
    ],
)
def test_a_mistake_is_named(tmp_path, text, names):
    with pytest.raises(ScenarioError, match=names):
        read(tmp_path, text)


def test_a_long_step_is_shown_short_so_that_the_reason_can_be_read():
    assert str(Step("say", "Hello.")) == "say 'Hello.'"
    assert len(str(Step("choices", ["a sentence"] * 50))) < 100
