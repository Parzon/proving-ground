"""The pretend phone: talks to the orchestrator exactly as the contract says an app must.

It gives every request a key and repeats it only when the service remembers keys; it waits with `after=VERSION`; it
plays every sound in order and reports the beginning and the end of each; it claims news before it reads them out.
It sends through a link that can be slow or lose things, and it does not know that.
"""

import http.client
import json
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

LIVE = ("hearing", "thinking", "working")
TRIES = 8
WAIT_SECONDS = 20
READ_SECONDS = 30.0


class PhoneError(Exception):
    """The phone gave up. str() says at which request."""


@dataclass(frozen=True)
class Reply:
    """One HTTP answer."""

    status: int
    body: bytes

    @property
    def json(self) -> dict[str, Any]:
        """The body as an object; {} when it is none."""
        try:
            value = json.loads(self.body)
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}


@dataclass
class Talk:
    """What came of one request. Times are in seconds since the end of speech."""

    turn: dict[str, Any] = field(default_factory=dict)
    sounds: list[tuple[str, str, bytes]] = field(default_factory=list)
    """Kind, text and WAV of each sound that was played."""

    first_sound: float | None = None
    first_answer: float | None = None
    ended: float = 0.0
    status: int = 0

    @property
    def spoken(self) -> str:
        """The texts of all sounds."""
        return " ".join(text for _, text, _ in self.sounds)


@dataclass
class Phone:
    """One device. `port` is where the service listens, `way` the port of the link that leads there."""

    port: int
    way: int
    name: str = "iphone"
    session: str = "phone"
    clock: Callable[[], float] = time.monotonic
    remembers_keys: bool | None = None
    repeated: int = 0

    # Requests

    def once(self, method: str, path: str, body: bytes = b"", kind: str = "application/json") -> Reply:
        """One request, not repeated. Raises OSError or http.client.HTTPException."""
        host = f"127.0.0.1:{self.port}"
        headers = {"Host": host}
        if method == "POST":
            headers |= {"Origin": f"http://{host}", "X-Orchestrator": "1", "Content-Type": kind}
        connection = http.client.HTTPConnection("127.0.0.1", self.way, timeout=READ_SECONDS)
        try:
            connection.request(method, path, body if method == "POST" else None, headers)
            answer = connection.getresponse()
            return Reply(answer.status, answer.read())
        finally:
            connection.close()

    def again(self, method: str, path: str, body: bytes = b"", kind: str = "application/json") -> Reply:
        """One request that may be sent as often as needed, because twice is the same as once."""
        why = ""
        for attempt in range(TRIES):
            try:
                return self.once(method, path, body, kind)
            except (OSError, http.client.HTTPException) as error:
                why = f"{type(error).__name__}: {error}"
                self.repeated += 1
                time.sleep(min(0.2 * 2**attempt, 3))
        raise PhoneError(f"{method} {path.split('?')[0]} did not get through: {why}")

    def _new(self, path: str, body: bytes, kind: str) -> Reply:
        """A request that starts something: with a key, repeated only when the service remembers keys."""
        if self.remembers_keys is None:
            self.remembers_keys = self.again("GET", "/health").json.get("remembers_keys") is True
        if not self.remembers_keys:
            try:
                return self.once("POST", path, body, kind)
            except (OSError, http.client.HTTPException) as error:
                raise PhoneError("the answer was lost, and the service cannot be asked again") from error
        mark = "&" if "?" in path else "?"
        return self.again("POST", f"{path}{mark}key={secrets.token_hex(16)}", body, kind)

    # What the owner does

    def hear(self, recording: bytes, spoke_seconds: float = 1.0) -> Reply:
        """Send a recording. The speech began `spoke_seconds` ago."""
        ago = round(spoke_seconds * 1000)
        path = f"/api/hear?session={self.session}&speak=1&device={self.name}&started_ms_ago={ago}"
        return self._new(path, recording, "audio/mp4")

    def say(self, text: str) -> Reply:
        """Send typed text."""
        body = {"text": text, "session": self.session, "speak": False}
        return self._new("/api/say", json.dumps(body).encode(), "application/json")

    def tap(self, turn_id: str, question: str, yes: bool) -> Reply:
        """Press yes or no."""
        body = json.dumps({"id": question, "yes": yes}).encode()
        return self.again("POST", f"/api/turns/{turn_id}/confirm", body)

    def stop(self, turn_id: str) -> Reply:
        """Press stop."""
        return self.again("POST", f"/api/turns/{turn_id}/stop", b"{}")

    # Following an answer

    def follow(
        self, turn_id: str, seconds: float, listens: bool = True, began: float | None = None, first: int = 0
    ) -> Talk:
        """Play the answer as it is made, until the turn ends or waits for the owner, for at most `seconds`.

        `listens`: False when the owner puts the phone away: nothing is played. `first`: how many sounds of the turn
        were played before.
        """
        began = self.clock() if began is None else began
        talk, version, played = Talk(), 0, first
        while self.clock() - began < seconds:
            left = seconds - (self.clock() - began)
            wait = max(0, min(WAIT_SECONDS, round(left)))
            reply = self.again("GET", f"/api/turns/{turn_id}?after={version}&wait={wait}")
            if reply.status != 200:
                talk.status = reply.status
                return talk
            talk.turn, talk.status = reply.json, reply.status
            version = int(talk.turn["version"])
            while listens and played < len(talk.turn["sounds"]):
                self._play(turn_id, talk, talk.turn["sounds"][played], began)
                played += 1
            if talk.turn["state"] not in LIVE and (talk.turn["sounds_complete"] or not listens):
                break
            if talk.turn["kind"] == "work" and not listens:
                break
        talk.ended = self.clock() - began
        return talk

    def _play(self, turn_id: str, talk: Talk, sound: dict[str, Any], began: float) -> None:
        reply = self.again("GET", f"/api/turns/{turn_id}/sounds/{sound['n']}")
        now = self.clock() - began
        talk.first_sound = talk.first_sound if talk.first_sound is not None else now
        if sound["kind"] != "progress" and talk.first_answer is None:
            talk.first_answer = now
        if reply.status != 200:
            raise PhoneError(f"sound {sound['n']} of turn {turn_id} was announced and answers {reply.status}")
        self.played(f"/api/turns/{turn_id}", sound["n"], "started")
        self.played(f"/api/turns/{turn_id}", sound["n"], "ended")
        talk.sounds.append((sound["kind"], sound["text"], reply.body))

    def played(self, path: str, number: int, event: str) -> Reply:
        """Report that a sound began or ended."""
        body = json.dumps({"n": number, "event": event, "device": self.name}).encode()
        return self.again("POST", f"{path}/played", body)

    # News

    def news(self, seconds: float) -> list[Talk]:
        """Read out what is new, waiting up to `seconds` for the first item. An item another device claimed is left."""
        items = self.again("GET", f"/api/news?after=0&wait={min(round(seconds), WAIT_SECONDS)}").json.get(
            "items", []
        )
        heard = []
        for item in items:
            if self.claim(item):
                turn_id = turn_of_news(item)
                heard.append(self.follow(turn_id, seconds))
        return heard

    def claim(self, item: dict[str, Any]) -> bool:
        """Say that this device is about to read a news item out. False when another one does."""
        body = json.dumps({"device": self.name}).encode()
        return self.again("POST", f"/api/news/{item['n']}/claim", body).status == 200

    def as_device(self, name: str, session: str = "") -> "Phone":
        """Another device on the same way."""
        return replace(self, name=name, session=session or self.session, repeated=0)


def turn_of_news(item: dict[str, Any]) -> str:
    """The id of the turn behind a news item."""
    turn = item.get("turn")
    found = turn.get("id") if isinstance(turn, dict) else turn
    if not isinstance(found, str) or not re.fullmatch(r"[0-9a-f-]{1,40}", found):
        raise PhoneError(f"a news item without a turn: {str(item)[:120]}")
    return found
