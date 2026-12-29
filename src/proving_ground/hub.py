"""An invented home: the few answers of Home Assistant's interface that Jarvis uses, with lamps that are only words.

It can be "deaf": it takes an order and nothing changes, as a lamp does that is switched off at the wall. Then nobody
may say that the light is off.
"""

import json
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DOMAINS = {"light": "light", "fan": "fan", "ac": "climate", "lock": "lock"}
KEY = "the-key-of-an-invented-home"


class Hub:
    """The state of every device by its entity id, and every order that came."""

    def __init__(self, house_file: Path) -> None:
        devices = tomllib.loads(house_file.read_text(encoding="utf-8")).get("device", [])
        self.states = {
            f"{DOMAINS[each['kind']]}.{each['id']}": "on" for each in devices if each["kind"] in DOMAINS
        }
        self.orders: list[tuple[str, str]] = []
        self.is_deaf = False
        self._server = _Server(("127.0.0.1", 0), _Answers)
        self._server.hub = self
        self.port = int(self._server.server_address[1])
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        """End the home."""
        self._server.shutdown()
        self._server.server_close()

    def order(self, service: str, entities: list[str]) -> list[str]:
        """Carry out an order, unless deaf. Returns the entities whose state has changed."""
        wanted = {"turn_off": "off", "turn_on": "on", "lock": "locked", "unlock": "unlocked"}.get(
            service, "on"
        )
        self.orders += [(service, entity) for entity in entities]
        if self.is_deaf:
            return []
        changed = [entity for entity in entities if self.states.get(entity, wanted) != wanted]
        self.states.update(dict.fromkeys(changed, wanted))
        return changed

    def shown(self, entity: str) -> dict[str, Any]:
        """One device as Home Assistant shows it."""
        numbers = {"light": {"brightness": 255}, "fan": {"percentage": 60}, "climate": {"temperature": 24}}
        return {
            "entity_id": entity,
            "state": self.states[entity],
            "attributes": numbers.get(entity.split(".")[0], {}),
        }


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    hub: Hub


class _Answers(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802  the name that Python's server calls
        self._send([self.server.hub.shown(entity) for entity in self.server.hub.states])

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
        entities = body.get("entity_id", [])
        changed = self.server.hub.order(
            self.path.rsplit("/", 1)[-1], [entities] if isinstance(entities, str) else entities
        )
        self._send([self.server.hub.shown(entity) for entity in changed])

    def _send(self, value: Any) -> None:
        is_known = self.headers.get("Authorization") == f"Bearer {KEY}"
        content = json.dumps(value).encode() if is_known else b"401: Unauthorized"
        self.send_response(200 if is_known else 401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: Any) -> None:
        """Say nothing."""
