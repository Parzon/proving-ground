"""The pretend phone against a small service that remembers what it was asked."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from proving_ground.link import LOSE_ANSWER, LOSE_REQUEST, Link
from proving_ground.phone import Phone, PhoneError

SOUNDS = [{"n": 0, "seconds": 1.0, "text": "One moment.", "kind": "progress"}]
SOUNDS += [{"n": 1, "seconds": 1.0, "text": "The fan is on.", "kind": "answer"}]


class Service(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        split = urlsplit(self.path)
        self.server.posts.append((split.path, body))
        key = parse_qs(split.query).get("key", [""])[0]
        is_new = not key or key not in self.server.keys
        self.server.keys.add(key)
        if split.path in ("/api/say", "/api/hear") and is_new:
            self.server.started += 1
        self.send(201 if is_new else 200, {"id": "20261229-1"})

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            self.send(200, {"remembers_keys": self.server.remembers})
        elif "/sounds/" in path:
            self.send(200, "RIFF")
        else:
            turn = {"id": "20261229-1", "state": "done", "kind": "turn", "version": 3, "sounds": SOUNDS}
            self.send(200, {**turn, "sounds_complete": True})

    def send(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@pytest.fixture
def service():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    server.posts, server.keys, server.started, server.remembers = [], set(), 0, True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.link = Link(server.server_address[1])
    yield server
    server.link.close()
    server.shutdown()
    server.server_close()


@pytest.fixture
def phone(service):
    return Phone(service.server_address[1], service.link.port)


@pytest.mark.parametrize("loss", [LOSE_REQUEST, LOSE_ANSWER])
def test_a_request_that_was_lost_is_repeated_with_its_key(service, phone, loss):
    service.link.lose_next(loss)
    assert phone.hear(b"sound").status in (200, 201)
    assert (service.started, phone.repeated) == (1, 1)


def test_without_keys_nothing_is_repeated(service, phone):
    service.remembers = False
    service.link.lose_next(LOSE_ANSWER)
    with pytest.raises(PhoneError):
        phone.say("switch on the fan")
    assert service.started == 1


def test_every_sound_is_played_in_order_and_reported(service, phone):
    talk = phone.follow("20261229-1", 5)
    assert talk.spoken == "One moment. The fan is on."
    assert talk.first_sound is not None
    assert talk.first_answer is not None
    assert talk.first_sound <= talk.first_answer
    reported = [json.loads(body) for path, body in service.posts if path.endswith("/played")]
    assert [(each["n"], each["event"]) for each in reported] == [
        (0, "started"),
        (0, "ended"),
        (1, "started"),
        (1, "ended"),
    ]


def test_a_phone_that_was_put_away_plays_nothing(service, phone):
    assert phone.follow("20261229-1", 5, listens=False).sounds == []
    assert service.posts == []
