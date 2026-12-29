"""The record of results: nothing is lost by a cut, a run goes on, and "since when" is right."""

from zoneinfo import ZoneInfo

from proving_ground.report import headline, repeat, report, since
from proving_ground.results import BROKEN, SHAKY, SPOILT, WAITS, WORKS, Result, add, history, read, unfinished

ZONE = ZoneInfo("Asia/Kolkata")


def result(scenario="a", state=WORKS, run="r1", hour=1, commit="c1", **more):
    problems = ("step 1: it is dark",) if state != WORKS else ()
    at = f"2026-12-29T{hour:02}:00:00+00:00"
    given = {
        "title": f"The {scenario}",
        "group": "g",
        "versions": {"voice": commit},
        "problems": problems,
        **more,
    }
    return Result(run, at, scenario, state=state, **given)


def test_results_come_back_as_they_were_written(tmp_path):
    path = tmp_path / "new" / "results.jsonl"
    written = [result(times=(("model", 1.0, 2.0),)), result("b", BROKEN)]
    for each in written:
        add(path, each)
    assert read(path) == written
    assert read(tmp_path / "none") == []


def test_a_line_cut_in_the_middle_costs_only_itself(tmp_path):
    path = tmp_path / "results.jsonl"
    add(path, result("a"))
    add(path, result("b"))
    path.write_bytes(path.read_bytes()[:-40])
    add(path, result("c"))
    assert [each.scenario for each in read(path)] == ["a", "c"]


def test_a_run_that_was_cut_off_goes_on_and_a_whole_one_does_not():
    versions = {"voice": "c1"}
    listed = [result("a"), result("b", SPOILT)]
    going_on = unfinished(listed, ["a", "b", "c"], versions)
    assert going_on is not None
    assert (going_on.run, going_on.done) == ("r1", {"a"})
    assert unfinished(listed, ["a"], versions) is None
    assert unfinished(listed, ["a", "b"], {"voice": "c2"}) is None
    assert unfinished([], ["a"], versions) is None


def test_since_when_and_after_which_change():
    good, bad = result(hour=1), result(state=BROKEN, hour=2, commit="c2")
    listed = [
        result(state=BROKEN, hour=0),
        good,
        result(state=WAITS, hour=1),
        bad,
        result(state=BROKEN, hour=3),
    ]
    past = history(listed, "a")
    assert (past.last_good, past.first_bad) == (good, bad)
    assert since(past, ZONE) == "since 29 Dec 07:30, after voice c1 -> c2"
    assert since(history([bad], "a"), ZONE).startswith("never worked")
    assert history([bad, good], "a").first_bad is None


def test_the_first_line_says_it_all():
    listed = [result(), result("b", BROKEN), result("c", SHAKY), result("d", WAITS), result("e", SPOILT)]
    assert headline(listed) == "1 of 3 work, 1 broken, 1 shaky, 1 wait for a part, 1 could not be tested."
    assert headline([result()]) == "All 1 work."
    assert headline([]) == "Nothing could be tried."


def test_the_report_names_what_broke_and_how_to_repeat_it():
    bad = result("b", BROKEN, folder="/tmp/x")
    text = report([result(), bad], {"b": history([bad], "b")}, ZONE)
    assert text.startswith("1 of 2 work, 1 broken.")
    assert "it is dark" in text
    assert repeat(bad) == "proving-ground run --only b --at voice=c1"
    assert repeat(bad) in text
