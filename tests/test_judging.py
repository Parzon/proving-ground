import pytest

from proving_ground.judging import doubled, judge_sounds, judge_talk
from proving_ground.phone import Talk
from proving_ground.sound import likeness, words_of


def talk(**changes):
    turn = {
        "state": "done",
        "kind": "turn",
        "heard": "is the fan on",
        "text": "The fan is on.",
        "confirm": None,
    }
    steps = [{"agent": "voice"}, {"agent": "fan"}]
    return Talk(
        turn={**turn, "steps": steps, "problem": None, **changes},
        first_sound=1.0,
        first_answer=2.0,
        ended=3.0,
    )


def test_what_is_as_expected_gives_no_sentence():
    expected = {
        "state": "done|failed",
        "agents": ["fan"],
        "answers": ["fan is on"],
        "never": ["off"],
        "within": 4,
    }
    assert judge_talk(talk(), {**expected, "starts_within": 2, "heard": "Is the fan on?"}) == []


def test_each_difference_is_named():
    expected = {
        "state": "confirm",
        "agents": ["gate"],
        "answers": ["unlocked"],
        "never": ["is on"],
        "tap": True,
    }
    wrong = judge_talk(talk(), {**expected, "within": 1, "starts_within": 0.5, "heard": "Open the gate"})
    assert len(wrong) == 8


def test_no_turn_at_all_is_one_sentence():
    assert judge_talk(Talk(status=404), {"state": "done"}) == ["there was no turn, the service answered 404"]


def test_a_sound_that_says_something_else_is_found():
    assert judge_sounds([("The garden gate is locked.", "The garden gate is locked")]) == []
    assert len(judge_sounds([("The garden gate is locked.", "Rain in the west tomorrow")])) == 1


def test_numbers_and_names_written_otherwise_are_the_same():
    assert likeness("It is 3 o'clock, Anand.", "it is three oclock arnand") > 0.9
    assert likeness("yes", "") == 0


def test_the_same_request_begun_twice_is_the_worst():
    begun = {"agent": "gate", "turn": "t1", "event": "begun"}
    assert doubled([begun, {**begun, "event": "done"}, {**begun, "turn": "t2"}]) == []
    assert doubled([begun, begun]) == ["gate did the same request 2 times"]


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("Twelve times nine is one hundred and eight.", "12 times 9 is 108"),
        ("twenty-one and thirty", "21 and 30"),
        ("one two three", "1 2 3"),
        ("two hundred cups and a lamp", "200 cups and a lamp"),
        ("ten oh five", "10 oh 5"),
        ("", ""),
    ],
)
def test_numbers_in_words_become_digits(said, words):
    assert words_of(said) == words.split()


def test_a_busy_machine_gets_more_time():
    assert len(judge_talk(talk(), {"within": 2, "starts_within": 0.6})) == 2
    assert judge_talk(talk(), {"within": 2, "starts_within": 0.6}, patience=2.0) == []
