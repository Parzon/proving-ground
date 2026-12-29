"""Steps with programs that are devices or need sound of their own: the app in Chrome, the room, a recorded meeting.

`DeviceSteps` is a part of `acting.Stage`; its methods are called like the words of a scenario, as there.
"""

import json
import re
import subprocess
import time
from typing import Any

from proving_ground.browser import Browser
from proving_ground.judging import judge_text
from proving_ground.lab import Lab
from proving_ground.sound import Sound

TALK = "orchestratorApp.talk"
APP_SECONDS = 20.0
ROOM_EXTRA_SECONDS = 40.0

GESTURES = {
    "press": f"{TALK}.take?.heard",
    "release": "true",
    "type": "true",
    "yes": "true",
    "stop": "true",
    "leave": f"!{TALK}.ears.isOpen",
    "come back": "true",
    "reload": "globalThis.orchestratorApp && document.readyState === 'complete'",
}
"""What the owner does with the app, and what is true when the app has understood it."""

LEAVE = "Object.defineProperty(document, 'visibilityState', { value: '%s', configurable: true }); document.dispatchEvent(new Event('visibilitychange'))"


class DeviceSteps:
    """Needs `lab` and `sound`, which Stage has."""

    lab: Lab
    sound: Sound
    browser: Browser | None = None

    def _app(self, what: str, options: dict[str, Any]) -> list[str]:
        """ "open": the app in a new Chrome, whose microphone hears `hears`. Otherwise one of GESTURES."""
        if what == "open":
            return self._open_app(options)
        if self.browser is None:
            return ["the app is not open"]
        if what == "press":
            self.browser.touch("#globe", "touchStart")
        elif what == "release":
            self.browser.touch("#globe", "touchEnd")
        elif what == "type":
            self.browser.run(f"{TALK}.type({json.dumps(options['text'])}), 1")
        elif what in ("yes", "stop"):
            time.sleep(0.7)  # the buttons take nothing in their first half second, on purpose
            self.browser.touch("#yes" if what == "yes" else "#globe", "touchStart")
            self.browser.touch("", "touchEnd")
        elif what == "reload":
            self.browser.call("Page.reload")
        else:
            self.browser.run((LEAVE % ("hidden" if what == "leave" else "visible")) + ", 1")
        done = self.browser.until(GESTURES[what], APP_SECONDS)
        return [] if done else [f"the app did not take {what!r}; {self._screen()}"]

    def _open_app(self, options: dict[str, Any]) -> list[str]:
        microphone = self.lab.world.root / "microphone.wav"
        microphone.write_bytes(
            self.sound.scene(options.get("hears", [60.0]), noise=options.get("noise", "room"))
        )
        port = self.lab.links["phone"].port
        self.browser = Browser(self.lab.world.root, microphone, port, self.lab.plain_environment())
        query = "?mode=free" if options.get("mode") == "free" else ""
        self.browser.call("Page.navigate", url=f"http://127.0.0.1:{port}/{query}")
        if self.browser.until(GESTURES["reload"], APP_SECONDS):
            return []
        return [f"the app did not open; {self._screen()}"]

    def _app_shows(self, pattern: str, options: dict[str, Any]) -> list[str]:
        """Wait until the page shows the words. `gone = true`: until it does not show them."""
        if self.browser is None:
            return ["the app is not open"]
        found = f"new RegExp({json.dumps(pattern)}, 'i').test(document.body.innerText)"
        code = f"!{found}" if options.get("gone") else found
        if self.browser.until(code, float(options.get("within", APP_SECONDS))):
            return []
        return [f"the app does not show {pattern!r}; {self._screen()}"]

    def _app_is(self, state: str, options: dict[str, Any]) -> list[str]:
        """ "speaking", "silent", "listening" or "deaf": what the loudspeaker and the microphone of the app do."""
        if self.browser is None:
            return ["the app is not open"]
        speaker, ears = f"{TALK}.speaker.isSpeaking", f"{TALK}.ears.isOpen"
        code = {"speaking": speaker, "silent": f"!{speaker}", "listening": ears, "deaf": f"!{ears}"}[state]
        if self.browser.until(code, float(options.get("within", APP_SECONDS))):
            return []
        return [f"the app is not {state}; {self._screen()}"]

    def _screen(self) -> str:
        shown = " ".join(str(self.browser.run("document.body.innerText")).split()) if self.browser else ""
        return f"on the screen: {shown[:300]!r}"

    def close_devices(self) -> list[str]:
        """End the browser. Returns the errors of the page."""
        if self.browser is None:
            return []
        browser, self.browser = self.browser, None
        browser.close()
        return [f"an error in the app: {problem}" for problem in browser.problems]

    def _room(self, parts: list[Any], options: dict[str, Any]) -> list[str]:
        """Room Voice in a room in which these sentences are said, with so many seconds of silence between them."""
        scene = self.lab.world.root / "room.wav"
        scene.write_bytes(
            self.sound.scene(parts, options.get("voice", "am_michael"), options.get("noise", "room"))
        )
        seconds = len(scene.read_bytes()) / 32_000
        program = self.lab.room_voice(scene)
        try:
            out, _ = program.communicate(timeout=seconds + ROOM_EXTRA_SECONDS)
        except subprocess.TimeoutExpired:
            program.kill()
            return ["the room did not end with its scene"]
        said = out.decode(errors="replace")
        (self.lab.world.logs / "room.log").write_text(said)
        voice = "\n".join(line for line in said.splitlines() if re.search(r"\bVoice:", line))
        wrong = judge_text(voice, options)
        if "talks" in options and (count := len(re.findall(r"\bYou:", said))) != options["talks"]:
            wrong.append(
                f"expected {options['talks']} requests from the room, there were {count}: {said[-300:]!r}"
            )
        return (
            wrong
            if program.returncode == 0
            else [*wrong, f"the room ended with {program.returncode}: {said[-300:]!r}"]
        )

    def _meeting(self, lines: list[str], _: dict[str, Any]) -> list[str]:
        """A recorded meeting lies in the owner's folder. A line is "af_bella: Good morning."."""
        folder = self.lab.world.home / "home-inbox/recordings"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "meeting.wav").write_bytes(self.sound.scene(lines, gap=0.5))
        return []

    def _script(self, name: str, _: dict[str, Any]) -> list[str]:
        """The example script of Studio lies in the owner's workspace under this name."""
        self.lab.put_script(name)
        return []
