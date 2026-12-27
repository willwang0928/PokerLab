"""deploy/pull.sh: passing registry errors are tried again, real ones are not hidden."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BAD_GATEWAY = "unexpected status from GET request to https://registry-1.docker.io/v2/x: 502 Bad"


def pull(tmp_path, answers, *args):
    """Run it with a fake ``docker`` that fails with each of ``answers`` in turn."""
    (tmp_path / "answers").write_text("".join(a + "\n" for a in answers))
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\ncd "$(dirname "$0")"\necho "$*" >> calls\na=$(head -1 answers)\n'
        'sed 1d answers > rest; mv rest answers\n[ -z "$a" ] || { echo "$a" >&2; exit 1; }\n'
    )
    docker.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "PULL_WAIT": "0"}
    r = subprocess.run(
        [ROOT / "deploy" / "pull.sh", *args], env=env, capture_output=True, text=True, timeout=30
    )
    return r, (tmp_path / "calls").read_text().splitlines()


@pytest.mark.parametrize(
    "error",
    [
        BAD_GATEWAY,
        "toomanyrequests: You have reached your unauthenticated pull rate limit",
        "net/http: TLS handshake timeout",
        "read tcp 10.1.0.4:5000->1.2.3.4:443: read: connection reset by peer",
    ],
)
def test_a_passing_error_is_tried_again(tmp_path, error):
    r, calls = pull(tmp_path, [error], "caddy:2")
    assert r.returncode == 0 and calls == ["pull -q caddy:2"] * 2
    assert error in r.stderr and "attempt 2" in r.stdout  # and it is said


def test_an_outage_fails_in_the_end(tmp_path):
    r, calls = pull(tmp_path, [BAD_GATEWAY] * 9, "caddy:2", "node:24")
    assert r.returncode == 1 and len(calls) == 3
    assert "could not be downloaded in 3 attempts" in r.stderr


@pytest.mark.parametrize(
    "error",
    [
        "manifest for caddy:nope not found: manifest unknown",
        "pull access denied for nope, repository does not exist",
        "no space left on device",
    ],
)
def test_a_real_error_fails_at_once(tmp_path, error):
    r, calls = pull(tmp_path, [error], "caddy:nope")
    assert r.returncode == 1 and len(calls) == 1 and error in r.stderr


def test_it_finds_every_image_in_use(tmp_path):
    r, calls = pull(tmp_path, [])
    got = {c.removeprefix("pull -q ") for c in calls}
    assert r.returncode == 0
    assert {i.split(":")[0] for i in got} == {"caddy", "node", "python"}
    assert not any("$" in i for i in got)
    tag = next(i for i in got if i.startswith("caddy"))
    assert f"CADDY={tag}\n" in (ROOT / "deploy" / "pokerlab.sh").read_text()
