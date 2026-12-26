"""HTTP endpoints for hand reviews and training."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from pokerlab.api.app import create_app
from pokerlab.api.owner import owner_of
from pokerlab.coach import training as T

from .helpers import CLIENT, client_key


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(T, "ITERATIONS", 600)
    monkeypatch.setattr(T, "FILTER_ITERATIONS", 300)
    T._generate.cache_clear()
    return TestClient(create_app(allow_seed=True), headers=CLIENT)


def play_a_hand(client, sid, policy="call"):
    state = client.post(f"/api/sessions/{sid}/hands").json()["state"]
    while state["status"] == "in_hand":
        legal = state["legal"]
        action = "check" if legal["can_check"] else policy
        state = client.post(f"/api/sessions/{sid}/actions", json={"action": action}).json()["state"]
    return state


def test_review_of_a_finished_hand(client):
    sid = client.post("/api/sessions", json={"seed": 3}).json()["state"]["session_id"]
    assert client.get(f"/api/sessions/{sid}/hands/1/review").status_code == 404
    for _ in range(6):  # some hands end before the human acts (the bot folds)
        state = play_a_hand(client, sid)
        n = state["hand_number"]
        r = client.get(f"/api/sessions/{sid}/hands/{n}/review")
        assert r.status_code == 200
        review = r.json()
        assert review["hand_number"] == n
        assert isinstance(review["verdict"], str) and review["verdict"]
        for d in review["decisions"]:
            assert d["grade"] in ("good", "close", "questionable", "mistake", "ungraded")
            assert d["spot_data"]["hero"] == "".join(d["hole"])
        if review["decisions"]:
            break
    assert review["decisions"], "expected at least one graded decision in six hands"
    # An older hand is no longer reviewable once a newer one finishes.
    play_a_hand(client, sid)
    assert client.get(f"/api/sessions/{sid}/hands/{n}/review").status_code == 404


def test_review_is_not_available_mid_hand(client):
    sid = client.post("/api/sessions", json={"seed": 5}).json()["state"]["session_id"]
    for _ in range(10):
        state = client.post(f"/api/sessions/{sid}/hands").json()["state"]
        if state["status"] == "in_hand":
            break
        # the bot ended the hand immediately; try the next one
    n = state["hand_number"]
    assert client.get(f"/api/sessions/{sid}/hands/{n}/review").status_code == 404


def test_review_never_contains_the_opponents_unshown_cards(client):
    sid = client.post("/api/sessions", json={"seed": 11}).json()["state"]["session_id"]
    for _ in range(8):
        state = play_a_hand(client, sid, policy="fold")
        n = state["hand_number"]
        review = client.get(f"/api/sessions/{sid}/hands/{n}/review").json()
        shown = state["players"][1]["hole"]
        if shown is None and review["decisions"]:
            # The opponent's cards were never shown; they must not appear anywhere.
            blob = json.dumps(review)
            hidden = _hidden_cards(client, sid)
            assert hidden and not any(f'"{c}"' in blob for c in hidden)
            return
    pytest.skip("no folded hand with a decision in this seed")


def _hidden_cards(client, sid):
    # Reach into the server's store (test only) to learn the cards the player never saw.
    session = client.app.state.sessions.get(sid, owner_of(client_key()))
    return [c.code for c in session.hand.players[1].hole]


def test_training_scenario_and_answer(client):
    r = client.get("/api/training/scenario", params={"difficulty": "beginner",
                                                     "concept": "pot_odds", "seed": 9})  # fmt: skip
    assert r.status_code == 200
    s = r.json()
    assert s["id"] == "v3.beginner.pot_odds.9" and len(s["choices"]) == 2
    assert "ev" not in json.dumps(s["choices"])
    a = client.post("/api/training/answer", json={"id": s["id"], "choice": "fold"})
    assert a.status_code == 200
    body = a.json()
    assert body["choice"] == "fold" and len(body["alternatives"]) == 2
    assert (
        client.post("/api/training/answer", json={"id": s["id"], "choice": "x"}).status_code == 400
    )
    assert (
        client.post("/api/training/answer", json={"id": "v9.x", "choice": "fold"}).status_code
        == 400
    )


def test_training_rejects_unknown_options(client):
    url = "/api/training/scenario"
    assert client.get(url, params={"difficulty": "expert"}).status_code == 422
    assert client.get(url, params={"concept": "luck"}).status_code == 422


def test_practice_a_spot_from_a_review(client):
    spot = {
        "hero": "9h8h",
        "board": "Th7c2h",
        "actions": [["raise", 25], ["call", None], ["check", None], ["bet", 30]],
        "button": 1,
        "stacks": [1000, 1000],
        "blinds": [5, 10],
    }
    r = client.post("/api/training/practice", json={"spot": spot, "difficulty": "advanced"})
    assert r.status_code == 200
    s = r.json()
    assert s["id"].startswith("spot.") and s["hero"] == ["9h", "8h"]
    a = client.post("/api/training/answer", json={"id": s["id"], "choice": "call"})
    assert a.status_code == 200 and a.json()["analysis"]["chosen"] == "call"
    bad = {**spot, "board": "Th7c2h5d"}
    assert client.post("/api/training/practice", json={"spot": bad}).status_code == 400


def test_reviews_compute_one_at_a_time_across_games(monkeypatch):
    """Reviews are CPU-bound; computing them one at a time keeps game requests (which
    share the process) from waiting behind many at once. Load-test result, v0.5.0."""
    import threading
    import time

    from pokerlab.coach import review as R

    running, peak, lock = 0, 0, threading.Lock()

    def slow(hand, *args, **kw):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return {"hand_number": hand.number}

    monkeypatch.setattr(R, "build_review", slow)
    coaches = [R.HandCoach(0, 1, 5, 10) for _ in range(4)]
    hands = [R._Hand(i, (1000, 1000), 0) for i in range(4)]
    out: list = [None] * 4

    def go(i):
        out[i] = coaches[i].review_hand(hands[i])

    threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 1
    assert [o["hand_number"] for o in out] == [0, 1, 2, 3]
