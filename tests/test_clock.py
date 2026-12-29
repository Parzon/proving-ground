"""The moved clock: another time of day, and waiting as always."""

import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest

from proving_ground.clock import environment

WAITS = """
import datetime, queue, threading, time
print(datetime.datetime.now(datetime.UTC).isoformat())
began = time.monotonic()
time.sleep(0.05)
threading.Event().wait(0.05)
try:
    queue.Queue().get(timeout=0.05)
except queue.Empty:
    pass
print(time.monotonic() - began)
"""


@pytest.mark.skipif(shutil.which("gcc") is None, reason="there is no compiler here")
def test_a_program_believes_another_time_and_waits_as_usual(tmp_path):
    given = {**os.environ, **environment(timedelta(hours=10), tmp_path)}
    done = subprocess.run(
        [sys.executable, "-c", WAITS], env=given, capture_output=True, text=True, timeout=20, check=True
    )
    shown, waited = done.stdout.split()
    ahead = datetime.fromisoformat(shown) - datetime.now(UTC)
    assert timedelta(hours=9, minutes=59) < ahead <= timedelta(hours=10)
    assert 0.15 <= float(waited) < 5


def test_without_a_shift_nothing_is_loaded(tmp_path):
    assert environment(timedelta(0), tmp_path) == {}
