"""What outlives a session: an interrupted match, and what the opponent learned."""

import json
import random

import pytest
from fastapi.testclient import TestClient

from pokerlab import storage as S
from pokerlab.ai.adaptation import NEUTRAL, compute_adjustments
from pokerlab.ai.player_model import CARRY, MIN_OPPORTUNITIES, PlayerModel, recall
from pokerlab.api.app import create_app
from pokerlab.decisions import split_of
from pokerlab.engine import Action
from pokerlab.session import HeadsUpSession, SessionConfig, SessionStateError, SessionStatus

from .helpers import CLIENT


def play(hands, choose, session="s", seed=1, difficulty="beginner"):
    """Saved records of ``hands`` hands with the player acting by ``choose(legal)``."""
    out, n = [], 0
    while len(out) < hands:
        n += 1
        s = HeadsUpSession(SessionConfig(difficulty=difficulty), seed=seed * 1000 + n)
        while s.status == SessionStatus.WAITING and len(out) < hands:
            s.start_hand()
            while s.status == SessionStatus.IN_HAND:
                s.act(choose(s.hand.legal_actions()))
            rec = json.loads(json.dumps(s.hand_record(s.hand_number)))
            out.append({**rec, "id": f"{session}-{len(out)}", "session": session})
    return out


def folder(legal):
    return Action.check() if legal.can_check else Action.fold()


FOLDS = play(120, folder)


def test_recall_halves_the_evidence_and_keeps_the_rates():
    live = PlayerModel()
    for r in FOLDS:
        live.observe([type("E", (), {"type": e["type"], "data": e})() for e in r["events"]], 0)
    old = recall(FOLDS)
    assert (old.hands, old.remembered) == (0, 120)
    for key, stat in live.stats.items():
        assert old.stats[key].opportunities == pytest.approx(CARRY * stat.opportunities)
        assert old.stats[key].count == pytest.approx(CARRY * stat.count)


def test_a_clear_tendency_carries_over_but_a_small_sample_does_not():
    assert compute_adjustments(recall(FOLDS), 1.0) != NEUTRAL
    few = recall(FOLDS[: int(MIN_OPPORTUNITIES) - 1])
    assert compute_adjustments(few, 1.0) == NEUTRAL
    assert compute_adjustments(recall([]), 1.0) == NEUTRAL


def test_recall_ignores_hidden_cards_and_damaged_records():
    changed = [{**r, "hero_cards": ["As", "Ah"], "opponent_cards": {"1": None}} for r in FOLDS]
    assert recall(changed).snapshot() == recall(FOLDS).snapshot()
    broken = [{}, {"events": None, "hero": 0}, {"events": [{}], "hero": 0}, *FOLDS]
    assert recall(broken).remembered == 120


@pytest.fixture
def server(tmp_path):
    db = S.ProgressStore(str(tmp_path / "p.sqlite3"))
    with TestClient(create_app(progress=db, allow_seed=True), headers=CLIENT) as c:
        key = c.post("/api/profiles", json={"name": "x"}).json()["key"]
        yield c, {"Authorization": f"Bearer {key}"}


def test_only_the_players_own_training_hands_are_recalled(server):
    c, auth = server
    names = {split_of(f"s{i}"): f"s{i}" for i in range(200)}
    for split in ("training", "evaluation"):
        hands = [{**r, "id": f"{split}-{i}", "session": names[split]} for i, r in enumerate(FOLDS)]
        for i in range(0, 120, 40):
            r = c.post("/api/profile/hands", json={"hands": hands[i : i + 40]}, headers=auth)
            assert r.json()["added"] == 40, r.json()
    new = {"difficulty": "advanced"}
    mine = c.post("/api/sessions", json=new, headers=auth).json()["state"]["opponent_model"]
    assert (mine["remembered"], mine["hands"]) == (120, 0) and mine["adjustments"]
    for headers in ({}, {"Authorization": "Bearer nobody"}):
        r = c.post("/api/sessions", json=new, headers=headers)
        assert r.json()["state"]["opponent_model"]["remembered"] == 0


def test_expert_does_not_change_with_the_players_history():
    def moves(records):
        s = HeadsUpSession(SessionConfig(difficulty="expert"), seed=5)
        s.recall(records)
        s.start_hand()
        while s.status == SessionStatus.IN_HAND:
            legal = s.hand.legal_actions()
            s.act(Action.check() if legal.can_check else Action.call())
        assert not s.view()["opponent_model"]["adapts"]
        return [(e.type, str(e.data)) for e in s.hand.events]

    assert moves(FOLDS) == moves([])


@pytest.mark.parametrize("level", ["beginner", "intermediate", "advanced", "expert"])
def test_a_match_continues_after_the_server_is_lost(level):
    match = {"stacks": [700, 1300], "button": 1, "hand_number": 6}
    body = {"difficulty": level, "resume": match, "seed": 3}
    with TestClient(create_app(progress=S.ProgressStore(":memory:"), allow_seed=True)) as c:
        c.headers.update(CLIENT)
        s = c.post("/api/sessions", json=body).json()["state"]
        assert (s["hand_number"], s["button"], s["status"]) == (6, 1, "waiting")
        s = c.post(f"/api/sessions/{s['session_id']}/hands").json()["state"]
        assert (s["hand_number"], s["button"]) == (7, 0)
        rng = random.Random(1)
        for _ in range(400):
            if s["status"] == "game_over":
                break
            path = f"/api/sessions/{s['session_id']}"
            if s["status"] == "waiting":
                assert sum(p["stack"] for p in s["players"]) == 2000
                s = c.post(f"{path}/hands").json()["state"]
                continue
            legal = s["legal"]
            move = {"action": "check" if legal["can_check"] else "call"}
            if legal["can_raise"] and rng.random() < 0.3:
                move = {"action": legal["raise_type"], "amount": legal["max_raise_to"]}
            s = c.post(f"{path}/actions", json=move).json()["state"]
        assert s["status"] == "game_over" and s["winner"] in (0, 1)
        assert sorted(p["stack"] for p in s["players"]) == [0, 2000]


@pytest.mark.parametrize(
    "change",
    [
        {"stacks": [700, 1301]},
        {"stacks": [0, 2000]},
        {"stacks": [-100, 2100]},
        {"stacks": [2000]},
        {"button": 2},
        {"hand_number": 0},
    ],
)
def test_an_impossible_match_is_refused(server, change):
    c, _ = server
    match = {"stacks": [700, 1300], "button": 1, "hand_number": 6, **change}
    assert c.post("/api/sessions", json={"resume": match}).status_code == 422


def test_a_match_under_way_cannot_be_replaced():
    s = HeadsUpSession(SessionConfig(), seed=1)
    s.start_hand()
    with pytest.raises(SessionStateError):
        s.resume([700, 1300], 0, 3)
