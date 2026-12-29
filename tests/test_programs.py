"""Starting and killing: afterwards nothing of the program may be left."""

import os
import sys
import time

import pytest

from proving_ground.fence import LEAST_VERSION, landlock_version
from proving_ground.programs import Fence, Program, ProgramError, descendants

needs_kernel = pytest.mark.skipif(landlock_version() < LEAST_VERSION, reason="this kernel has no such fence")
CHILD = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-S', '-c', 'import time; time.sleep(60)'], start_new_session=True); time.sleep(60)"


def program(tmp_path, code):
    fence = Fence(read=(tmp_path.__class__(sys.base_prefix),), write=(tmp_path,))
    return Program(
        "lamp", [sys.executable, "-S", "-c", code], {"PATH": os.environ["PATH"]}, fence, tmp_path / "log"
    )


@needs_kernel
def test_a_kill_also_ends_a_child_with_a_group_of_its_own(tmp_path):
    lamp = program(tmp_path, CHILD)
    lamp.start()
    end = time.monotonic() + 10
    while len(below := descendants(lamp._process.pid)) < 1 and time.monotonic() < end:
        time.sleep(0.05)
    lamp.kill()
    time.sleep(0.1)
    assert below
    assert not lamp.is_running
    assert [each for each in below if is_alive(each)] == []


def is_alive(number):
    try:
        with open(f"/proc/{number}/stat") as file:
            return file.read().split()[2] != "Z"
    except OSError:
        return False


@needs_kernel
def test_a_program_that_ends_at_the_start_is_an_error_with_its_last_words(tmp_path):
    lamp = program(tmp_path, "import sys; sys.exit('no light')")
    lamp.health = "http://127.0.0.1:9/"
    with pytest.raises(ProgramError, match="no light"):
        lamp.start()
