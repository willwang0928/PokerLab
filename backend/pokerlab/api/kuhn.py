"""Kuhn poker endpoints: agents, training runs, saved strategies, comparison and play.

An agent is named by a reference: a preset (``exact``, ``fixed:random``, ...), a checkpoint
of a training run still in memory (``run:<id>@<iterations>``) or of a saved one
(``saved:<id>@<iterations>``).
"""

from __future__ import annotations

import hashlib
import logging
import math
import sqlite3
import time
from collections.abc import Callable
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field, StrictInt

from ..cfr import training
from ..cfr.agents import Agent, compare, equilibrium_bets, presets
from ..cfr.play import MAX_MATCH_HANDS, IllegalMove, KuhnGame, match
from ..cfr.solvers import ALGORITHMS
from ..decisions import wilson
from ..storage import ProfileNotFound, QuotaExceeded, StorageUnavailable
from .owner import require_owner
from .store import SessionStore, StoreFull

log = logging.getLogger(__name__)

STRATEGY_VERSION = 1
Ref = Field(min_length=1, max_length=120)


class TrainRequest(BaseModel):
    algorithm: Literal[ALGORITHMS]  # type: ignore[valid-type]
    iterations: StrictInt = Field(ge=1)
    seed: StrictInt = Field(1, ge=0, le=training.MAX_SEED)


class GameRequest(BaseModel):
    opponent: str = Ref
    seed: StrictInt | None = Field(None, ge=0, le=training.MAX_SEED)


class MoveRequest(BaseModel):
    action: Literal["p", "b"]


class SaveRequest(BaseModel):
    run: str = Field(min_length=1, max_length=64)


class CompareRequest(BaseModel):
    agents: list[str] = Field(min_length=1, max_length=8)


class MatchRequest(BaseModel):
    a: str = Ref
    b: str = Ref
    hands: StrictInt = Field(10_000, ge=2, le=MAX_MATCH_HANDS)
    seed: StrictInt = Field(1, ge=0, le=training.MAX_SEED)


def summary(rows: list[dict[str, Any]], hands: list[dict[str, Any]]) -> dict[str, Any]:
    """The player's record: betting frequencies beside the equilibrium range, the average
    value given up, and results by opponent."""
    by_set: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_set.setdefault(r["infoset"], []).append(r)
    sets = []
    for key, (low, high) in equilibrium_bets().items():
        mine = by_set.get(key, [])
        if not mine:
            continue
        bets = sum(r["action"] in ("bet", "call") for r in mine)
        ci = wilson(bets, len(mine))
        sets.append(
            {
                "infoset": key,
                "decisions": len(mine),
                "bet_rate": bets / len(mine),
                "low": ci[0],
                "high": ci[1],
                "equilibrium": [low, high],
                "ev_loss": math.fsum(r["estimates"]["ev_loss"] for r in mine) / len(mine),
            }  # fmt: skip
        )
    opponents: dict[str, dict[str, Any]] = {}
    for h in hands:
        o = h["opponent"]
        e = opponents.setdefault(o["ref"], {"label": o["label"], "hands": 0, "net": 0})
        e["hands"] += 1
        e["net"] += h["net"]
    return {
        "decisions": len(rows),
        "hands": len(hands),
        "net": sum(h["net"] for h in hands),
        "ev_loss_per_hand": (
            math.fsum(r["estimates"]["ev_loss"] for r in rows) / len(hands) if hands else None
        ),
        "infosets": sets,
        "opponents": sorted(opponents.values(), key=lambda e: -e["hands"]),
    }


def add_kuhn_routes(
    app: FastAPI,
    lim: Callable[[str], list],
    progress: Callable[[], Any],
    authed: Callable[[str | None], tuple[Any, Any]],
    allow_seed: bool,
    lab_on: list,
) -> training.TrainingRuns:
    runs = training.TrainingRuns()
    games = SessionStore()
    app.state.kuhn_runs = runs

    def at(run: dict[str, Any], ref: str, iterations: str) -> Agent:
        for c in run["checkpoints"]:
            if str(c["iterations"]) == iterations:
                n = c["iterations"]
                label = f"{run['algorithm']} · {n:,}"
                note = f"{run['algorithm']}, {n:,} training iterations, seed {run['seed']}"
                return Agent(ref, label, note, c["bet"])
        raise HTTPException(status_code=404, detail="That training checkpoint does not exist")

    def resolve(ref: str, owner: str, authorization: str | None) -> Agent:
        if ref in presets():
            return presets()[ref]
        kind, _, rest = ref.partition(":")
        name, _, iterations = rest.partition("@")
        if kind == "run":
            run = runs.get(name, owner)
            if run is not None:
                return at(run, ref, iterations)
        elif kind == "saved":
            db, profile = authed(authorization)
            for s in db.strategies(profile):
                if s["id"] == name:
                    return at(s, ref, iterations)
        raise HTTPException(status_code=404, detail="That opponent is not available any more")

    @app.get("/api/kuhn/info", dependencies=lim("lab_read"))
    def kuhn_info() -> dict:
        return {
            "agents": [a.view() for a in presets().values()],
            "algorithms": [
                {
                    "id": a,
                    "about": training.ABOUT[a],
                    "max_iterations": training.ITERATION_LIMITS[a],
                    "random": a in ("external", "outcome"),
                }
                for a in ALGORITHMS
            ],  # fmt: skip
            "equilibrium": {k: list(v) for k, v in equilibrium_bets().items()},
            "max_match_hands": MAX_MATCH_HANDS,
        }

    # ------------------------------------------------------------------ training

    @app.post("/api/kuhn/runs", status_code=202, dependencies=lim("kuhn_compute") + lab_on)
    def kuhn_train(req: TrainRequest, owner: str = Depends(require_owner)) -> dict:
        try:
            return runs.start(owner, req.algorithm, req.iterations, req.seed)
        except training.Busy as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    def _run(run: dict[str, Any] | None) -> dict[str, Any]:
        if run is None:
            raise HTTPException(status_code=404, detail="Training run not found")
        return run

    @app.get("/api/kuhn/runs/{run_id}", dependencies=lim("lab_read"))
    def kuhn_run(run_id: str, owner: str = Depends(require_owner)) -> dict:
        return _run(runs.get(run_id, owner))

    @app.delete("/api/kuhn/runs/{run_id}", dependencies=lim("lab_read"))
    def kuhn_stop(run_id: str, owner: str = Depends(require_owner)) -> dict:
        return _run(runs.stop(run_id, owner))

    @app.post(
        "/api/kuhn/runs/{run_id}/resume",
        status_code=202,
        dependencies=lim("kuhn_compute") + lab_on,
    )
    def kuhn_resume(run_id: str, owner: str = Depends(require_owner)) -> dict:
        """Continue a run that a restart interrupted. (DELETE discards it instead.)"""
        try:
            return _run(runs.resume(run_id, owner))
        except training.Busy as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except training.NotResumable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    # ------------------------------------------------------------------ saved strategies

    @app.get("/api/kuhn/strategies", dependencies=lim("profile"))
    def kuhn_strategies(authorization: str | None = Header(None)) -> dict:
        db, profile = authed(authorization)
        return {"strategies": db.strategies(profile)}

    @app.post("/api/kuhn/strategies", status_code=201, dependencies=lim("profile"))
    def kuhn_save(
        req: SaveRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> dict:
        """Save a finished or stopped run. Only results this server computed can be saved."""
        db, profile = authed(authorization)
        run = _run(runs.get(req.run, owner))
        if run["status"] in training.ACTIVE or not run["checkpoints"]:
            raise HTTPException(status_code=409, detail="There is nothing to save yet")
        reached = run["checkpoints"][-1]["iterations"]
        # Named by what determines it, so saving the same training twice keeps one copy.
        name = f"{STRATEGY_VERSION}:{run['algorithm']}:{run['iterations']}:{reached}:{run['seed']}"
        saved = {
            "v": STRATEGY_VERSION,
            "id": hashlib.sha256(name.encode()).hexdigest()[:24],
            "t": time.time() * 1000,
            **{k: run[k] for k in ("algorithm", "iterations", "seed", "checkpoints")},
        }
        try:
            new = db.save_strategy(profile, saved)
        except QuotaExceeded as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        return {"strategy": saved, "new": new}

    @app.delete("/api/kuhn/strategies/{strategy_id}", status_code=204, dependencies=lim("profile"))
    def kuhn_delete(strategy_id: str, authorization: str | None = Header(None)) -> Response:
        db, profile = authed(authorization)
        if not db.delete_strategy(profile, strategy_id):
            raise HTTPException(status_code=404, detail="No such strategy")
        return Response(status_code=204)

    # ------------------------------------------------------------------ comparison

    @app.post("/api/kuhn/compare", dependencies=lim("kuhn_compute"))
    def kuhn_compare(
        req: CompareRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> dict:
        return compare([resolve(r, owner, authorization) for r in req.agents])

    @app.post("/api/kuhn/match", dependencies=lim("kuhn_compute"))
    def kuhn_match(
        req: MatchRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> dict:
        a, b = (resolve(r, owner, authorization) for r in (req.a, req.b))
        try:
            return match(a, b, req.hands, req.seed)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    # ------------------------------------------------------------------ play

    @app.post("/api/kuhn/games", status_code=201, dependencies=lim("session_create"))
    def kuhn_new(
        req: GameRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> dict:
        if req.seed is not None and not allow_seed:
            raise HTTPException(status_code=400, detail="Seeded games are disabled on this server")
        game = KuhnGame(resolve(req.opponent, owner, authorization), req.seed)
        game.deal()
        try:
            games.add(game, owner)
        except StoreFull as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return game.view()

    def _game(game_id: str, owner: str) -> KuhnGame:
        game = games.get(game_id, owner)
        if game is None:
            raise HTTPException(status_code=404, detail="Game not found")
        return game

    @app.get("/api/kuhn/games/{game_id}", dependencies=lim("play"))
    def kuhn_game(game_id: str, owner: str = Depends(require_owner)) -> dict:
        game = _game(game_id, owner)
        with game.lock:
            return game.view()

    @app.post("/api/kuhn/games/{game_id}/hands", dependencies=lim("play"))
    def kuhn_deal(game_id: str, owner: str = Depends(require_owner)) -> dict:
        game = _game(game_id, owner)
        with game.lock:
            try:
                game.deal()
            except IllegalMove as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return game.view()

    @app.post("/api/kuhn/games/{game_id}/actions", dependencies=lim("play"))
    def kuhn_act(
        game_id: str,
        req: MoveRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> dict:
        game = _game(game_id, owner)
        with game.lock:
            try:
                row, outcome = game.act(req.action)
            except IllegalMove as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return {**game.view(), "saved": _save(row, outcome, authorization)}

    def _save(row: dict, outcome: dict | None, authorization: str | None) -> bool:
        """Saving never fails a move; the reply says whether the decision was kept."""
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return False
        try:
            db = progress()
            return db.log_decisions(db.profile(token.strip()), [row], outcome) == 1
        except (ProfileNotFound, StorageUnavailable, sqlite3.Error) as exc:
            log.warning("Kuhn decision not logged: %s: %s", type(exc).__name__, exc)
            return False

    @app.get("/api/kuhn/summary", dependencies=lim("profile"))
    def kuhn_summary(authorization: str | None = Header(None)) -> dict:
        db, profile = authed(authorization)
        rows = [
            r for s in ("training", "evaluation") for r in db.iter_decisions(profile, s, "kuhn")
        ]
        return summary(rows, list(db.iter_kuhn_hands(profile)))

    return runs
