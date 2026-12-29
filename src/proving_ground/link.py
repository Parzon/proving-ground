"""A piece of network between two programs that can be made slow, cut, busy or dead while they talk.

One `Link` stands before each thing a test wants to disturb: the way from the phone to the server, the speech service,
the language model. It copies bytes and understands only enough HTTP to tell a POST from a GET.
"""

import contextlib
import queue
import random
import re
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass, field

STATES = ("ok", "down", "busy", "slow", "dropping")
"""ok: only passes on. down: refuses, as a stopped service. busy: takes a POST and lets it wait, as a full queue.
slow: 50 to 150 ms in each direction. dropping: slow, and some connections break before or after the request went over."""

SLOW_SECONDS = (0.05, 0.15)
DROP_SHARE = 0.25
PIECE = 64 * 1024
MOST_ON_ITS_WAY = 256
"""Pieces; 16 MB, more than any link holds."""


LOSE_REQUEST, LOSE_ANSWER = "lose-request", "lose-answer"


@dataclass
class Seen:
    """What went over a link."""

    posts: int = 0
    most_posts_at_once: int = 0
    lost: list[str] = field(default_factory=list)
    away: int = 0
    """How often the target itself was not there or went away without an answer: that was not the test."""


class Link:
    """Listens on a free port of 127.0.0.1 and passes on to `target`. `most_posts` limits POSTs at the same time: the
    language model is shared with the rest of the house, and a test may use one place of it."""

    def __init__(self, target: int, seed: int = 1, most_posts: int = 1000, renames: bool = True) -> None:
        self.target = target
        self._renames = renames
        self.seen = Seen()
        self._state = "ok"
        self._chance = random.Random(seed)  # noqa: S311  repeatable on purpose
        self._next_losses: deque[str] = deque()
        self._room = threading.BoundedSemaphore(most_posts)
        self._lock = threading.Lock()
        self._posts_now = 0
        self._open: set[socket.socket] = set()
        self._changed = threading.Condition()
        self.port = free_port()
        self._door: socket.socket | None = None
        self._open_door()

    @property
    def state(self) -> str:
        """One of STATES."""
        return self._state

    def become(self, state: str) -> None:
        """Change the state. `down` also cuts what is open, as a killed service does. Whoever waits because of `busy`
        is let through when that ends."""
        if state not in STATES:
            raise ValueError(f"a link cannot be {state}")
        with self._changed:
            self._state = state
            self._changed.notify_all()
        if state == "down":
            self._shut_door()
            self.cut()
        else:
            self._open_door()

    def _open_door(self) -> None:
        if self._door is None:
            self._door = socket.create_server(("127.0.0.1", self.port), backlog=64)
            threading.Thread(target=self._take, args=(self._door,), daemon=True).start()

    def _shut_door(self) -> None:
        """Nobody listens any more, so the kernel refuses who comes: the same as with a stopped service."""
        door, self._door = self._door, None
        if door is not None:
            _shut(door)
            door.close()

    def lose_next(self, what: str) -> None:
        """Break the next POST: LOSE_REQUEST before it reaches the target, LOSE_ANSWER after it was carried out."""
        self._next_losses.append(what)

    def cut(self) -> None:
        """Break everything that is open now."""
        with self._lock:
            sockets = list(self._open)
        for each in sockets:
            _shut(each)

    def close(self) -> None:
        """End the link for good."""
        self.become("down")

    def _take(self, door: socket.socket) -> None:
        while True:
            try:
                client, _ = door.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        with self._lock:
            self._open.add(client)
        try:
            first = self._as_the_target_expects(client.recv(PIECE))
            if first.startswith(b"POST "):
                with self._room:
                    self._count(1)
                    try:
                        self._pass_on(client, first, is_post=True)
                    finally:
                        self._count(-1)
            elif first:
                self._pass_on(client, first, is_post=False)
        except OSError:
            pass
        finally:
            with self._lock:
                self._open.discard(client)
            _shut(client)
            client.close()

    def _as_the_target_expects(self, first: bytes) -> bytes:
        """The services answer only to their own name, which has their own port in it. Where a service knows the name
        of the link too (`renames` False), nothing is changed: a browser sends that name in more than one place."""
        if not self._renames:
            return first
        name = b"\\g<1>127.0.0.1:%d" % self.target
        return re.sub(rb"(?i)(\r\nHost: )127\.0\.0\.1:%d" % self.port, name, first, count=1)

    def _count(self, step: int) -> None:
        with self._lock:
            self._posts_now += step
            self.seen.posts += step > 0
            self.seen.most_posts_at_once = max(self.seen.most_posts_at_once, self._posts_now)

    def _pass_on(self, client: socket.socket, first: bytes, is_post: bool) -> None:
        if is_post:
            with self._changed:
                self._changed.wait_for(lambda: self._state != "busy")
        loss = self._loss(is_post)
        if loss == LOSE_REQUEST:
            _reset(client)
            return
        try:
            server = socket.create_connection(("127.0.0.1", self.target), timeout=5)
        except OSError:
            self.seen.away += 1
            raise
        with server:
            server.settimeout(None)
            with self._lock:
                self._open.add(server)
            try:
                has_left = threading.Event()

                def there() -> None:
                    if self._copy(client, server, first)[1]:
                        has_left.set()
                        with contextlib.suppress(OSError):
                            server.shutdown(socket.SHUT_WR)

                threading.Thread(target=there, daemon=True).start()
                if loss == LOSE_ANSWER:
                    server.recv(1)  # the target has done what was asked and begins to answer
                    _reset(client)
                    return
                has_answered, has_ended = self._copy(server, client, b"")
                if has_ended and not has_answered and not has_left.is_set() and self._state != "down":
                    self.seen.away += 1
            finally:
                with self._lock:
                    self._open.discard(server)
                _shut(server)

    def _loss(self, is_post: bool) -> str:
        loss = ""
        if is_post and self._next_losses:
            loss = self._next_losses.popleft()
        elif self._state == "dropping" and self._chance.random() < DROP_SHARE:
            loss = self._chance.choice((LOSE_REQUEST, LOSE_ANSWER))
        if loss:
            self.seen.lost.append(loss)
        return loss

    def _copy(self, source: socket.socket, goal: socket.socket, first: bytes) -> tuple[bool, bool]:
        """Copy until one side ends. Returns whether anything came from the source, and whether it was the source that
        ended. The goal is not told: the caller first notes who ended it, because the goal's own end follows at once.

        On a slow link each piece arrives late, none before an earlier one, but the next is already on its way
        meanwhile: a far away server answers late, it does not send fewer bytes a second.
        """
        on_its_way: queue.Queue[tuple[float, bytes] | None] = queue.Queue(MOST_ON_ITS_WAY)
        has_failed = threading.Event()

        def deliver() -> None:
            while (each := on_its_way.get()) is not None:
                arrives_at, piece = each
                time.sleep(max(0.0, arrives_at - time.monotonic()))
                try:
                    if not has_failed.is_set():
                        goal.sendall(piece)
                except OSError:
                    has_failed.set()
                    _shut(source)

        delivery = threading.Thread(target=deliver, daemon=True)
        delivery.start()
        piece, has_come, arrives_at = first, False, 0.0
        while True:
            if piece:
                is_slow = self._state in ("slow", "dropping")
                delay = self._chance.uniform(*SLOW_SECONDS) if is_slow else 0.0
                arrives_at = max(arrives_at, time.monotonic() + delay)
                on_its_way.put((arrives_at, piece))
            try:
                piece = source.recv(PIECE)
            except OSError:
                piece = b""
            if not piece:
                break
            has_come = True
        on_its_way.put(None)
        delivery.join()
        return has_come, not has_failed.is_set()


def free_port() -> int:
    """A port that nobody listens on now. It lies below the range from which the kernel takes ports for outgoing
    connections, so that nobody else gets it while a service is killed and started again."""
    while True:
        port = random.randrange(20_000, 32_000)  # noqa: S311
        with contextlib.suppress(OSError), socket.create_server(("127.0.0.1", port)):
            return port


def _shut(each: socket.socket) -> None:
    with contextlib.suppress(OSError):
        each.shutdown(socket.SHUT_RDWR)


def _reset(each: socket.socket) -> None:
    """Close at once, as a dead program does."""
    _shut(each)  # wakes a thread that is reading it; a mere close would wait for that
    with contextlib.suppress(OSError):
        each.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
        each.close()
