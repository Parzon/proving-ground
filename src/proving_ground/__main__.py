"""Command line entry point.

    proving-ground run [--only ID ...] [--at PROJECT=COMMIT ...] [--fresh]   play the scenarios in houses of their own
    proving-ground night                     five minutes, only harmless looks at the live services
    proving-ground report                    the report of the last run again
    proving-ground list                      what is played
    proving-ground agent                     one request of the voice as JSON on standard input

Exit codes: 0 all is well, 1 something is broken, 2 the command, the settings or the scenarios are wrong.
"""

import argparse
import fcntl
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from zoneinfo import ZoneInfo

from proving_ground import results as kept
from proving_ground.agent import serve
from proving_ground.lab import GUESTS, SERVICES
from proving_ground.live import model_id
from proving_ground.night import night
from proving_ground.report import headline, report
from proving_ground.results import BROKEN, SPOILT, Result
from proving_ground.runner import choose, missing_part, new_run, perform, try_scenario
from proving_ground.scenario import Scenario, ScenarioError, read_scenarios
from proving_ground.settings import Settings, SettingsError, load_settings
from proving_ground.snapshot import Build, SnapshotError, find_commit, has_program, take
from proving_ground.sound import Sound

SCENARIOS = Path(__file__).resolve().parent.parent.parent / "scenarios"


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, call the right function, return the exit code."""
    parser = _parser()
    given = parser.parse_args(argv)
    if given.command is None:
        parser.print_help()
        return 0
    try:
        return _carry_out(given, load_settings(os.environ))
    except BlockingIOError:
        print("another run is going on", file=sys.stderr)
    except (SettingsError, ScenarioError, SnapshotError, ValueError) as error:
        print(error, file=sys.stderr)
    return 2


def _carry_out(given: argparse.Namespace, settings: Settings) -> int:
    if given.command == "agent":
        serve(sys.stdin.read(), lambda: kept.read(settings.results), ZoneInfo(settings.time_zone), _emit)
        return 0
    if given.command == "report":
        return _report(settings)
    scenarios = read_scenarios(given.scenarios)
    if given.command == "list":
        _list(scenarios)
        return 0
    settings.own.mkdir(parents=True, exist_ok=True)
    with (settings.own / "lock").open("w") as lock:
        fcntl.flock(
            lock, fcntl.LOCK_EX | fcntl.LOCK_NB
        )  # one house at a time: the model and the CPU are shared
        if given.command == "night":
            return night(settings, given.note)
        return _run(settings, choose(scenarios, given.only), given)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="proving_ground", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--scenarios", type=Path, default=SCENARIOS, help="the folder of scenario files")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run", help="play the scenarios")
    run.add_argument(
        "--only", action="append", default=[], metavar="ID", help="a scenario or a group; can be repeated"
    )
    run.add_argument(
        "--at", action="append", default=[], metavar="PROJECT=COMMIT", help="another commit than main"
    )
    run.add_argument("--fresh", action="store_true", help="do not go on with a run that was cut off")
    look = commands.add_parser("night", help="harmless checks of the live services")
    look.add_argument("--note", action="store_true", help="write one line to the flight recorder")
    commands.add_parser("report", help="the report of the last run")
    commands.add_parser("agent", help="answer the voice")
    commands.add_parser("list", help="the scenarios")
    return parser


def _emit(line: str) -> None:
    print(line, flush=True)


def _list(scenarios: Sequence[Scenario]) -> None:
    group = ""
    for scenario in scenarios:
        if scenario.group != group:
            group = scenario.group
            print(f"\n{group}")
        print(f"  {scenario.id:42} {scenario.title}")
    print(f"\n{len(scenarios)} scenarios")


def _builds(settings: Settings, at: Sequence[str]) -> dict[str, Build]:
    refs = dict(settings.refs)
    for entry in at:
        project, mark, ref = entry.partition("=")
        if not mark or project not in (*SERVICES.values(), *GUESTS):
            raise ValueError(
                f"--at takes PROJECT=COMMIT with one of {', '.join((*SERVICES.values(), *GUESTS))}"
            )
        refs[project] = ref
    found = {}
    for project in (*SERVICES.values(), *GUESTS):
        repository = settings.projects / project
        if not repository.is_dir():
            continue
        commit = find_commit(repository, refs.get(project, "main"))
        if has_program(repository, commit):
            found[project] = take(repository, commit, settings.builds)
    return found


def _run(settings: Settings, scenarios: Sequence[Scenario], given: argparse.Namespace) -> int:
    builds = _builds(settings, given.at)
    versions = {project: build.commit for project, build in builds.items()}
    names = [scenario.id for scenario in scenarios]
    before = None if given.fresh else kept.unfinished(kept.read(settings.results), names, versions)
    run = before.run if before else new_run()
    done = before.done if before else frozenset()
    if done:
        print(f"going on with run {run}: {len(done)} of {len(names)} are done")
    sound = Sound(f"http://127.0.0.1:{settings.speech_port}", settings.sounds)
    for scenario in scenarios:
        if scenario.id in done:
            continue
        blank = Result(run, "", "", "", "", "", versions, model=model_id(settings.live["model"]))
        result = try_scenario(
            scenario,
            lambda each: perform(each, settings, builds, sound),
            lambda each: missing_part(each, builds),
            blank,
        )
        kept.add(settings.results, result)
        print(f"{result.state:7} {result.seconds:6.1f} s  {result.scenario}", flush=True)
    return _show(settings, run, names)


def _show(settings: Settings, run: str, names: Sequence[str] = ()) -> int:
    everything = kept.read(settings.results)
    latest: Mapping[str, Result] = {r.scenario: r for r in everything if r.run == run}
    listed = [latest[name] for name in names if name in latest] if names else list(latest.values())
    histories = {result.scenario: kept.history(everything, result.scenario) for result in listed}
    text = report(listed, histories, ZoneInfo(settings.time_zone))
    print("\n" + text)
    (settings.own / "report.txt").write_text(text, encoding="utf-8")
    return 1 if any(result.state in (BROKEN, SPOILT) for result in listed) else 0


def _report(settings: Settings) -> int:
    everything = kept.read(settings.results)
    if not everything:
        print(headline([]))
        return 0
    return _show(settings, everything[-1].run)


if __name__ == "__main__":
    sys.exit(main())
