"""Playable Kuhn poker: hidden information, exact values, training, storage and the API."""

from __future__ import annotations

import inspect
import io
import json
import random
import sqlite3
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from pokerlab import decisions
from pokerlab import storage as S
from pokerlab.api.app import create_app
from pokerlab.cfr import agents as A
from pokerlab.cfr import evaluate, play, training
from pokerlab.cfr.solvers import ALGORITHMS

from .helpers import CLIENT

OTHER = {"X-PokerLab-Client": "z" * 43}
PRESETS = A.presets()


# ---------------------------------------------------------------------- hidden information


class Spy(A.Agent):
    """Records everything an agent is ever told."""

    def act(self, *args):
        self.seen.append(args)  # type: ignore[attr-defined]
        return super().act(*args)


def spy(ref: str) -> Spy:
    a = PRESETS[ref]
    s = Spy(a.ref, a.label, a.note, a.bet)
    object.__setattr__(s, "seen", [])
    return s


def test_an_agent_is_told_only_its_own_card_and_the_betting():
    assert list(inspect.signature(A.Agent.act).parameters) == ["self", "infoset", "u"]
    agent = spy("fixed:random")
    g, rng = play.KuhnGame(agent, seed=5), random.Random(1)
    for _ in range(300):
        agent.seen.clear()
        g.deal()
        while not g.over:
            g.act(rng.choice("pb"))
        own = play.NAMES[g.cards[1 - g.hero]]
        for infoset, u in agent.seen:
            card, history = infoset.split(":")
            assert card == own and g.history.startswith(history) and 0 <= u < 1


def test_the_agents_choice_does_not_depend_on_the_players_card():
    """Same agent card, same betting, same random numbers: the other card changes nothing."""
    for seat in (0, 1):
        for own in range(3):
            for seed in range(20):
                played = set()
                for other in {0, 1, 2} - {own}:
                    g = play.KuhnGame(PRESETS["fixed:random"], seed=0)
                    g.hand_number, g.hero, g.history = 1, 1 - seat, "" if seat == 0 else "p"
                    g.cards = (own, other) if seat == 0 else (other, own)
                    g.rng = random.Random(seed)
                    g._opponent()
                    played.add(g.history)
                assert len(played) == 1


def test_a_decision_row_does_not_depend_on_the_hidden_card_and_has_no_result():
    for action in "pb":
        rows = []
        for hidden in (0, 2):  # the player holds the queen; the opponent the jack or the king
            g = play.KuhnGame(PRESETS["exact"], seed=0)
            g.id, g.hand_number, g.hero, g.cards, g.history = "g", 1, 1, (hidden, 1), "b"
            row, outcome = g.act(action)
            assert outcome is not None
            rows.append({k: v for k, v in row.items() if k != "t"})
        assert rows[0] == rows[1]
        assert not {"net", "opponent_card", "showdown", "result"} & set(
            json.dumps(rows[0]).split('"')
        )


def test_the_player_sees_the_other_card_only_after_a_showdown():
    g, rng = play.KuhnGame(PRESETS["fixed:random"], seed=2), random.Random(3)
    folds = showdowns = 0
    for _ in range(300):
        g.deal()
        while not g.over:
            v = g.view()
            assert v["result"] is None and v["review"] is None
            assert "opponent_card" not in json.dumps(v)
            g.act(rng.choice("pb"))
        r = g.view()["result"]
        if g.history[-2:] in ("pp", "bb"):
            showdowns += 1
            assert r["opponent_card"] == play.NAMES[g.cards[1 - g.hero]]
        else:
            folds += 1
            assert r["opponent_card"] is None
    assert folds > 30 and showdowns > 30


# ---------------------------------------------------------------------- values


@pytest.mark.parametrize("ref", ["fixed:random", "exact", "preset:cfr-10", "fixed:rock"])
def test_decision_values_match_a_hand_calculation(ref):
    """The two decisions facing a bet, worked out by hand from Bayes' rule."""
    bet = PRESETS[ref].bet
    profile = PRESETS[ref].profile()
    second = A.action_values(profile, 1)
    first = A.action_values(profile, 0)
    for c, name in enumerate("JQK"):
        others = [o for o in range(3) if o != c]
        # Second, facing a bet: the opponent holds o with odds P(they bet o).
        w = [bet[f"{'JQK'[o]}:"] for o in others]
        if sum(w):
            call = sum(x * (2 if c > o else -2) for x, o in zip(w, others, strict=True)) / sum(w)
            assert second[f"{name}:b"] == pytest.approx((-1, call))
        else:
            assert f"{name}:b" not in second
        # First, checked, facing a bet.
        w = [bet[f"{'JQK'[o]}:p"] for o in others]
        if sum(w):
            call = sum(x * (2 if c > o else -2) for x, o in zip(w, others, strict=True)) / sum(w)
            assert first[f"{name}:pb"] == pytest.approx((-1, call))
        # First to act, betting: they call with probability bet[o:b], otherwise fold.
        b = sum(q * (2 if c > o else -2) + (1 - q) for o in others for q in [bet[f"{'JQK'[o]}:b"]])
        assert first[f"{name}:"][1] == pytest.approx(b / 2)


def test_playing_the_best_value_wins_what_the_best_response_wins():
    """Always taking the action recommended earns exactly the best-response value."""
    t = A.tree()
    for a in PRESETS.values():
        for player in (0, 1):
            values = A.action_values(a.profile(), player)
            mine = a.profile()
            for i in t.infosets:
                if i.player == player and i.key in values:
                    v = values[i.key]
                    mine[i.index] = [1.0, 0.0] if v[0] >= v[1] else [0.0, 1.0]
            got = evaluate.expected_value(t, mine) * (1 if player == 0 else -1)
            assert got == pytest.approx(evaluate.best_response(t, a.profile(), player)[0])


def test_the_equilibrium_never_gives_anything_up_against_itself():
    low_high = A.equilibrium_bets()
    exact = PRESETS["exact"]
    for player in (0, 1):
        for key, (p, b) in A.action_values(exact.profile(), player).items():
            if 0 < exact.bet[key] < 1:
                assert p == pytest.approx(b), key  # mixing needs indifference
            assert low_high[key][0] - 1e-12 <= exact.bet[key] <= low_high[key][1] + 1e-12
    assert exact.view()["exploitability"] == pytest.approx(0, abs=1e-12)
    assert exact.view()["value"] == pytest.approx(-1 / 18)


def test_a_match_agrees_with_the_exact_result_and_repeats():
    a, b = PRESETS["exact"], PRESETS["fixed:random"]
    m = play.match(a, b, 40_000, seed=3)
    assert m["low"] < m["exact"] < m["high"]
    assert m == play.match(a, b, 40_000, seed=3) != play.match(a, b, 40_000, seed=4)
    assert m["series"][-1] == [40_000, pytest.approx(m["mean"] * 40_000)]
    assert play.match(b, a, 2, 1)["exact"] == pytest.approx(-m["exact"])
    for bad in (0, 3, play.MAX_MATCH_HANDS + 2):
        with pytest.raises(ValueError):
            play.match(a, b, bad, 1)


def test_match_intervals_cover_the_exact_result():
    a, b = PRESETS["fixed:maniac"], PRESETS["exact"]
    runs = [play.match(a, b, 1000, seed) for seed in range(200)]
    covered = sum(m["low"] <= m["exact"] <= m["high"] for m in runs)
    assert 180 <= covered <= 199  # 95% of 200, within 3 standard errors


# ---------------------------------------------------------------------- training


def test_checkpoints():
    assert training.checkpoints(1) == [1]
    assert training.checkpoints(10) == [1, 2, 5, 10]
    assert training.checkpoints(300) == [1, 2, 5, 10, 20, 50, 100, 200, 300]


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_training_is_reproducible_and_a_checkpoint_is_a_shorter_run(algorithm):
    def runs(n):
        return [
            {k: v for k, v in c.items() if k != "seconds"} for c in training.train(algorithm, n, 7)
        ]

    long = runs(500)
    assert long == runs(500)
    assert long[: len(training.checkpoints(100))] == runs(100)
    last = long[-1]
    agent = A.Agent("x", "x", "", last["bet"])
    assert agent.view()["exploitability"] == pytest.approx(last["exploitability"])


def test_bad_training_requests():
    for args in (("nope", 10, 1), ("cfr", 0, 1), ("cfr", 20_001, 1), ("cfr", 10, -1)):
        with pytest.raises(ValueError):
            list(training.train(*args))


def wait(get, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = get()
        if r["status"] not in training.ACTIVE:
            return r
        time.sleep(0.02)
    raise AssertionError("still running")


def test_runs_are_private_stoppable_and_bounded():
    runs = training.TrainingRuns()
    r = runs.start("ana", "outcome", 500_000, 1)
    assert runs.get(r["id"], "bo") is None and runs.stop(r["id"], "bo") is None
    with pytest.raises(training.Busy):
        runs.start("ana", "cfr", 10, 1)
    waiting = runs.start("bo", "cfr", 10, 1)
    while not runs.get(r["id"], "ana")["checkpoints"]:
        time.sleep(0.01)
    stopped = runs.stop(r["id"], "ana")
    assert stopped["status"] == "stopped" and stopped["checkpoints"]
    assert wait(lambda: runs.get(waiting["id"], "bo"))["status"] == "done"
    for seed in range(training.KEEP + 3):
        done = runs.start("ana", "cfr", 1, seed)["id"]
        wait(lambda i=done: runs.get(i, "ana"))
    assert sum(x.owner == "ana" for x in runs._runs.values()) <= training.KEEP
    runs.shutdown()


def test_a_run_that_takes_too_long_is_stopped():
    runs = training.TrainingRuns(max_seconds=0.05)
    r = runs.start("ana", "outcome", 500_000, 1)
    assert wait(lambda: runs.get(r["id"], "ana"))["status"] == "stopped"


# ---------------------------------------------------------------------- the API


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "pokerlab.sqlite3")


@pytest.fixture
def c(db_path):
    app = create_app(progress=S.ProgressStore(db_path), allow_seed=True)
    with TestClient(app, headers=CLIENT) as client:
        yield client
    app.state.kuhn_runs.shutdown()


@pytest.fixture
def auth(c):
    key = c.post("/api/profiles", json={"name": "Ana"}).json()["key"]
    return {"Authorization": f"Bearer {key}"}


def play_hands(c, auth, hands=20, opponent="fixed:random", seed=1):
    rng = random.Random(seed)
    g = c.post("/api/kuhn/games", json={"opponent": opponent, "seed": seed}, headers=auth).json()
    moves = net = 0
    for k in range(hands):
        if k:
            g = c.post(f"/api/kuhn/games/{g['id']}/hands", headers=auth).json()
        while g["legal"]:
            body = {"action": rng.choice("pb")}
            g = c.post(f"/api/kuhn/games/{g['id']}/actions", json=body, headers=auth).json()
            assert g["saved"] is bool(auth)
            moves += 1
        net += g["result"]["net"]
        assert g["net"] == net
    return g, moves, net


def test_play_is_logged_apart_from_holdem_and_exported(c, auth, db_path):
    g, moves, net = play_hands(c, auth)
    s = c.get("/api/kuhn/summary", headers=auth).json()
    assert (s["hands"], s["decisions"], s["net"]) == (20, moves, net)
    assert sum(x["decisions"] for x in s["infosets"]) == moves
    assert s["opponents"] == [{"label": "Random", "hands": 20, "net": net}]
    log = c.get("/api/profile/decisions", headers=auth).json()
    assert (log["decisions"], log["hands"], log["kuhn_decisions"]) == (0, 0, moves)
    assert c.get("/api/profile/hands", headers=auth).json()["hands"] == []

    z = zipfile.ZipFile(io.BytesIO(c.get("/api/profile/decisions/export", headers=auth).content))
    read = lambda n: [json.loads(x) for x in z.read(n).splitlines()]  # noqa: E731
    assert not any(read(f"decisions.{s}.jsonl") for s in decisions.SPLITS)
    split = decisions.split_of(g["id"])
    rows, outcomes = read(f"kuhn_decisions.{split}.jsonl"), read(f"kuhn_outcomes.{split}.jsonl")
    assert len(rows) == moves and len(outcomes) == 20
    assert {r["hand_id"] for r in rows} <= {o["hand_id"] for o in outcomes}
    assert not any("net" in r or "opponent_card" in r for r in rows)
    other = next(s for s in decisions.SPLITS if s != split)
    assert not read(f"kuhn_decisions.{other}.jsonl")


def test_play_without_a_profile_works_and_says_it_is_not_saved(c):
    play_hands(c, {}, hands=3)


def test_rules_and_ownership(c, auth):
    g = c.post("/api/kuhn/games", json={"opponent": "exact", "seed": 1}).json()
    url = f"/api/kuhn/games/{g['id']}"
    assert c.get(url, headers=OTHER).status_code == 404
    assert c.post(f"{url}/actions", json={"action": "p"}, headers=OTHER).status_code == 404
    assert c.post(f"{url}/hands").status_code == 409  # in progress
    assert c.post(f"{url}/actions", json={"action": "raise"}).status_code == 422
    while g["legal"]:
        g = c.post(f"{url}/actions", json={"action": "p"}).json()
    assert c.post(f"{url}/actions", json={"action": "p"}).status_code == 409
    for ref in ("nobody", "run:x@1", "run:", "@"):
        assert c.post("/api/kuhn/games", json={"opponent": ref}).status_code == 404
    assert c.post("/api/kuhn/games", json={"opponent": "saved:x@1"}).status_code == 401


def test_train_save_load_play_and_compare(c, auth, db_path):
    r = c.post("/api/kuhn/runs", json={"algorithm": "cfr", "iterations": 100, "seed": 1}).json()
    assert c.get(f"/api/kuhn/runs/{r['id']}", headers=OTHER).status_code == 404
    r = wait(lambda: c.get(f"/api/kuhn/runs/{r['id']}").json())
    assert r["status"] == "done"
    saved = c.post("/api/kuhn/strategies", json={"run": r["id"]}, headers=auth).json()
    assert saved["new"] and saved["strategy"]["checkpoints"] == r["checkpoints"]
    again = c.post("/api/kuhn/strategies", json={"run": r["id"]}, headers=auth).json()
    assert not again["new"]

    # A server started later, with the run gone from memory, still has it.
    with TestClient(create_app(progress=S.ProgressStore(db_path)), headers=CLIENT) as later:
        (s,) = later.get("/api/kuhn/strategies", headers=auth).json()["strategies"]
        ref = f"saved:{s['id']}@100"
        game = {"opponent": ref}
        assert later.post("/api/kuhn/games", json=game, headers=auth).status_code == 201
        body = {"agents": [ref, "exact", "fixed:random"]}
        out = later.post("/api/kuhn/compare", json=body, headers=auth).json()
        reached = r["checkpoints"][-1]["exploitability"]
        assert out["agents"][0]["exploitability"] == pytest.approx(reached)
        m = out["matrix"]
        for i in range(3):
            for j in range(3):
                assert m[i][j] == pytest.approx(-m[j][i])  # zero sum
        assert m[1][0] >= -1e-12 and m[1][2] > 0  # an equilibrium never loses on average
        stranger = later.post("/api/profiles", json={"name": "Bo"}).json()["key"]
        theirs = {"Authorization": f"Bearer {stranger}"}
        assert later.post("/api/kuhn/games", json=game, headers=theirs).status_code == 404
        assert later.delete(f"/api/kuhn/strategies/{s['id']}", headers=theirs).status_code == 404
        body = {"a": ref, "b": "fixed:random", "hands": 1000, "seed": 1}
        assert later.post("/api/kuhn/match", json=body, headers=auth).json()["hands"] == 1000
        assert later.delete(f"/api/kuhn/strategies/{s['id']}", headers=auth).status_code == 204
        assert later.get("/api/kuhn/strategies", headers=auth).json()["strategies"] == []


def test_training_is_validated_and_off_with_the_lab(c, tmp_path):
    for bad in ({"iterations": 20_001}, {"iterations": 0}, {"algorithm": "x"}, {"seed": -1}):
        body = {"algorithm": "cfr", "iterations": 10, "seed": 1} | bad
        assert c.post("/api/kuhn/runs", json=body).status_code == 422
    app = create_app(progress=S.ProgressStore(str(tmp_path / "x.sqlite3")), lab_enabled=False)
    with TestClient(app, headers=CLIENT) as off:
        body = {"algorithm": "cfr", "iterations": 10}
        assert off.post("/api/kuhn/runs", json=body).status_code == 503


# ---------------------------------------------------------------------- storage


def test_a_schema_3_database_gains_kuhn_poker_and_keeps_its_records(tmp_path):
    path = str(tmp_path / "p.sqlite3")
    store = S.ProgressStore(path)
    _, p = store.create_profile("Ana")
    row = {"id": "h1-0", "hand_id": "h1", "t": 1.0, "split": "training", "data": "kept"}
    store.log_decisions(p, [row])
    store.close()
    con = sqlite3.connect(path)  # back to what version 3 looked like
    con.executescript(
        "DROP TABLE kuhn_hands; DROP TABLE kuhn_strategies;"
        "ALTER TABLE decision_log DROP COLUMN game;"
        "UPDATE meta SET value = '3' WHERE key = 'schema_version';"
    )
    con.close()
    store = S.ProgressStore(path)
    assert list(store.iter_decisions(p, "training")) == [row]
    assert list(store.iter_decisions(p, "training", "kuhn")) == []
    assert list(store.iter_kuhn_hands(p)) == [] and store.strategies(p) == []
    store.close()


def test_a_repeated_row_adds_nothing_and_strategies_are_bounded(tmp_path, monkeypatch):
    store = S.ProgressStore(str(tmp_path / "p.sqlite3"))
    _, p = store.create_profile("Ana")
    g = play.KuhnGame(PRESETS["fixed:passive"], seed=1)
    g.deal()
    row, outcome = g.act("b")  # they always fold
    assert outcome["net"] == 1
    assert store.log_decisions(p, [row], outcome) == 1
    assert store.log_decisions(p, [row], outcome) == 0
    assert len(list(store.iter_kuhn_hands(p))) == 1
    monkeypatch.setattr(S, "MAX_STRATEGIES", 1)
    assert store.save_strategy(p, {"id": "a", "t": 1})
    assert not store.save_strategy(p, {"id": "a", "t": 1})
    with pytest.raises(S.QuotaExceeded):
        store.save_strategy(p, {"id": "b", "t": 2})
    store.close()
