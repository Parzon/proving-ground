"""Do the steps of a scenario, one after the other, as the owner would, and note what is wrong.

A `Stage` has one method for each word of `scenario.VERBS`. Each returns sentences about what is wrong, none when all
is as expected.
"""

import json
import os
import re
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from proving_ground.devices import DeviceSteps
from proving_ground.judging import judge_talk, judge_text
from proving_ground.lab import Lab
from proving_ground.phone import Phone, PhoneError, Reply, Talk, turn_of_news
from proving_ground.scenario import Scenario, Step
from proving_ground.sound import VOICES, Sound, SoundError
from proving_ground.world import count

LONGEST_ANSWER = 60.0
SETTLE_SECONDS = 1.0
"""How long a count must stay as it is before "only once" is believed."""

BRIDGE_SECONDS = 30.0


def patience() -> float:
    """1.0 on a quiet machine; 2.0 when twice as many programs want to run as there are processors."""
    return max(1.0, os.getloadavg()[0] / (os.cpu_count() or 1))


class Stage(DeviceSteps):
    """One run of one scenario. Steps that happen "together" run in threads."""

    def __init__(self, lab: Lab, sound: Sound, scenario: Scenario) -> None:
        self.lab = lab
        self.sound = sound
        self.scenario = scenario
        self.talks: list[Talk] = []
        self.meant_to_end: set[str] = set()
        """Services that the scenario itself has killed."""

        self.phone = Phone(lab.ports["voice"], lab.links["phone"].port)
        self._last: dict[str, Talk] = {}
        self._lock = threading.Lock()

    def do(self, step: Step) -> list[str]:
        """Carry out one step."""
        act: Callable[[Any, dict[str, Any]], list[str]] = getattr(self, f"_{step.verb}")
        return act(step.value, dict(step.options))

    def _together(self, steps: tuple[Step, ...], _: dict[str, Any]) -> list[str]:
        found: list[list[str]] = [[] for _ in steps]

        def one(number: int, step: Step) -> None:
            try:
                found[number] = self.do(step)
            except Exception as error:  # noqa: BLE001  a thread must hand its error over
                found[number] = [f"{step}: {type(error).__name__}: {error}"]

        threads = [threading.Thread(target=one, args=each) for each in enumerate(steps)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return [problem for problems in found for problem in problems]

    def _then(self, steps: tuple[Step, ...], _: dict[str, Any]) -> list[str]:
        """One after the other, for a second story beside the first one. The first problem ends it."""
        for step in steps:
            if problems := self.do(step):
                return [f"{step}: {problem}" for problem in problems]
        return []

    # To the voice

    def _who(self, options: dict[str, Any]) -> Phone:
        name = options.get("device", "iphone")
        return self.phone.as_device(name, options.get("session", "phone"))

    def _say(self, text: str, options: dict[str, Any]) -> list[str]:
        voice, noise = options.get("voice", "af_heart"), options.get("noise", "room")
        recording = self.sound.recording(text, voice, noise)
        phone = self._who(options)
        began = time.monotonic()
        reply = phone.hear(recording, options.get("spoke_ago", 0.0))
        return self._answered(phone, reply, began, {"heard": text, **options})

    def _silence(self, _: Any, options: dict[str, Any]) -> list[str]:
        phone = self._who(options)
        began = time.monotonic()
        return self._answered(phone, phone.hear(self.sound.silence()), began, options)

    def _type(self, text: str, options: dict[str, Any]) -> list[str]:
        phone = self._who(options)
        began = time.monotonic()
        return self._answered(phone, phone.say(text), began, options)

    def _answered(self, phone: Phone, reply: Reply, began: float, options: dict[str, Any]) -> list[str]:
        if reply.status not in (200, 201):
            return [f"the voice refused with {reply.status}: {reply.json.get('error')}"]
        if options.get("follow", True):
            return self._follow(phone, reply.json["id"], began, options)
        self._keep(phone.name, Talk(turn=reply.json, status=reply.status))
        return []

    def _follow(
        self, phone: Phone, turn_id: str, began: float, options: dict[str, Any], first: int = 0
    ) -> list[str]:
        longest = max(LONGEST_ANSWER, float(options.get("within", 0)) + 5)
        talk = phone.follow(turn_id, longest, options.get("listens", True), began, first)
        self._keep(phone.name, talk)
        if options.get("listens", True) is False:
            options.pop("heard", None)
        return judge_talk(talk, options, patience())

    def _keep(self, device: str, talk: Talk) -> None:
        with self._lock:
            self.talks.append(talk)
            self._last[device] = talk

    def _look(self, _: Any, options: dict[str, Any]) -> list[str]:
        """Follow the last turn of this device (again) from its beginning."""
        phone = self._who(options)
        return self._follow(phone, self._last[phone.name].turn["id"], time.monotonic(), options)

    def _press(self, button: str, options: dict[str, Any]) -> list[str]:
        """Press a button for the last turn of this device, `times` times at once."""
        phone = self._who(options)
        turn = self._last[phone.name].turn
        question = (turn.get("confirm") or {}).get("id", "")
        if button != "stop" and not question:
            return ["there is no question that could be answered"]
        began, replies = time.monotonic(), []

        def one() -> None:
            press = (
                phone.stop if button == "stop" else lambda each: phone.tap(each, question, button == "yes")
            )
            replies.append(press(turn["id"]))

        threads = [threading.Thread(target=one) for _ in range(options.get("times", 1))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        wanted = options.get("status", 200)
        wrong = [
            f"{button} was answered with {r.status} {r.body[:120]!r}" for r in replies if r.status != wanted
        ]
        if wrong or wanted != 200 or not options.get("follow", True):
            return wrong
        return self._follow(phone, turn["id"], began, options, first=len(turn["sounds"]))

    def _news(self, seconds: float, options: dict[str, Any]) -> list[str]:
        """Read out all news, waiting `seconds` for it. `together_with`: a second device tries at the same moment."""
        devices = [self._who(options)]
        if options.get("abandon"):
            found = self._waiting_news(devices[0], seconds)
            claimed = [devices[0].claim(item) for item in found]
            return [] if any(claimed) else [f"nothing could be claimed, news: {len(found)}"]
        if other := options.get("together_with"):
            devices.append(self.phone.as_device(other))
        heard: list[Talk] = []
        if len(devices) == 1:
            end = time.monotonic() + float(seconds)
            while not heard and (left := end - time.monotonic()) > 0:
                heard = devices[0].news(left)
        else:
            items = (
                devices[0]
                .again("GET", f"/api/news?after=0&wait={min(int(seconds), 20)}")
                .json.get("items", [])
            )
            heard = [talk for item in items for talk in self._race(devices, item)]
        for talk in heard:
            self._keep(devices[0].name, talk)
        wrong = judge_text(" ".join(talk.spoken for talk in heard), options)
        if "items" in options and len(heard) != options["items"]:
            wrong.append(
                f"expected {options['items']} news, read out were {len(heard)}: {[t.spoken[:80] for t in heard]}"
            )
        return wrong

    def _waiting_news(self, phone: Phone, seconds: float) -> list[dict[str, Any]]:
        reply = phone.again("GET", f"/api/news?after=0&wait={min(int(seconds), 20)}")
        return list(reply.json.get("items", []))

    def _race(self, devices: list[Phone], item: dict[str, Any]) -> list[Talk]:
        """All devices claim the same item at once; whoever gets it reads it out."""
        won: list[Phone] = []

        def claim(phone: Phone) -> None:
            if phone.claim(item):
                won.append(phone)

        threads = [threading.Thread(target=claim, args=(phone,)) for phone in devices]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return [phone.follow(turn_of_news(item), LONGEST_ANSWER) for phone in won]

    def _choices(self, pairs: list[list[str]], options: dict[str, Any]) -> list[str]:
        """Pairs of a typed sentence and the agents that must be asked, joined by "+", "" for none. All are tried."""
        wrong = []
        for number, (said, wanted) in enumerate(pairs):
            phone = self.phone.as_device("tablet", f"choice-{number}")
            talk = phone.follow(phone.say(said).json["id"], LONGEST_ANSWER, listens=False)
            turns = [talk.turn, *(job for job in self._jobs_now() if job["session"] == phone.session)]
            asked = {step["agent"] for turn in turns for step in turn["steps"]} - {"voice"}
            if asked != set(filter(None, wanted.split("+"))):
                wrong.append(
                    f"{said!r} went to {'+'.join(sorted(asked)) or 'nobody'}, not {wanted or 'nobody'}"
                )
        right = len(pairs) - len(wrong)
        if right >= options.get("at_least", len(pairs)):
            return []
        return [f"{right} of {len(pairs)} sentences went to the right agent: " + "; ".join(wrong)]

    def _jobs_now(self) -> list[dict[str, Any]]:
        return list(self.phone.again("GET", "/api/jobs").json.get("jobs", []))

    def _door(self, text: str, options: dict[str, Any]) -> list[str]:
        """Ask through the second door, the one that programs such as Home Assistant know."""
        body = json.dumps({"model": "voice", "messages": [{"role": "user", "content": text}]}).encode()
        headers = {"Content-Type": "application/json"} | (
            {"Origin": options["origin"]} if "origin" in options else {}
        )
        began = time.monotonic()
        reply = _request(
            f"http://127.0.0.1:{self.lab.ports['voice']}/v1/chat/completions", body, headers, LONGEST_ANSWER
        )
        if reply.status != options.get("status", 200):
            return [f"the second door answered {reply.status} {reply.body[:200]!r}"]
        if reply.status != 200:
            return []
        wrong = judge_text(str(reply.json["choices"][0]["message"]["content"]), options)
        if (took := time.monotonic() - began) > options.get("within", LONGEST_ANSWER) * patience():
            wrong.append(f"it took {took:.1f} s, allowed are {options['within']} s")
        return wrong

    # To the Apple Bridge

    def _note(self, text: str, options: dict[str, Any]) -> list[str]:
        voice, noise = options.get("voice", "af_heart"), options.get("noise", "room")
        return self._give(
            "/in/audio?name=note.m4a", self.sound.recording(text, voice, noise), "audio/mp4", options
        )

    def _notes(self, text: str, _: dict[str, Any]) -> list[str]:
        """The same sentence as ten voice notes: every voice, in a quiet place and in a room."""
        each = [(voice, noise) for voice in VOICES for noise in ("quiet", "room")]
        return [w for voice, noise in each for w in self._note(text, {"voice": voice, "noise": noise})]

    def _send(self, text: str, options: dict[str, Any]) -> list[str]:
        return self._give("/in/text", json.dumps({"text": text}).encode(), "application/json", options)

    def _link(self, address: str, options: dict[str, Any]) -> list[str]:
        return self._give("/in/link", json.dumps({"url": address}).encode(), "application/json", options)

    def _give(self, path: str, body: bytes, kind: str, options: dict[str, Any]) -> list[str]:
        wanted = options.get("status", 202)
        replies = [self._bridge(path, body, kind) for _ in range(options.get("times", 1))]
        return [
            f"the bridge answered {r.status} {r.body[:150]!r}, not {wanted}"
            for r in replies
            if r.status != wanted
        ]

    def _ask(self, question: str, options: dict[str, Any]) -> list[str]:
        reply = self._bridge("/ask", json.dumps({"question": question}).encode(), "application/json")
        end = time.monotonic() + float(options.get("within", 60))
        while reply.json.get("state") == "thinking" and time.monotonic() < end:
            time.sleep(1)
            reply = self._bridge(f"/answers/{reply.json['id']}")
        if "status" in options and reply.status != options["status"]:
            return [f"the bridge answered {reply.status}, not {options['status']}"]
        return judge_text(str(reply.json.get("text", reply.body)), options)

    def _today(self, _: Any, options: dict[str, Any]) -> list[str]:
        return judge_text(self._bridge("/today").body.decode(errors="replace"), options)

    def _bridge(self, path: str, body: bytes | None = None, kind: str = "application/json") -> Reply:
        """One request to the bridge; status 0 when it does not answer."""
        headers = {"Authorization": f"Bearer {self.lab.token}", "Content-Type": kind}
        return _request(f"http://127.0.0.1:{self.lab.ports['bridge']}{path}", body, headers, BRIDGE_SECONDS)

    # What must be true

    def _count(self, thing: str, options: dict[str, Any]) -> list[str]:
        return self._until_it_is(
            thing, options, lambda: count(self.lab.world, thing, options.get("with", ""))
        )

    def _cockpit(self, section: str, options: dict[str, Any]) -> list[str]:
        """How many entries of a section of the cockpit hold the words."""
        return self._until_it_is(
            f"cockpit's {section}", options, lambda: self._shown(section, options.get("with", ""))
        )

    def _shown(self, section: str, words: str) -> int:
        address = f"http://127.0.0.1:{self.lab.ports['cockpit']}/api/state"
        try:
            with urllib.request.urlopen(address, timeout=10) as answer:  # noqa: S310
                reading = json.load(answer).get(section) or {}
        except (OSError, ValueError):
            return -1
        value = reading.get("value") if reading.get("ok") else []
        entries = (
            value
            if isinstance(value, list)
            else next((v for v in (value or {}).values() if isinstance(v, list)), [])
        )
        return sum(all(w in json.dumps(entry).lower() for w in words.lower().split()) for entry in entries)

    def _jobs(self, state: str, options: dict[str, Any]) -> list[str]:
        def look() -> int:
            return sum(job["state"] == state for job in self._jobs_now())

        return self._until_it_is(f"jobs that are {state}", options, look)

    def _record(self, words: str, options: dict[str, Any]) -> list[str]:
        """How many lines of `recorder last` hold the words `with`; `words` is the state: finished, running, failed."""

        def look() -> int:
            command = [str(self.lab.world.bin / "recorder"), "last"]
            done = subprocess.run(
                command,
                env={"HOME": str(self.lab.world.home), "PATH": "/usr/bin:/bin"},
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            part, found = "", 0
            for line in done.stdout.splitlines():
                part = line.lower() if line.endswith(":") else part
                found += line.startswith("-") and words in part and str(options.get("with", "")) in line
            return found

        return self._until_it_is(f"runs under {words!r}", options, look)

    def _lamp(self, entity: str, options: dict[str, Any]) -> list[str]:
        """What a device of the invented home really is."""
        states = self.lab.hub.states if self.lab.hub else {}
        return self._until_it_is(entity, options, lambda: states.get(entity, "not there"))

    def _orders(self, entity: str, options: dict[str, Any]) -> list[str]:
        """How many orders for this device came to the home."""
        orders = self.lab.hub.orders if self.lab.hub else []
        return self._until_it_is(
            f"orders for {entity}", options, lambda: sum(to == entity for _, to in orders)
        )

    def _until_it_is(self, what: str, options: dict[str, Any], look: Callable[[], int | str]) -> list[str]:
        """Wait until the number is right, then make sure that it stays right."""
        wanted, end = options.get("is", 1), time.monotonic() + float(options.get("within", 0))
        found = look()
        while found != wanted and time.monotonic() < end:
            time.sleep(0.25)
            found = look()
        if found == wanted:
            time.sleep(float(options.get("stays", SETTLE_SECONDS)))
            found = look()
        words = f" with {options['with']!r}" if options.get("with") else ""
        return [] if found == wanted else [f"expected {wanted} {what}{words}, there are {found}"]

    def _people(self, word: str, options: dict[str, Any]) -> list[str]:
        """Give the speech service recordings of real people who say this one word, and count how often it writes it.

        Not our computer voices: alone, such a short word is said badly by them, and another recogniser hears the same
        wrong words. That would judge the mouth and not the ears.
        """
        clips = self._clips(word)
        ears = Sound(f"http://127.0.0.1:{self.lab.links['speech'].port}", self.sound.folder)
        pattern = re.compile(options["understood_as"], re.IGNORECASE)
        heard = [ears.heard(clip.read_bytes()).strip(" .,!?") for clip in clips]
        wrong = Counter(text for text in heard if not pattern.fullmatch(text))
        right = len(clips) - wrong.total()
        if right >= options.get("at_least", len(clips)):
            return []
        return [f"{word!r} was understood from {right} of {len(clips)} people; the others: {dict(wrong)}"]

    def _clips(self, word: str) -> list[Path]:
        folder = self.sound.folder.with_name("people") / word
        clips = sorted(folder.glob("*.wav"))
        if not clips:
            raise SoundError(f"no recordings in {folder}; tools/take_real_words.py puts them there")
        return clips

    def _people_answer(self, word: str, options: dict[str, Any]) -> list[str]:
        """The voice asks "Switch on the ceiling fan?", hears a real person say `word`, and so many times over. Counts
        how often the fan was switched on."""
        clips = self._clips(word)[: options.get("clips", 20)]
        ask = self.sound.recording("Turn on the ceiling fan.", "af_heart", "quiet")

        def answered(number: int) -> tuple[str, bool]:
            phone = self.phone.as_device(f"{word}-{number}", f"{word}-{number}")
            asked = phone.follow(phone.hear(ask).json["id"], LONGEST_ANSWER)
            if not (asked.turn.get("confirm") or {}).get("id"):
                raise PhoneError(f"the voice did not ask about the fan: {asked.turn.get('text')!r}")
            reply = phone.hear(
                clips[number].read_bytes(), spoke_seconds=0.0
            )  # after the question, not over it
            talk = phone.follow(reply.json["id"], LONGEST_ANSWER)
            return str(talk.turn["heard"]), "fan is on" in talk.turn["text"]

        with ThreadPoolExecutor(3) as threads:
            found = list(threads.map(answered, range(len(clips))))
        done = [heard for heard, is_on in found if is_on]
        others = Counter(heard for heard, is_on in found if not is_on)
        if options.get("at_least", 0) <= len(done) <= options.get("at_most", len(clips)):
            return []
        return [
            f"after {word!r} the fan went on {len(done)} of {len(clips)} times {dict(Counter(done))}; else heard {dict(others)}"
        ]

    # Trouble

    def _kill(self, service: str, _: dict[str, Any]) -> list[str]:
        self.lab.programs[service].kill()
        self.meant_to_end.add(service)
        return []

    def _start(self, service: str, _: dict[str, Any]) -> list[str]:
        self.lab.programs[service].start()
        self.meant_to_end.discard(service)
        return []

    def _model(self, state: str, _: dict[str, Any]) -> list[str]:
        self.lab.links["model"].become(state)
        return []

    def _speech(self, state: str, _: dict[str, Any]) -> list[str]:
        self.lab.links["speech"].become(state)
        return []

    def _phone(self, state: str, _: dict[str, Any]) -> list[str]:
        self.lab.links["phone"].become(state)
        return []

    def _hub(self, state: str, _: dict[str, Any]) -> list[str]:
        """The way to the home, or a home that hears and does nothing ("deaf")."""
        if self.lab.hub is None:
            return ["there is no home in this house; add the guest jarvis"]
        self.lab.hub.is_deaf = state == "deaf"
        self.lab.links["hub"].become("ok" if state == "deaf" else state)
        return []

    def _lose(self, what: str, _: dict[str, Any]) -> list[str]:
        self.lab.links["phone"].lose_next(what)
        return []

    def _damage(self, what: str, _: dict[str, Any]) -> list[str]:
        """Overwrite the middle of a file with rubbish, as the bad memory of this machine did."""
        world = self.lab.world
        newest = {
            "newest turn": (world.turns, "*.json"),
            "newest record": (world.inbox, "*.json"),
            "journal": (world.queues, "journal.jsonl"),
        }
        path = {"facts": world.facts, "recorder": world.recorder}.get(what)
        if path is None:
            folder, pattern = newest[what]
            path = max(folder.rglob(pattern), key=lambda each: each.stat().st_mtime_ns, default=None)
        if path is None or not path.exists():
            return [f"there is no {what} to damage"]
        content = bytearray(path.read_bytes())
        middle = len(content) // 2
        content[middle : middle + 64] = bytes(range(128, 192))
        path.write_bytes(bytes(content))
        return []

    def _work(self, name: str, options: dict[str, Any]) -> list[str]:
        """A job under `recorder run`; with `kill_after` everything of it is killed after so many seconds."""
        command = [
            str(self.lab.world.bin / "recorder"),
            "run",
            "--name",
            name,
            "--",
            "sleep",
            str(options.get("seconds", 1)),
        ]
        process = self.lab.run(command, self.lab.builds["flight-recorder"])
        if "kill_after" in options:
            time.sleep(options["kill_after"])
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(60)
        return []

    def _pause(self, seconds: float, _: dict[str, Any]) -> list[str]:
        time.sleep(float(seconds))
        return []

    def _until(self, words: str, options: dict[str, Any]) -> list[str]:
        """Wait until the last turn is in this state, or an action of this agent has begun ("oven begun")."""
        end = time.monotonic() + float(options.get("within", 20))
        while time.monotonic() < end:
            if self._is_so(words):
                return []
            time.sleep(0.03)
        return [f"it never came to {words!r}"]

    def _is_so(self, words: str) -> bool:
        begun = re.fullmatch(r"(\w+) begun", words)
        if begun:
            return count(self.lab.world, "actions begun", begun[1]) > 0
        turn = self._last["iphone"].turn
        now = self.phone.again("GET", f"/api/turns/{turn['id']}").json
        self._last["iphone"].turn = now or turn
        return bool(now.get("state") == words)


def _request(address: str, body: bytes | None, headers: dict[str, str], seconds: float) -> Reply:
    """One plain request; status 0 when nobody answers."""
    try:
        request = urllib.request.Request(address, body, headers)  # noqa: S310
        with urllib.request.urlopen(request, timeout=seconds) as answer:  # noqa: S310
            return Reply(answer.status, answer.read())
    except urllib.error.HTTPError as error:
        return Reply(error.code, error.read())
    except OSError as error:
        return Reply(0, str(error).encode())
