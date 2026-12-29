"""Copies of a project at one commit."""

import subprocess

import pytest

from proving_ground.snapshot import READY, SnapshotError, find_commit, has_program, take


@pytest.fixture
def repository(tmp_path):
    folder = tmp_path / "lamp"
    (folder / "src/lamp").mkdir(parents=True)
    (folder / "pyproject.toml").write_text('[project]\nname = "lamp"\n')
    (folder / "src/lamp/__init__.py").write_text("LIGHT = 1\n")
    for command in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["-c", "user.name=T", "-c", "user.email=t@example.org", "commit", "-qm", "one"],
    ):
        subprocess.run(["git", "-C", str(folder), *command], check=True)
    return folder


def test_a_commit_is_copied_and_later_edits_do_not_reach_it(repository, tmp_path):
    commit = find_commit(repository, "main")
    (repository / "src/lamp/__init__.py").write_text("LIGHT = 2\n")
    build = take(repository, commit, tmp_path / "builds")
    assert (build.source / "lamp/__init__.py").read_text() == "LIGHT = 1\n"
    assert take(repository, commit, tmp_path / "builds") == build


def test_a_copy_that_was_cut_off_is_finished(repository, tmp_path):
    commit = find_commit(repository, "main")
    build = take(repository, commit, tmp_path / "builds")
    (build.folder / READY).unlink()
    assert (take(repository, commit, tmp_path / "builds").folder / READY).exists()


def test_a_template_is_no_program_and_a_wrong_name_is_an_error(repository):
    assert not has_program(repository, find_commit(repository, "main"))
    with pytest.raises(SnapshotError):
        find_commit(repository, "no-such-branch")
