"""A real Chrome with one page, behind the fence, that hears a sound file instead of a microphone.

It is driven through its debugging pipe with the standard library only: messages are JSON, each ended by a zero byte.
"""

import json
import os
import select
import subprocess
import time
from pathlib import Path
from typing import Any

from proving_ground.programs import Fence

CHROME = "/usr/bin/google-chrome"
READ = (Path("/opt/google"), Path("/var/lib/fontconfig"), Path("/var/cache/fontconfig"))
FLAGS = (
    "--headless=new",
    "--no-sandbox",  # its own sandbox needs rights that the fence has taken away; the fence is the stricter one
    "--remote-debugging-pipe",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--password-store=basic",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-breakpad",
    "--mute-audio",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
)
SCREEN = {"width": 393, "height": 852, "deviceScaleFactor": 1, "mobile": True}
ANSWER_SECONDS = 60


class BrowserError(Exception):
    """Chrome did not do what it was told. str() says what."""


class Browser:
    """Opened once for a scenario. `microphone` is played once, from the moment in which the page first listens."""

    def __init__(self, folder: Path, microphone: Path, port: int, environment: dict[str, str]) -> None:
        self.problems: list[str] = []
        self._buffer, self._number, self._session = b"", 0, ""
        theirs, self._to = os.pipe()
        self._from, ours = os.pipe()
        fence = Fence(read=READ, write=(folder,), connect=(port,))
        flags = [
            *FLAGS,
            f"--user-data-dir={folder / 'chrome'}",
            f"--use-file-for-fake-audio-capture={microphone}%noloop",
        ]
        # Chrome expects its pipe at 3 and 4
        shell = ["/bin/bash", "-c", f'exec "$0" "$@" 3<&{theirs} 4>&{ours}']
        with (folder / "logs/chrome.log").open("ab") as log:
            self._process = subprocess.Popen(
                [*shell, *fence.command([CHROME, *flags, "about:blank"])],
                pass_fds=(theirs, ours),
                env={**environment, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)},
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        os.close(theirs)
        os.close(ours)
        page = next(each for each in self.call("Target.getTargets")["targetInfos"] if each["type"] == "page")
        self._session = self.call("Target.attachToTarget", targetId=page["targetId"], flatten=True)[
            "sessionId"
        ]
        for domain in ("Page", "Runtime", "Log"):
            self.call(f"{domain}.enable")
        self.call("Emulation.setDeviceMetricsOverride", **SCREEN)
        self.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        """One command and its result. Raises BrowserError."""
        self._number += 1
        message: dict[str, Any] = {"id": self._number, "method": method, "params": params}
        if self._session:
            message["sessionId"] = self._session
        try:
            os.write(self._to, json.dumps(message).encode() + b"\0")
        except BrokenPipeError as error:
            raise BrowserError("Chrome has ended") from error
        while (answer := self._next()).get("id") != self._number:
            self._note(answer)
        if "error" in answer:
            raise BrowserError(f"{method}: {answer['error'].get('message')}")
        return dict(answer["result"])

    def _next(self) -> dict[str, Any]:
        while b"\0" not in self._buffer:
            if not select.select([self._from], [], [], ANSWER_SECONDS)[0]:
                raise BrowserError("Chrome does not answer")
            piece = os.read(self._from, 1 << 20)
            if not piece:
                raise BrowserError("Chrome has ended")
            self._buffer += piece
        line, self._buffer = self._buffer.split(b"\0", 1)
        return dict(json.loads(line))

    def _note(self, event: dict[str, Any]) -> None:
        """Keep errors of the page itself. That a request failed is no error of the page: the tests cut the line."""
        if event.get("method") == "Runtime.exceptionThrown":
            details = event["params"]["exceptionDetails"]
            self.problems.append(
                str(details.get("exception", {}).get("description") or details["text"])[:300]
            )

    def run(self, code: str) -> Any:
        """The value of a JavaScript expression."""
        result = self.call(
            "Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True, userGesture=True
        )
        if "exceptionDetails" in result:
            raise BrowserError(str(result["exceptionDetails"].get("exception", {}).get("description"))[:300])
        return result["result"].get("value")

    def until(self, code: str, seconds: float) -> bool:
        """Wait until the expression is true; False when that does not happen in time."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if self.run(code):
                    return True
            except BrowserError as error:
                if "ended" in str(error):
                    raise
            time.sleep(0.05)
        return False

    def touch(self, selector: str, kind: str) -> None:
        """`kind`: touchStart on the element, or touchEnd."""
        points = []
        if kind == "touchStart":
            code = f"(() => {{ const b = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }})()"
            x, y = self.run(code)
            points = [{"x": x, "y": y}]
        self.call("Input.dispatchTouchEvent", type=kind, touchPoints=points)

    def close(self) -> None:
        """End Chrome and everything it has started."""
        if self._process.poll() is None:
            os.killpg(self._process.pid, 9)
        self._process.wait(10)
        for end in (self._from, self._to):
            os.close(end)
