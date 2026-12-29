"""One test's own house: invented files, and the real programs running on them, with links between that can be broken.

Every program runs behind the fence. It can write only into the folder of this test, and can reach only the other
programs of this test, the speech service (through a link) and the language model (through a link that lets one request
through at a time).
"""

import os
import re
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from proving_ground.link import Link, free_port
from proving_ground.programs import Fence, Program, ProgramError
from proving_ground.settings import Settings
from proving_ground.snapshot import Build
from proving_ground.world import World, build

SERVICES = {
    "voice": "orchestrator",
    "bridge": "home-inbox",
    "cockpit": "flight-deck",
    "recorder": "flight-recorder",
    "speech": "cpu-voice",
}
"""What scenarios call a service, and the project it belongs to; those that others need stand last and start first.
Without a "speech" of its own a house uses the live speech service, which keeps nothing."""

OWN_SOURCE = Path(__file__).resolve().parent.parent
QUIET = {
    "CUDA_VISIBLE_DEVICES": "",
    "OMP_NUM_THREADS": "2",
    "PYTHONDONTWRITEBYTECODE": "1",
    "LANG": "C.UTF-8",
}


@dataclass(frozen=True)
class Order:
    """What a scenario needs. `clock` is the time at which its programs believe to start, "" for the real one;
    `clock_zone` the zone in which it is meant, "" for the owner's."""

    services: tuple[str, ...]
    clock: str = ""
    clock_zone: str = ""


class Lab:
    """Use it as `with Lab(...) as lab`. At the end everything is ended; the folder is left for whoever looks."""

    def __init__(self, settings: Settings, builds: Mapping[str, Build], order: Order) -> None:
        self.settings = settings
        self.builds = builds
        self.zone = ZoneInfo(settings.time_zone)
        self.shift = clock_shift(datetime.now(ZoneInfo(order.clock_zone or settings.time_zone)), order.clock)
        self.world: World = build(Path(tempfile.mkdtemp(prefix="proving-ground-")), self.now())
        self.ports = {name: free_port() for name in ("voice", "bridge", "cockpit", "speech")}
        speech = self.ports["speech"] if "speech" in order.services else settings.speech_port
        self.links = {"model": Link(settings.model_port, most_posts=1), "speech": Link(speech)}
        self.links["phone"] = Link(self.ports["voice"])
        self._ears = [] if "speech" in order.services else [settings.speech_port]
        """The command cpu-voice asks the live service on its fixed port. In a house with a speech service of its own
        it may not, and so it uses the models itself, which is slower."""
        self.token = ""
        self.programs: dict[str, Program] = {}
        self._write_commands()
        for name in SERVICES:
            if name in order.services:
                self.programs[name] = getattr(self, f"_{name}")()

    def now(self) -> datetime:
        """The local time in this house."""
        return datetime.now(self.zone) + self.shift

    def __enter__(self) -> "Lab":
        try:
            for program in reversed(self.programs.values()):  # the voice asks the others, so it comes last
                program.start()
        except ProgramError:
            self.close()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """End all programs and links."""
        for program in self.programs.values():
            program.kill()
        for link in self.links.values():
            link.close()

    # The programs

    def _environment(self, build: Build, **more: str) -> dict[str, str]:
        path = f"{Path(build.python).parent}:{self.world.bin}:/usr/bin:/bin"
        nowhere = {"XDG_RUNTIME_DIR": str(self.world.tmp), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nowhere"}
        base = {
            "HOME": str(self.world.home),
            "TMPDIR": str(self.world.tmp),
            "PATH": path,
            "TZ": self.settings.time_zone,
        }
        own = {"PYTHONPATH": f"{build.source}:{OWN_SOURCE}", "PROVING_ACTIONS": str(self.world.actions)}
        return {**QUIET, **base, **nowhere, **own, **self._clock(), **more}

    def _clock(self) -> dict[str, str]:
        if not self.shift:
            return {}
        seconds = f"{self.shift.total_seconds():+.0f}s"
        return {
            "LD_PRELOAD": str(self.settings.fake_clock),
            "FAKETIME": seconds,
            "FAKETIME_DONT_FAKE_MONOTONIC": "1",
        }

    def _fence(self, connect: Sequence[int] = (), listen: Sequence[int] = ()) -> Fence:
        read = (
            *(each.folder for each in self.builds.values()),  # they call each other's commands
            OWN_SOURCE,
            self.settings.fake_clock,
            self.settings.models,
            *self.settings.interpreters,
        )
        return Fence(read, (self.world.root,), tuple(connect), tuple(listen))

    def _program(
        self, name: str, arguments: Sequence[str], connect: Sequence[int], path: str = ""
    ) -> Program:
        build = self.builds[SERVICES[name]]
        port = self.ports.get(name)
        module = SERVICES[name].replace("-", "_")
        return Program(
            name=name,
            command=[build.python, "-m", module, *arguments],
            environment=self._environment(build),
            fence=self._fence(connect, (port,) if port else ()),
            log=self.world.logs / f"{name}.log",
            health=f"http://127.0.0.1:{port}{path}" if port else "",
        )

    def _voice(self) -> Program:
        world, build = self.world, self.builds["orchestrator"]
        entries = (build.folder / "agents.toml").read_text(encoding="utf-8")
        ours = (Path(__file__).parent / "stand_ins.toml").read_text(encoding="utf-8")
        (world.settings / "agents.toml").write_text(with_stand_ins(entries, ours))
        lines = {
            "port": self.ports["voice"],
            "time_zone": self.settings.time_zone,
            "model_url": self._url("model"),
            "speech_url": self._url("speech"),
            "agents": world.settings / "agents.toml",
            "web": world.root / "web",
            "data": world.voice,
            "meaning": self.settings.models / "embeddings/bge-small-en-v1.5",
        }
        path = _write_toml(world.settings / "voice.toml", {"": lines})
        reach = [self.links["model"].port, self.links["speech"].port, self.ports["cockpit"]]
        program = self._program("voice", ["serve", "--config", str(path)], reach, "/health")
        places = {
            "ORCHESTRATOR_PROJECTS": str(world.projects),
            "ORCHESTRATOR_BRIEFINGS": str(world.briefings),
            "ORCHESTRATOR_STATE": f"http://127.0.0.1:{self.ports['cockpit']}/api/state",
        }
        program.environment = {**program.environment, **places}
        return program

    def _bridge(self) -> Program:
        world = self.world
        paths = {"ideas": world.ideas, "briefings": world.briefings, "queues": world.queues}
        tables: dict[str, dict[str, object]] = {
            "server": {
                "port": self.ports["bridge"],
                "time_zone": self.settings.time_zone,
                "model_url": self._url("model"),
            },
            "paths": dict(paths),
            "speech": {"transcribe": [str(world.bin / "cpu-voice"), "transcribe"]},
        }
        path = world.settings / "bridge.toml"
        _write_toml(
            path,
            tables,
            '[[rule]]\nword = "idea"\nto = "ideas"\n[[rule]]\nword = "read"\nto = "reading-list"\n[[rule]]\nkind = "link"\nto = "reading-list"\n',
        )
        reach = [self.links["model"].port, *self._ears]
        program = self._program("bridge", ["serve", "--config", str(path)], reach, "/health")
        self.token = self._new_token(program, path)
        return program

    def _new_token(self, program: Program, config: Path) -> str:
        done = subprocess.run(
            [*program.command[:3], "new-token", "--config", str(config)],
            env=dict(program.environment),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        found = re.findall(r"\b[A-Za-z0-9_-]{32,}\b", done.stdout)
        if done.returncode or not found:
            raise ProgramError(f"the bridge made no token: {done.stderr.strip()[-200:]}")
        return str(found[0])

    def _cockpit(self) -> Program:
        world = self.world
        tables: dict[str, dict[str, object]] = {
            "deck": {
                "port": self.ports["cockpit"],
                "time_zone": self.settings.time_zone,
                "model_url": self._url("model"),
            },
            "paths": {
                "panel": self.builds["flight-deck"].folder / "web",
                "ideas": world.ideas,
                "projects": world.projects / "projects.json",
                "briefings": world.briefings,
                "queues": world.queues,
            },
            "agents": {"recorder": [str(world.bin / "recorder")]},
        }
        switch = '[[switch]]\nid = "model"\nunit = "llm.service"\ntitle = "Model"\npurpose = "Answers."\ngroup = "Model"\n'
        path = _write_toml(world.settings / "cockpit.toml", tables, switch)
        reach = [self.links["model"].port]
        return self._program("cockpit", ["serve", "--config", str(path)], reach, "/api/state")

    def _recorder(self) -> Program:
        zone = ["--zone", self.settings.time_zone]
        return self._program("recorder", [*zone, "watch", "--queues", str(self.world.queues)], ())

    def _speech(self) -> Program:
        program = self._program("speech", ["serve", "--port", str(self.ports["speech"])], (), "/health")
        program.command = ["taskset", "-c", "0-3", *program.command]
        program.environment = {**program.environment, "CPU_VOICE_MODELS": f"{self.settings.models}/cpu-voice"}
        return program

    # Commands that the programs call by name

    def _write_commands(self) -> None:
        """Put `recorder`, `nightshift` and `cpu-voice` where the programs look for them: the real ones, on this house."""
        recorder = self.builds.get("flight-recorder")
        if recorder:
            words = f"PYTHONPATH={recorder.source} exec /usr/bin/python3 -m flight_recorder --zone {self.settings.time_zone}"
            self._command("recorder", words)
        self._command("nightshift", f"exec /usr/bin/python3 {self.settings.nightshift}")
        speech = self.builds.get("cpu-voice")
        if speech:
            words = f"CPU_VOICE_MODELS={self.settings.models}/cpu-voice exec {speech.python} -m cpu_voice"
            self._command("cpu-voice", words)

    def _command(self, name: str, words: str) -> None:
        path = self.world.bin / name
        path.write_text(f'#!/bin/sh\n{words} "$@"\n')
        path.chmod(0o755)

    def run(self, command: Sequence[str], build: Build) -> "subprocess.Popen[bytes]":
        """Start a command of this house, such as `recorder run`, behind the fence. The caller waits or kills."""
        environment = {**self._environment(build), "PYTHONPATH": str(OWN_SOURCE)}
        with (self.world.logs / "commands.log").open("ab") as log:
            return subprocess.Popen(
                self._fence().command(command),
                env=environment,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )

    def _url(self, link: str) -> str:
        return f"http://127.0.0.1:{self.links[link].port}"


def clock_shift(now: datetime, clock: str) -> timedelta:
    """How far the clock of the programs is ahead, so that it shows `clock` ("23:59:40") now. Whole seconds."""
    if not clock:
        return timedelta(0)
    hour, minute, second = (int(part) for part in clock.split(":"))
    wanted = now.replace(hour=hour, minute=minute, second=second, microsecond=0)
    ahead = wanted - now.replace(microsecond=0)
    return ahead if ahead > timedelta(0) else ahead + timedelta(days=1)


def with_stand_ins(entries: str, ours: str) -> str:
    """The orchestrator's registry with our agents, before its closing [self] table when there is one."""
    head, mark, tail = entries.partition("\n[self]")
    return f"{head}\n\n{ours}\n{mark}{tail}"


def _write_toml(path: Path, tables: Mapping[str, Mapping[str, object]], more: str = "") -> Path:
    lines: list[str] = []
    for table, values in tables.items():
        lines += [f"[{table}]"] if table else []
        lines += [f"{name} = {_toml(value)}" for name, value in values.items()]
    path.write_text("\n".join(lines) + "\n" + more)
    return path


def _toml(value: object) -> str:
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml(each) for each in value) + "]"
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def left_open(root: Path) -> int:
    """How many processes still run whose folder is this test's: there should be none after `close`."""
    found = 0
    for process in Path("/proc").iterdir():
        if process.name.isdigit():
            try:
                found += os.readlink(process / "cwd").startswith(str(root))
            except OSError:
                continue
    return found
