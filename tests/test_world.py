"""The invented house, and counting in it."""

import hashlib
from datetime import UTC, datetime, timedelta

import pytest

from proving_ground.clock import clock_shift
from proving_ground.lab import is_token_of, with_stand_ins
from proving_ground.world import build, count

NOW = datetime(2026, 12, 29, 9, 30, tzinfo=UTC)


@pytest.fixture
def world(tmp_path):
    return build(tmp_path / "house", NOW)


def test_the_house_begins_with_known_numbers(world):
    assert count(world, "ideas") == 2
    assert count(world, "notes", "Emil ladder") == 1
    assert count(world, "facts") == count(world, "turns") == count(world, "actions begun") == 0


def test_what_is_added_is_counted_by_its_words(world):
    (world.ideas / "new.md").write_text("A Lamp for the bread")
    world.facts.write_text("# Facts\n\n- 2026-12-29: The key is in the box.\n")
    world.actions.write_text('{"agent": "oven", "event": "begun"}\n{"agent": "oven", "event": "done"}\n')
    assert count(world, "ideas", "bread lamp") == 1
    assert count(world, "ideas", "bread kettle") == 0
    assert count(world, "facts", "key") == 1
    assert count(world, "actions done", "oven") == 1


def test_an_unknown_thing_is_an_error(world):
    with pytest.raises(KeyError):
        count(world, "elephants")


def test_the_clock_is_moved_forward_and_never_back():
    assert clock_shift(NOW, "") == timedelta(0)
    assert clock_shift(NOW, "23:59:50") == timedelta(hours=14, minutes=29, seconds=50)
    assert clock_shift(NOW, "09:00:00") == timedelta(hours=23, minutes=30)


def test_a_token_is_known_by_its_hash_also_when_it_begins_with_a_dash():
    stored = "sha256:" + hashlib.sha256(b"-abc").hexdigest() + "\n"
    assert is_token_of("-abc", stored)
    assert not is_token_of("abc", stored)


def test_our_agents_stand_before_the_closing_table():
    text = with_stand_ins('[[agent]]\nid = "day"\n\n[self]\nexamples = []\n', '[[agent]]\nid = "oven"')
    assert text.index("day") < text.index("oven") < text.index("[self]")
    assert with_stand_ins('[[agent]]\nid = "day"', "ours").strip().endswith("ours")
