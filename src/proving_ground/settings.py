"""Where the projects, the live services and this program's own folder are.

Every value has a default for the machine this was made on, and can be changed in `settings.toml` in this program's
own folder. That folder is ~/local-ai/private/proving-ground, or $PROVING_GROUND.
"""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any


class SettingsError(ValueError):
    """The settings cannot be used. str() says why."""


@dataclass(frozen=True)
class Settings:
    """All settings. `refs` says which commit of a project is tested when it is not "main"."""

    own: Path
    projects: Path = Path("~/projects")
    models: Path = Path("~/local-ai/models-cpu")
    fake_clock: Path = Path(
        "~/local-ai/models-cpu/tools/faketime/x/usr/lib/x86_64-linux-gnu/faketime/libfaketimeMT.so.1"
    )
    nightshift: Path = Path("/opt/local-ai/nightshift/nightshift.py")
    speech_program: tuple[Path, ...] = (Path("~/apps/cpu-voice/current"), Path("~/apps/cpu-voice/releases"))
    interpreters: tuple[Path, ...] = (Path("~/.local/share/uv/python"),)
    time_zone: str = "Asia/Kolkata"
    model_port: int = 9931
    speech_port: int = 9961
    live: Mapping[str, str] = field(
        default_factory=lambda: {
            "voice": "http://127.0.0.1:9960",
            "speech": "http://127.0.0.1:9961",
            "bridge": "http://127.0.0.1:9950",
            "cockpit": "http://127.0.0.1:9940",
            "model": "http://127.0.0.1:9931",
        }
    )
    refs: Mapping[str, str] = field(default_factory=dict)

    @property
    def builds(self) -> Path:
        """Copies of the projects, one for each commit that was tested."""
        return self.own / "builds"

    @property
    def results(self) -> Path:
        """One line for each scenario that was run."""
        return self.own / "results.jsonl"

    @property
    def sounds(self) -> Path:
        """What the pretend owner says, made once."""
        return self.own / "sounds"


def load_settings(environment: Mapping[str, str]) -> Settings:
    """The settings of this machine. Raises SettingsError."""
    own = Path(environment.get("PROVING_GROUND") or "~/local-ai/private/proving-ground").expanduser()
    path = own / "settings.toml"
    try:
        given = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise SettingsError(f"{path}: {error}") from error
    known = {each.name for each in fields(Settings)} - {"own"}
    if unknown := sorted(set(given) - known):
        raise SettingsError(f"{path}: unknown setting: {', '.join(unknown)}")
    return _whole(Settings(own=own, **{name: _typed(name, value) for name, value in given.items()}))


def _typed(name: str, value: Any) -> Any:
    default = next(each.default for each in fields(Settings) if each.name == name)
    if isinstance(default, Path):
        return Path(str(value))
    if isinstance(default, tuple):
        return tuple(Path(str(each)) for each in value)
    return value


def _whole(settings: Settings) -> Settings:
    """`settings` with "~" written out."""
    values = {each.name: getattr(settings, each.name) for each in fields(Settings)}
    for name, value in values.items():
        if isinstance(value, Path):
            values[name] = Path(os.path.expanduser(value))  # noqa: PTH111
        elif isinstance(value, tuple):
            values[name] = tuple(each.expanduser() for each in value)
    return Settings(**values)
