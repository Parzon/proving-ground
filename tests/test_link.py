"""The link between two programs: passes on, loses exactly what it is told to lose, holds what is busy."""

import http.client
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from proving_ground.link import LOSE_ANSWER, LOSE_REQUEST, Link, free_port


class Target(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.took.append(body)
        time.sleep(self.server.seconds)
        self.answer(b"took " + body)

    def do_GET(self):
        self.answer(self.headers["Host"].encode())

    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@pytest.fixture
def target():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    server.took, server.seconds = [], 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def link(target):
    link = Link(target.server_address[1])
    yield link
    link.close()


def ask(link, method="POST", body=b"x", timeout=5):
    connection = http.client.HTTPConnection("127.0.0.1", link.port, timeout=timeout)
    try:
        connection.request(method, "/", body if method == "POST" else None)
        return connection.getresponse().read()
    finally:
        connection.close()


BROKEN = (OSError, http.client.HTTPException)


def test_it_passes_on_and_uses_the_name_of_the_target(link, target):
    assert ask(link, body=b"hello") == b"took hello"
    assert ask(link, "GET") == b"127.0.0.1:%d" % target.server_address[1]


def test_a_large_body_arrives_whole(link, target):
    body = bytes(range(256)) * 4000
    assert ask(link, body=body) == b"took " + body


def test_a_lost_request_never_arrives_and_a_lost_answer_was_carried_out(link, target):
    link.lose_next(LOSE_REQUEST)
    with pytest.raises(BROKEN):
        ask(link, body=b"one")
    assert target.took == []
    link.lose_next(LOSE_ANSWER)
    with pytest.raises(BROKEN):
        ask(link, body=b"two")
    assert target.took == [b"two"]
    assert ask(link, body=b"three") == b"took three"
    assert link.seen.lost == [LOSE_REQUEST, LOSE_ANSWER]


def test_down_refuses_and_ok_works_again(link):
    link.become("down")
    link.become("down")
    with pytest.raises(ConnectionRefusedError):
        ask(link, "GET")
    link.become("ok")
    assert ask(link, body=b"x") == b"took x"


def test_busy_holds_a_post_until_it_ends_but_answers_a_get(link, target):
    link.become("busy")
    answers = []
    waiting = threading.Thread(target=lambda: answers.append(ask(link, body=b"later")))
    waiting.start()
    assert ask(link, "GET")
    assert target.took == []
    link.become("ok")
    waiting.join(5)
    assert answers == [b"took later"]


def test_only_so_many_posts_at_once(target):
    link = Link(target.server_address[1], most_posts=1)
    target.seconds = 0.1
    threads = [threading.Thread(target=ask, args=(link,)) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert (link.seen.posts, link.seen.most_posts_at_once) == (3, 1)
    link.close()


def test_slow_adds_a_delay_in_both_directions(link):
    link.become("slow")
    began = time.monotonic()
    ask(link)
    assert 0.1 <= time.monotonic() - began < 1.5


def test_slow_is_late_but_not_narrow(link):
    link.become("slow")
    body = bytes(3_000_000)  # about fifty pieces: one after the other they would take five seconds
    began = time.monotonic()
    assert ask(link, body=body, timeout=20) == b"took " + body
    assert time.monotonic() - began < 2


def test_an_unknown_state_is_an_error(link):
    with pytest.raises(ValueError, match="cannot be tired"):
        link.become("tired")


def test_a_target_that_is_not_there_is_noticed_and_a_link_that_is_down_is_not_its_fault(link, target):
    ask(link)
    link.become("down")
    with pytest.raises(BROKEN):
        ask(link)
    assert link.seen.away == 0
    gone = Link(free_port())
    with pytest.raises(BROKEN):
        ask(gone)
    assert gone.seen.away == 1
    gone.close()


def test_a_target_that_ends_without_an_answer_is_noticed():
    with socket.create_server(("127.0.0.1", 0)) as door:
        link = Link(door.getsockname()[1])
        threading.Thread(target=lambda: door.accept()[0].close(), daemon=True).start()
        with pytest.raises(BROKEN):
            ask(link)
        end = time.monotonic() + 5
        while not link.seen.away and time.monotonic() < end:
            time.sleep(0.01)
        assert link.seen.away == 1
        link.close()


def test_a_client_that_has_enough_is_not_the_targets_fault(link, target):
    target.seconds = 0.5
    with pytest.raises(BROKEN):
        ask(link, timeout=0.1)
    time.sleep(0.8)
    assert link.seen.away == 0
