"""Tests for the wake daemon's PID-file identity.

A bare PID is not a safe lock: after a reboot the operating system hands the
same PID numbers out again, so a stale file can point at an unrelated
process. The daemon therefore records its creation time alongside its PID.
"""

from __future__ import annotations

import os

from openjarvis.speech.wake_word import (
    daemon_is_running,
    process_create_time,
    read_daemon_identity,
    write_daemon_identity,
)


def test_write_and_read_identity(tmp_path):
    path = tmp_path / "wake.pid"
    write_daemon_identity(path, 4321, 1234.5)
    pid, created = read_daemon_identity(path)
    assert pid == 4321
    assert created == 1234.5


def test_identity_of_the_current_process(tmp_path):
    path = tmp_path / "wake.pid"
    write_daemon_identity(path, os.getpid(), process_create_time(os.getpid()))
    alive, pid = daemon_is_running(path)
    assert alive
    assert pid == os.getpid()


def test_a_recycled_pid_is_not_a_running_daemon(tmp_path):
    path = tmp_path / "wake.pid"
    # A PID that exists but was created at a different time: the PID was
    # recycled after a reboot.
    write_daemon_identity(path, os.getpid(), process_create_time(os.getpid()) - 3600)
    alive, _ = daemon_is_running(path)
    assert not alive


def test_a_dead_pid_is_not_a_running_daemon(tmp_path):
    path = tmp_path / "wake.pid"
    write_daemon_identity(path, 999_999, None)
    alive, _ = daemon_is_running(path)
    assert not alive


def test_missing_or_corrupt_file(tmp_path):
    path = tmp_path / "wake.pid"
    assert daemon_is_running(path) == (False, None)
    path.write_text("not-a-pid", encoding="utf-8")
    assert daemon_is_running(path) == (False, None)


def test_identity_without_creation_time_is_treated_as_stale(tmp_path):
    # A file written by an older version cannot be verified, so it must not
    # block the daemon from starting after an upgrade.
    path = tmp_path / "wake.pid"
    write_daemon_identity(path, os.getpid(), None)
    assert daemon_is_running(path) == (False, None)
