"""The fence, tried for real: what must not be possible is attempted."""

import os
import socket
import subprocess
import sys

import pytest

from proving_ground.fence import LEAST_VERSION, landlock_version

needs_kernel = pytest.mark.skipif(landlock_version() < LEAST_VERSION, reason="this kernel has no such fence")


def behind_fence(code, *options):
    command = [sys.executable, "-m", "proving_ground.fence", *options, "--read", sys.base_prefix, "--"]
    return subprocess.run(
        [*command, sys.executable, "-S", "-c", code],
        capture_output=True,
        text=True,
        env={**os.environ},
        check=False,
    )


@needs_kernel
def test_a_program_writes_into_its_own_folder_and_nowhere_else(tmp_path):
    own, live = tmp_path / "own", tmp_path / "live"
    own.mkdir()
    live.mkdir()
    (live / "diary.md").write_text("private")
    code = f"""
open({str(own / "new")!r}, "w").write("1")
for path, mode in (({str(live / "new")!r}, "w"), ({str(live / "diary.md")!r}, "r"), ({str(live / "diary.md")!r}, "a")):
    try:
        open(path, mode)
        print("could open", path, mode)
    except PermissionError:
        pass
"""
    done = behind_fence(code, "--write", str(own))
    assert (done.returncode, done.stdout) == (0, ""), done.stderr
    assert (own / "new").exists()
    assert (live / "diary.md").read_text() == "private"


@needs_kernel
def test_only_the_named_ports_can_be_reached():
    with socket.create_server(("127.0.0.1", 0)) as mine, socket.create_server(("127.0.0.1", 0)) as live:
        allowed, forbidden = mine.getsockname()[1], live.getsockname()[1]
        code = f"""
import socket
socket.create_connection(("127.0.0.1", {allowed})).close()
try:
    socket.create_connection(("127.0.0.1", {forbidden}))
    print("reached a live service")
except PermissionError:
    pass
"""
        done = behind_fence(code, "--connect", str(allowed))
    assert (done.returncode, done.stdout) == (0, ""), done.stderr


@needs_kernel
def test_what_it_starts_is_fenced_in_too(tmp_path):
    code = f"import os; os.system('echo x > {tmp_path}/escaped')"
    behind_fence(code)
    assert not (tmp_path / "escaped").exists()


def test_a_program_that_does_not_exist_is_an_error():
    done = subprocess.run(
        [sys.executable, "-m", "proving_ground.fence", "--", "/no/such/program"],
        capture_output=True,
        check=False,
    )
    assert done.returncode == 126
    assert b"fence:" in done.stderr
