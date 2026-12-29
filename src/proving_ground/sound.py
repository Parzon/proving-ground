"""The pretend owner's mouth and ears: sentences as recordings with room noise, and what was said in an answer.

Both use the speech service of the house. A recording is made once and kept, so a repeated test says exactly the same.
"""

import difflib
import hashlib
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

VOICES = ("af_heart", "af_bella", "am_michael", "bf_emma", "bm_george")
NOISES = {"quiet": 0.0, "room": 0.012, "kitchen": 0.04}
"""How loud the pink noise behind the voice is; a voice is about 0.1. "television" puts another voice behind it."""

TELEVISION = (
    "And now the weather. Rain in the west, and in the evening some wind from the sea, with ten degrees."
)
SECONDS = 60.0


class SoundError(Exception):
    """No sound or no text. str() says why."""


@dataclass(frozen=True)
class Sound:
    """The speech service at `url`, ffmpeg, and the folder where recordings are kept."""

    url: str
    folder: Path

    def recording(self, text: str, voice: str = "af_heart", noise: str = "quiet") -> bytes:
        """`text` as the phone would send it: AAC in an MP4 file, with noise. Raises SoundError."""
        if voice not in VOICES or noise not in (*NOISES, "television"):
            raise SoundError(f"there is no voice {voice} or no noise {noise}")
        name = hashlib.sha256(json.dumps([text, voice, noise]).encode()).hexdigest()[:24]
        path = self.folder / f"{name}.m4a"
        if not path.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            behind = self.speak(TELEVISION, "bm_george" if voice != "bm_george" else "af_bella")
            self._mix(
                self.speak(text, voice),
                behind if noise == "television" else b"",
                NOISES.get(noise, 0.0),
                path,
            )
        return path.read_bytes()

    def silence(self, seconds: float = 1.5) -> bytes:
        """A recording in which nobody speaks, only the room."""
        path = self.folder / f"silence-{seconds:g}.m4a"
        if not path.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            noise = f"anoisesrc=color=pink:amplitude={NOISES['room']}:duration={seconds}:sample_rate=48000"
            _ffmpeg(["-f", "lavfi", "-i", noise], path)
        return path.read_bytes()

    def speak(self, text: str, voice: str) -> bytes:
        """`text` as WAV."""
        return self._post("/speak", json.dumps({"text": text, "voice": voice}).encode(), "application/json")

    def heard(self, sound: bytes) -> str:
        """The words in a recording."""
        return str(json.loads(self._post("/transcribe", sound, "application/octet-stream"))["text"])

    def _post(self, path: str, body: bytes, kind: str) -> bytes:
        request = urllib.request.Request(self.url + path, body, {"Content-Type": kind})  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=SECONDS) as answer:  # noqa: S310
                return bytes(answer.read())
        except urllib.error.HTTPError as error:
            raise SoundError(f"the speech service answered {error.code}: {error.read(200)!r}") from error
        except OSError as error:
            raise SoundError(f"the speech service does not answer: {error}") from error

    def _mix(self, voice: bytes, behind: bytes, noise: float, path: Path) -> None:
        with tempfile.TemporaryDirectory() as folder:
            front, back = Path(folder) / "front.wav", Path(folder) / "back.wav"
            front.write_bytes(voice)
            inputs = ["-i", str(front)]
            if behind:
                back.write_bytes(behind)
                inputs += ["-i", str(back)]
                second = "[1]volume=0.25[b]"
            else:
                inputs += [
                    "-f",
                    "lavfi",
                    "-i",
                    f"anoisesrc=color=pink:amplitude={noise or 0.0001}:sample_rate=48000",
                ]
                second = "[1]anull[b]"
            mix = f"[0]adelay=250:all=1,apad=pad_dur=0.3[a];{second};[a][b]amix=duration=first:normalize=0"
            _ffmpeg([*inputs, "-filter_complex", mix], path)


def _ffmpeg(arguments: list[str], path: Path) -> None:
    being_made = path.with_name(f".{path.name}.part.m4a")
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        *arguments,
        "-ac",
        "1",
        "-ar",
        "48000",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
    ]
    done = subprocess.run(
        [*command, str(being_made)], capture_output=True, text=True, timeout=60, check=False
    )
    if done.returncode:
        raise SoundError(f"ffmpeg: {done.stderr.strip()[-200:]}")
    being_made.rename(path)


_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
_NUMBERS = {word: number for number, word in enumerate(_SMALL.split())}
_NUMBERS |= {word: 10 * number for number, word in enumerate(_TENS.split(), start=2)}


def words_of(text: str) -> list[str]:
    """The words of `text` for a comparison: lower case, no punctuation, "one hundred and eight" as 108."""
    found = re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", ""))
    words: list[str] = []
    number: int | None = None
    for position, word in enumerate(found):
        follows = found[position + 1] if position + 1 < len(found) else ""
        if word in _NUMBERS and (
            number is None or number % 10 == 0 and _NUMBERS[word] < (number % 100 or 100)
        ):
            number = (number or 0) + _NUMBERS[word]
        elif word == "hundred" and number is not None:
            number *= 100
        elif not (
            word == "and" and number is not None and number % 100 == 0 and number and follows in _NUMBERS
        ):
            words += [str(number)] if number is not None else []
            number = _NUMBERS.get(word)
            words += [word] if number is None else []
    return words + ([str(number)] if number is not None else [])


def likeness(said: str, heard: str) -> float:
    """1.0 when the same words were heard as were said, 0.0 when none was. Compares letters, because a recogniser
    writes names in its own way."""
    return difflib.SequenceMatcher(
        None, "".join(words_of(said)), "".join(words_of(heard)), autojunk=False
    ).ratio()
