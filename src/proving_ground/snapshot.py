"""The program of a project exactly as it was committed, in a folder of its own.

The builders change their folders all day. A test runs on a commit, copied out with `git archive`, so that a result can
be repeated and nothing in the project's own folder is touched.
"""

import io
import os
import subprocess
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path


READY = ".ready"


class SnapshotError(Exception):
    """The commit cannot be copied out or its packages cannot be installed. str() says why."""


@dataclass(frozen=True)
class Build:
    """One project at one commit. `python` runs it with its packages."""

    project: str
    commit: str
    folder: Path

    @property
    def source(self) -> Path:
        """What belongs on PYTHONPATH."""
        return self.folder / "src"

    @property
    def python(self) -> str:
        """The interpreter that has the packages of this project."""
        own = self.folder / ".venv" / "bin" / "python"
        return str(own) if own.exists() else "/usr/bin/python3"


def find_commit(repository: Path, ref: str) -> str:
    """The short id of the commit that `ref` names. Raises SnapshotError."""
    return _run(["git", "-C", str(repository), "rev-parse", "--short=10", f"{ref}^{{commit}}"]).strip()


def has_program(repository: Path, commit: str) -> bool:
    """Whether there is more than the template of a new project at this commit."""
    names = _run(["git", "-C", str(repository), "ls-tree", "-r", "--name-only", commit, "src"]).split()
    return len([name for name in names if name.endswith(".py")]) > 2


def take(repository: Path, commit: str, builds: Path) -> Build:
    """The copy of `commit`, made once. One that was cut off is finished: only the last step puts READY into it."""
    build = Build(repository.name, commit, builds / repository.name / commit)
    ready = build.folder / READY
    if ready.exists():
        return build
    if not build.folder.is_dir():
        _copy_out(repository, commit, build.folder)
    if needs_packages(build.folder / "pyproject.toml"):
        # after the rename, because an environment holds its own path
        _run(["uv", "sync", "--quiet", "--frozen", "--no-dev", "--all-extras"], build.folder)
    ready.touch()
    return build


def _copy_out(repository: Path, commit: str, folder: Path) -> None:
    folder.parent.mkdir(parents=True, exist_ok=True)
    being_made = Path(tempfile.mkdtemp(prefix=f".{commit}-", dir=folder.parent))
    packed = subprocess.run(
        ["git", "-C", str(repository), "archive", commit], capture_output=True, timeout=60, check=False
    )
    if packed.returncode:
        raise SnapshotError(f"{repository.name}: {packed.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as archive:
        archive.extractall(being_made, filter="data")
    being_made.rename(folder)


def needs_packages(project_file: Path) -> bool:
    """Whether the project uses more than Python itself."""
    try:
        project = tomllib.loads(project_file.read_text(encoding="utf-8")).get("project", {})
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return bool(project.get("dependencies") or project.get("optional-dependencies"))


def _run(command: list[str], folder: Path | None = None) -> str:
    environment = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    done = subprocess.run(
        command, cwd=folder, env=environment, capture_output=True, text=True, timeout=600, check=False
    )
    if done.returncode:
        raise SnapshotError(f"{' '.join(command[:4])}: {done.stderr.strip()[-300:]}")
    return done.stdout
