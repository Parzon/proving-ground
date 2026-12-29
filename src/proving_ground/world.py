"""An invented house for one test: files such as the owner has, with invented content, and questions about them.

`build` writes them. `Count` answers "how many ideas speak of a lamp?" from what is really on disk; it is the only
judge of what happened, never what a program says about itself.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

BRIEFING = (
    ("Lamps that listen to the weather", "A small lamp turns blue when rain is near. It costs four dollars."),
    ("A tutor for one language", "One small model teaches Welsh grammar with short questions."),
    ("The price of memory falls", "Sixty-four gigabytes cost a third less than in spring."),
    ("Bees and radio masts", "Forty hives were watched for a year, and nothing happened to the bees."),
)
TASKS = ("Water the tomatoes on the balcony", "Pay the piano teacher", "Call the timber yard")
PROJECTS = (
    (1, "Night Shift", "running", "build", "A queue of coding tasks for the night."),
    (2, "Jarvis", "not-started", "build", "A room that listens for its name."),
    (11, "Second Brain", "started", "build", "Questions to your own notes."),
    (12, "Sky Station", "not-started", "small-version", "Pictures from weather satellites."),
    (14, "Robot Arm", "dropped", "dropped", "An arm that sorts screws."),
)
NOTES = {
    "timber.md": "# Timber yard\n\nAgreed with Pilar from the timber yard: 12 oak boards for 340 euros, on 9 January.\n",
    "ladder.md": "# Ladder\n\nThe long ladder is with Emil, my brother. He brings it back in March.\n",
    "dentist.md": "# Dentist\n\nThe crown costs 610 euros. The next visit is on 14 January at half past ten.\n",
}
QUEUES = {"garden": (3, 5), "kitchen": (2, 2)}
"""Name: tasks done, tasks in all."""


@dataclass(frozen=True)
class World:
    """Where everything of one test is. `root` is the only folder that the programs may write to."""

    root: Path

    def __getattr__(self, name: str) -> Path:
        places = {
            "home": "home",
            "projects": "projects",
            "ideas": "projects/ideas",
            "todo": "projects/YOUR-TODO.md",
            "briefings": "briefings",
            "queues": "home/local-ai/queues",
            "notes": "home/home-inbox/notes",
            "reading_list": "home/home-inbox/reading-list.jsonl",
            "inbox": "home/.local/share/home-inbox",
            "voice": "voice",
            "turns": "voice/turns",
            "facts": "voice/facts.md",
            "recordings": "voice/recordings",
            "recorder": "home/.local/share/flight-recorder/recorder.sqlite3",
            "actions": "actions.jsonl",
            "settings": "settings",
            "logs": "logs",
            "bin": "home/.local/bin",
            "tmp": "tmp",
        }
        if name not in places:
            raise AttributeError(name)
        return self.root / places[name]


def build(root: Path, now: datetime) -> World:
    """Write the house into the empty folder `root`. `now` is the owner's local time."""
    world = World(root)
    for name in ("ideas", "briefings", "queues", "notes", "voice", "settings", "logs", "bin", "tmp"):
        getattr(world, name).mkdir(parents=True)
    (root / "web").mkdir()
    (world.home / "local-ai/run").mkdir()
    (world.home / ".claude/projects").mkdir(parents=True)
    _write_json(world.projects / "projects.json", [_project(*each) for each in PROJECTS])
    world.todo.write_text("# Your list\n\n" + "".join(f"- [ ] **{task}.** Soon.\n" for task in TASKS))
    _write_ideas(world.ideas, now)
    _write_briefing(world.briefings, now)
    for name, (done, total) in QUEUES.items():
        _write_queue(world.queues / name, done, total, now)
    for name, text in NOTES.items():
        (world.notes / name).write_text(text)
    return world


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=1))


def _project(number: int, title: str, status: str, verdict: str, pitch: str) -> dict[str, Any]:
    ratings = {"feasibility": 4, "daily_use": 4, "cool": 4, "gpu_use": 1, "difficulty": 2}
    costs = {"cost_usd_to_start": 0, "cost_usd_full": 40}
    links: dict[str, Any] = {"needs": [], "works_with": [], "checks_before_acting": [], "repo": None}
    more = {"phase1_needs_purchase": False, "last_full_review": "2026-12-01", "pitch": pitch}
    folder = "3-start-today-no-purchase"
    where = {"folder": folder, "file": f"{folder}/{number:02}.md"}
    head = {"id": number, "title": title, "status": status, "verdict": verdict}
    return {**head, **ratings, **costs, **links, **more, **where}


def _write_ideas(folder: Path, now: datetime) -> None:
    yesterday = now - timedelta(days=1)
    for number, text in enumerate(("A mirror that shows the calendar", "A quieter fan for the rack")):
        name = f"{yesterday:%Y%m%d}-08000{number}-0000000{number}"
        head = f"---\nid: {name}\nstatus: open\ncreated: {yesterday:%Y-%m-%d}T08:00:0{number}Z\n---\n\n"
        (folder / f"{name}.md").write_text(head + text)


def _write_briefing(folder: Path, now: datetime) -> None:
    items = [
        {"title": title, "url": f"https://site.example/{number}", "source": "blogs", "summary": summary}
        | {"reason": "You asked for it.", "score": 5.0 - number}
        for number, (title, summary) in enumerate(BRIEFING)
    ]
    (folder / f"{now:%Y-%m-%d}").mkdir()
    _write_json(folder / f"{now:%Y-%m-%d}" / "meta.json", {"date": f"{now:%Y-%m-%d}", "items": items})


def _write_queue(folder: Path, done: int, total: int, now: datetime) -> None:
    folder.mkdir()
    _write_json(folder / "tasks.json", [{"id": f"T{n}", "title": f"step {n}"} for n in range(1, total + 1)])
    _write_json(folder / "config.json", {})
    lines = []
    for number in range(1, done + 1):
        at = now - timedelta(hours=2) + timedelta(minutes=number)
        for event in ("start", "ok"):
            lines.append(
                json.dumps({"t": f"{at:%Y-%m-%d %H:%M:%S}", "ev": event, "task": f"T{number}", "n": 1})
            )
    (folder / "journal.jsonl").write_text("\n".join(lines) + "\n")


# What is there now


def _files(folder: Path, pattern: str) -> list[str]:
    found = sorted(folder.rglob(pattern)) if folder.is_dir() else []
    return [path.read_text(encoding="utf-8", errors="replace") for path in found]


def _lines(path: Path, begins: str = "") -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    return [line for line in text.splitlines() if line.strip() and line.startswith(begins)]


def _turns(world: World) -> list[str]:
    return _files(world.turns, "*.json")


def _items(world: World, state: str) -> list[str]:
    return [text for text in _files(world.inbox, "*.json") if re.search(rf'"state":\s*"{state}"', text)]


THINGS: dict[str, Callable[[World], list[str]]] = {
    "ideas": lambda world: _files(world.ideas, "*.md"),
    "facts": lambda world: _lines(world.facts, "- "),
    "notes": lambda world: _files(world.notes, "*.md"),
    "reading list": lambda world: _lines(world.reading_list),
    "actions begun": lambda world: [line for line in _lines(world.actions) if '"begun"' in line],
    "actions done": lambda world: [line for line in _lines(world.actions) if '"done"' in line],
    "turns": _turns,
    "recordings": lambda world: _files(world.recordings, "*"),
    "stopped queues": lambda world: [path.parent.name for path in world.queues.glob("*/STOP")],
    "inbox done": lambda world: _items(world, "done"),
    "inbox waiting": lambda world: _items(world, "waiting"),
    "inbox parked": lambda world: _items(world, "parked"),
}
"""What can be counted, by the name that scenarios use."""


def count(world: World, thing: str, words: str = "") -> int:
    """How many of `thing` hold every word of `words`, without regard to capitals. Raises KeyError."""
    wanted = words.lower().split()
    return sum(all(word in text.lower() for word in wanted) for text in THINGS[thing](world))
