"""``python -m pokerlab`` as the Mac app runs it: tied to its parent by standard input."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start(tmp_path, **extra):
    port = _free_port()
    env = {**os.environ, "POKERLAB_PORT": str(port), "POKERLAB_DATA_DIR": str(tmp_path), **extra}
    p = subprocess.Popen(
        [sys.executable, "-m", "pokerlab"],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    for _ in range(300):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
                assert json.load(r)["storage"] == "ok"
                return p
        except OSError:
            assert p.poll() is None, p.stdout.read()
            time.sleep(0.1)
    p.kill()
    pytest.fail("the server did not start")


def test_stops_cleanly_when_its_parent_goes_away(tmp_path):
    p = _start(tmp_path, POKERLAB_EXIT_WITH_STDIN="1", POKERLAB_ACCESS_LOG="0", POKERLAB_STAGES="1")
    p.stdin.close()  # what the server sees when the app quits, crashes or is killed
    p.wait(timeout=15)
    out = p.stdout.read().decode()
    assert "Application shutdown complete" in out
    assert "/api/health" not in out  # no access log
    # The steps the Mac app's loading screen waits for, in order.
    assert [x for x in out.splitlines() if x.startswith("stage ")] == [
        "stage python",
        "stage engine",
        "stage app",
    ]


def test_a_closed_stdin_means_nothing_by_default(tmp_path):
    p = _start(tmp_path)  # a service manager or Docker gives no standard input
    try:
        p.stdin.close()
        time.sleep(1)
        assert p.poll() is None
    finally:
        p.terminate()
        p.wait(timeout=15)
    assert b"stage" not in p.stdout.read()
