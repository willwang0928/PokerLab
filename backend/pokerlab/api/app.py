"""FastAPI application exposing heads-up Hold'em sessions."""

from __future__ import annotations

import logging
import os
import random
import sqlite3
import tempfile
import threading
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import TypeAdapter, ValidationError

from .. import __version__
from ..analytics import DIFFICULTIES, analyze
from ..backup import AutoBackup
from ..coach import training
from ..coach.evaluation import evaluate_training
from ..coach.leaks import find_leaks
from ..coach.spot import Spot, SpotError
from ..decisions import SUMMARY_WINDOW, rows_of, split_of, tendencies, write_zip
from ..engine import Action, IllegalActionError
from ..equity import calculate_equity
from ..history import SUMMARY_VERSION, HistoryError, replay, summarize, validate_record
from ..lab import config as lab_config
from ..lab.config import LabConfig
from ..lab.jobs import Busy, LabJobs, NotResumable, OverBudget
from ..lab.strategies import STRATEGIES
from ..runs import RunStore
from ..session import HeadsUpSession, SessionConfig, SessionStateError
from ..storage import (
    Profile,
    ProfileNotFound,
    ProgressStore,
    QuotaExceeded,
    StorageUnavailable,
    default_path,
)
from . import ratelimit
from .kuhn import add_kuhn_routes
from .owner import require_owner
from .ratelimit import RateLimiter
from .schemas import (
    ActionRequest,
    AnswerRecord,
    AnswerRequest,
    CreateSessionRequest,
    DecisionRecord,
    EquityRequest,
    EquityResponse,
    HandUpload,
    LabRequest,
    PlayResponse,
    PracticeRequest,
    ProfileCreate,
    ProfileUpdate,
    RecordUpload,
    TrainingConcept,
    TrainingDifficulty,
)
from .store import SessionStore, StoreFull
from .web import SecurityHeaders, error_headers, mount_frontend

log = logging.getLogger(__name__)

# Hands the leak report looks at (the most recent ones).
LEAK_WINDOW = 2000
RECALL_HANDS = 500  # saved hands an opponent starts from; older ones have faded anyway
# Hands the performance analytics look at (the most recent ones, v0.4.8).
ANALYTICS_WINDOW = 20_000

_VALIDATORS = {"answers": TypeAdapter(AnswerRecord), "decisions": TypeAdapter(DecisionRecord)}


def create_app(
    store: SessionStore | None = None,
    allow_seed: bool | None = None,
    progress: ProgressStore | None = None,
    lab: LabJobs | None = None,
    rate_limit: RateLimiter | bool | None = None,
    lab_enabled: bool | None = None,
    runs: RunStore | None = None,
    static_dir: str | None = None,
) -> FastAPI:
    """Build the API.

    ``allow_seed`` (default: ``POKERLAB_ALLOW_SEED``) permits seeded games. ``progress`` is
    the progress database; by default it opens ``POKERLAB_DB`` (or
    ``POKERLAB_DATA_DIR/pokerlab.sqlite3``) the first time it is needed. ``lab`` runs
    Simulation Lab experiments (default: worker processes per ``POKERLAB_LAB_WORKERS``,
    started on the first experiment). ``rate_limit``: a :class:`RateLimiter`, ``False``
    for none, or ``None`` to follow ``POKERLAB_RATE_LIMIT``. ``lab_enabled`` (default:
    ``POKERLAB_LAB_ENABLED``, on) switches the Simulation Lab's endpoints off (503).
    ``static_dir`` (default: ``POKERLAB_STATIC_DIR``) is a built frontend to serve from
    the same origin (see :mod:`pokerlab.api.web`). ``runs`` keeps the checkpoints of
    experiments and training runs (default: a file beside the progress database).
    """
    lab_jobs = lab if lab is not None else LabJobs()
    owns_progress = progress is None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        nonlocal progress
        backups = AutoBackup.from_env()
        if backups is not None:
            _progress()  # opened (and migrated) before the first backup looks at it
            backups.start()
        checkpoints = runs if runs is not None else RunStore.beside_progress()
        if checkpoints is not None:
            lab_jobs.attach(checkpoints)
            kuhn_runs.attach(checkpoints)
        yield
        lab_jobs.shutdown()
        kuhn_runs.shutdown()
        if checkpoints is not None:
            checkpoints.close()
        if backups is not None:
            backups.stop()
        # Closing folds the write-ahead log into the database file. (A store passed in
        # belongs to the caller.)
        with progress_lock:
            if owns_progress and progress is not None:
                progress.close()
                progress = None

    app = FastAPI(title="PokerLab API", version=__version__, lifespan=lifespan)
    app.add_middleware(SecurityHeaders)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        # The client gets no internals. (Starlette re-raises the exception after this
        # response is sent, so uvicorn logs the traceback on the server.)
        return JSONResponse(
            status_code=500, content={"detail": "Internal server error"}, headers=error_headers()
        )

    app.state.lab = lab_jobs
    # Not ``store or ...``: an empty store is falsy because it defines __len__.
    sessions = store if store is not None else SessionStore()
    if allow_seed is None:
        allow_seed = os.getenv("POKERLAB_ALLOW_SEED", "").lower() in ("1", "true", "yes")
    app.state.sessions = sessions
    progress_lock = threading.Lock()

    # Per-IP request limits (off unless POKERLAB_RATE_LIMIT is set; see api.ratelimit).
    # (Compared with None, not by truth: an empty limiter is falsy because of __len__.)
    if rate_limit is None:
        rate_limit = RateLimiter() if ratelimit.enabled_by_env() else False
    limiter = rate_limit if isinstance(rate_limit, RateLimiter) else None
    app.state.rate_limit = limiter

    def lim(bucket: str) -> list:
        return [] if limiter is None else [Depends(limiter.dependency(bucket))]

    # The Simulation Lab can be switched off on a server (POKERLAB_LAB_ENABLED=0).
    if lab_enabled is None:
        lab_enabled = os.getenv("POKERLAB_LAB_ENABLED", "1").strip().lower() not in (
            "0", "false", "no", "off",
        )  # fmt: skip

    def _lab_available() -> None:
        if not lab_enabled:
            raise HTTPException(
                status_code=503, detail="The Simulation Lab is turned off on this server"
            )

    lab_on = [Depends(_lab_available)]

    def _progress() -> ProgressStore:
        nonlocal progress
        with progress_lock:
            if progress is None:
                progress = ProgressStore(default_path())
            app.state.progress = progress
            return progress

    @app.exception_handler(sqlite3.Error)
    @app.exception_handler(StorageUnavailable)
    async def _storage_failed(_: Request, exc: Exception) -> JSONResponse:
        # A database that fails after startup (disk full, I/O error, locked for too long)
        # is reported like storage that never opened: 503, which clients retry later.
        log.error("Progress storage error: %s: %s", type(exc).__name__, exc)
        return JSONResponse(status_code=503, content={"detail": "Progress storage is unavailable"})

    origins = os.getenv("POKERLAB_CORS_ORIGINS", "http://localhost:5173").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _get(session_id: str, owner: str) -> HeadsUpSession:
        # Someone else's game is reported exactly like a missing one.
        session = sessions.get(session_id, owner)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return session

    @app.get("/api/health")
    def health() -> dict[str, str]:
        storage = "ok" if _progress().available else "unavailable"
        return {
            "status": "ok",
            "version": __version__,
            "storage": storage,
            "lab": "on" if lab_enabled else "off",
        }

    # ------------------------------------------------------------------ progress

    def _authed(authorization: str | None) -> tuple[ProgressStore, Profile]:
        db = _progress()
        if not db.available:
            raise HTTPException(status_code=503, detail="Progress storage is unavailable")
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise HTTPException(status_code=401, detail="A profile key is required")
        try:
            return db, db.profile(token.strip())
        except ProfileNotFound as exc:
            raise HTTPException(status_code=401, detail="Unknown profile key") from exc
        except StorageUnavailable as exc:
            raise HTTPException(status_code=503, detail="Progress storage is unavailable") from exc

    @app.post("/api/profiles", status_code=201, dependencies=lim("profile_create"))
    def create_profile(req: ProfileCreate) -> dict:
        db = _progress()
        if not db.available:
            raise HTTPException(status_code=503, detail="Progress storage is unavailable")
        key, profile = db.create_profile(req.name.strip() or "Player")
        return {"key": key, "profile": profile.view({"answers": 0, "decisions": 0})}

    @app.get("/api/profile", dependencies=lim("profile"))
    def get_profile(authorization: str | None = Header(None)) -> dict:
        db, profile = _authed(authorization)
        return profile.view(db.counts(profile))

    @app.patch("/api/profile", dependencies=lim("profile"))
    def update_profile(req: ProfileUpdate, authorization: str | None = Header(None)) -> dict:
        db, profile = _authed(authorization)
        return db.rename(profile, req.name.strip() or profile.name).view(db.counts(profile))

    @app.delete("/api/profile", status_code=204, dependencies=lim("profile"))
    def delete_profile(authorization: str | None = Header(None)) -> Response:
        db, profile = _authed(authorization)
        db.delete_profile(profile)
        return Response(status_code=204)

    @app.get("/api/profile/records", dependencies=lim("profile"))
    def get_records(
        limit: int = Query(20_000, ge=1, le=50_000),
        authorization: str | None = Header(None),
    ) -> dict:
        db, profile = _authed(authorization)
        records = db.records(profile, limit)
        counts = db.counts(profile)
        return {**records, "truncated": any(counts[k] > len(records[k]) for k in records)}

    @app.post("/api/profile/records", dependencies=lim("profile"))
    def add_records(req: RecordUpload, authorization: str | None = Header(None)) -> dict:
        db, profile = _authed(authorization)
        valid: dict[str, list[dict]] = {}
        rejected: list[dict] = []
        for kind, items in (("answers", req.answers), ("decisions", req.decisions)):
            valid[kind] = []
            for item in items:
                try:
                    rec = _VALIDATORS[kind].validate_python(item)
                except ValidationError as exc:
                    rid = item.get("id") if isinstance(item, dict) else None
                    first = exc.errors()[0]
                    where = ".".join(str(x) for x in first["loc"]) or "record"
                    rejected.append(
                        {
                            "kind": kind,
                            "id": rid if isinstance(rid, str) else None,
                            "error": f"{where}: {first['msg']}",
                        }  # fmt: skip
                    )
                    continue
                valid[kind].append(rec.model_dump(exclude_none=True))
        try:
            added = db.add(profile, valid)
        except QuotaExceeded as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        return {
            "added": added,
            "accepted": {k: len(v) for k, v in valid.items()},
            "rejected": rejected,
        }

    # ------------------------------------------------------------------ hand histories

    @app.post("/api/profile/hands", dependencies=lim("profile"))
    def add_hands(req: HandUpload, authorization: str | None = Header(None)) -> dict:
        """Store completed hands. Each record is validated and replayed first; a record
        that does not add up, or that shows opponent cards that were never revealed, is
        refused with the reason, without blocking the others."""
        db, profile = _authed(authorization)
        valid: list[tuple[dict, dict]] = []
        rejected: list[dict] = []
        for item in req.hands:
            rid = item.get("id") if isinstance(item, dict) else None
            try:
                rec = validate_record(item)
                valid.append((rec, summarize(rec)))
            except (HistoryError, KeyError, TypeError, ValueError) as exc:
                rejected.append({"id": rid if isinstance(rid, str) else None, "error": str(exc)})
        try:
            added = db.add_hands(profile, valid)
        except QuotaExceeded as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        # Decisions that were not logged while playing (no profile yet, storage down).
        db.log_decisions(profile, [row for rec, _ in valid for row in rows_of(rec)])
        return {"added": added, "accepted": len(valid), "rejected": rejected}

    def _summaries(db: ProgressStore, profile: Profile, limit: int) -> list[dict[str, Any]]:
        """Hand summaries, newest first. Summaries stored by an older version are rebuilt
        from their record once and saved (a lazy, per-row migration)."""
        rows = db.hand_summaries(profile, limit)
        stale = [s for s in rows if s.get("sv", 1) < SUMMARY_VERSION]
        if not stale:
            return rows
        fresh: dict[str, dict[str, Any]] = {}
        for s in stale:
            try:
                record = db.hand(profile, s["id"])
                if record is not None:
                    fresh[s["id"]] = summarize(record)
            except (HistoryError, KeyError, TypeError, ValueError):
                log.warning("Hand %s could not be re-summarised; kept as it was", s.get("id"))
        db.update_summaries(profile, fresh)
        return [fresh.get(s["id"], s) for s in rows]

    @app.get("/api/profile/hands", dependencies=lim("profile"))
    def list_hands(
        limit: int = Query(500, ge=1, le=5000),
        authorization: str | None = Header(None),
    ) -> dict:
        """Summaries of saved hands, newest first. (The leak report moved to
        ``/api/profile/leaks`` in v0.4.4.)"""
        db, profile = _authed(authorization)
        return {"hands": _summaries(db, profile, limit), "total": db.counts(profile)["hands"]}

    # The report only changes when the profile does (new hands or answers): cache it by
    # the profile's last update, so opening History and Progress does not recompute it.
    leak_cache: dict[int, tuple[float, dict[str, Any]]] = {}
    leak_lock = threading.Lock()

    @app.get("/api/profile/leaks", dependencies=lim("profile"))
    def leaks(authorization: str | None = Header(None)) -> dict:
        """Recurring weaknesses in the most recent hands, with their evidence, strengths,
        what lacks data, trends and practice follow-up (see ``coach.leaks``)."""
        db, profile = _authed(authorization)
        with leak_lock:
            hit = leak_cache.get(profile.id)
        if hit is not None and hit[0] == profile.updated_at:
            return hit[1]
        summaries = _summaries(db, profile, LEAK_WINDOW)
        answers = db.answers(profile)
        report = find_leaks(summaries, [a for a in answers if a.get("leak") is not None])
        report["window"] = LEAK_WINDOW
        # Does practice show up on new situations, not just repeated ones? (v0.4.5)
        report["training"] = evaluate_training(answers, summaries)
        with leak_lock:
            if len(leak_cache) > 256:
                leak_cache.clear()
            leak_cache[profile.id] = (profile.updated_at, report)
        return report

    analytics_cache: dict[tuple, tuple[float, dict[str, Any]]] = {}

    @app.get("/api/profile/analytics", dependencies=lim("profile"))
    def analytics(
        difficulty: Literal[DIFFICULTIES] | None = None,  # type: ignore[valid-type]
        last: int | None = Query(None, ge=1, le=ANALYTICS_WINDOW),
        authorization: str | None = Header(None),
    ) -> dict:
        """Performance analytics over saved hands: bankroll, win rate with intervals,
        starting hands, positions, opponents, all-in luck and earlier-vs-recent trends
        (see ``pokerlab.analytics``)."""
        db, profile = _authed(authorization)
        key = (profile.id, difficulty, last)
        with leak_lock:
            hit = analytics_cache.get(key)
        if hit is not None and hit[0] == profile.updated_at:
            return hit[1]
        summaries = _summaries(db, profile, ANALYTICS_WINDOW)
        report = analyze(summaries, difficulty=difficulty, last=last)
        total = db.counts(profile)["hands"]
        report["window"] = ANALYTICS_WINDOW
        report["truncated"] = total > len(summaries)
        with leak_lock:
            if len(analytics_cache) > 512:
                analytics_cache.clear()
            analytics_cache[key] = (profile.updated_at, report)
        return report

    @app.get("/api/profile/hands/{hand_id}", dependencies=lim("profile"))
    def get_hand(hand_id: str, authorization: str | None = Header(None)) -> dict:
        """One saved hand with its replay: the table after every event."""
        db, profile = _authed(authorization)
        try:
            record = db.hand(profile, hand_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="This saved hand is unreadable.") from exc
        if record is None:
            raise HTTPException(status_code=404, detail="No such hand")
        try:
            frames = replay(record)
        except (HistoryError, KeyError, TypeError) as exc:
            raise HTTPException(
                status_code=422, detail=f"This saved hand is damaged and cannot be replayed: {exc}"
            ) from exc
        return {"record": record, "frames": frames}

    # ------------------------------------------------------------------ decision log

    def _log_decision(session: HeadsUpSession, authorization: str | None) -> None:
        """Save the decision just made, if a profile key came with it. Never fails the move:
        a row missed here is filled in when the finished hand is saved."""
        row = session.last_decision
        scheme, _, token = (authorization or "").partition(" ")
        if row is None or scheme.lower() != "bearer" or not token.strip():
            return
        try:
            db = _progress()
            db.log_decisions(db.profile(token.strip()), [row])
        except (ProfileNotFound, StorageUnavailable, sqlite3.Error) as exc:
            log.warning("Decision not logged: %s: %s", type(exc).__name__, exc)

    def _remembered(authorization: str | None) -> list[dict[str, Any]]:
        """The player's recent saved hands, for an opponent to start from. Hands of matches
        set aside for evaluation are left out. Never fails the new match."""
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return []
        try:
            db = _progress()
            hands = db.recent_hands(db.profile(token.strip()), RECALL_HANDS)
        except (ProfileNotFound, StorageUnavailable, sqlite3.Error) as exc:
            log.warning("Earlier hands not recalled: %s: %s", type(exc).__name__, exc)
            return []
        return [h for h in hands if split_of(str(h.get("session"))) == "training"]

    @app.get("/api/profile/decisions", dependencies=lim("profile"))
    def decision_log(authorization: str | None = Header(None)) -> dict:
        """What the decision log holds, and how often each action is taken by situation.
        Tendencies use training data only, so evaluation data stays unseen."""
        db, profile = _authed(authorization)
        rows = db.recent_decisions(profile, "training", SUMMARY_WINDOW)
        return {**db.decision_stats(profile), "tendencies": tendencies(rows)}

    @app.get("/api/profile/decisions/export", dependencies=lim("profile"))
    def export_decisions(authorization: str | None = Header(None)) -> StreamingResponse:
        """All decision data as a zip file (see ``pokerlab.decisions``)."""
        db, profile = _authed(authorization)
        out = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)  # noqa: SIM115
        try:
            write_zip(db, profile, out)
            out.seek(0)
        except BaseException:
            out.close()
            raise

        def chunks():
            with out:
                while data := out.read(256 * 1024):
                    yield data

        return StreamingResponse(
            chunks(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="pokerlab-decisions.zip"'},
        )

    @app.post(
        "/api/sessions",
        status_code=201,
        response_model=PlayResponse,
        dependencies=lim("session_create"),
    )
    def create_session(
        req: CreateSessionRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> PlayResponse:
        if req.seed is not None and not allow_seed:
            raise HTTPException(status_code=400, detail="Seeded games are disabled on this server")
        config = SessionConfig(
            starting_stack=req.starting_stack,
            small_blind=req.small_blind,
            big_blind=req.big_blind,
            player_name=req.player_name.strip() or "You",
            difficulty=req.difficulty,
            adaptive=req.adaptive,
        )
        session = HeadsUpSession(config=config, seed=req.seed)
        if req.resume is not None:
            session.resume(req.resume.stacks, req.resume.button, req.resume.hand_number)
        session.recall(_remembered(authorization))
        try:
            sessions.add(session, owner)
        except StoreFull as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return PlayResponse(state=session.view(), steps=[])

    @app.get("/api/sessions/{session_id}", dependencies=lim("play"))
    def get_session(session_id: str, owner: str = Depends(require_owner)) -> dict:
        session = _get(session_id, owner)
        # Under the session lock, so a read never sees a move half-applied.
        with session.lock:
            return session.view()

    @app.delete("/api/sessions/{session_id}", status_code=204, dependencies=lim("play"))
    def delete_session(session_id: str, owner: str = Depends(require_owner)) -> Response:
        if not sessions.remove(session_id, owner):
            raise HTTPException(status_code=404, detail="Session not found")
        return Response(status_code=204)

    @app.post(
        "/api/sessions/{session_id}/hands", response_model=PlayResponse, dependencies=lim("play")
    )
    def start_hand(session_id: str, owner: str = Depends(require_owner)) -> PlayResponse:
        session = _get(session_id, owner)
        with session.lock:
            try:
                steps = session.start_hand()
            except SessionStateError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return PlayResponse(state=session.view(), steps=[s.__dict__ for s in steps])

    @app.post(
        "/api/sessions/{session_id}/actions", response_model=PlayResponse, dependencies=lim("play")
    )
    def act(
        session_id: str,
        req: ActionRequest,
        owner: str = Depends(require_owner),
        authorization: str | None = Header(None),
    ) -> PlayResponse:
        session = _get(session_id, owner)
        with session.lock:
            try:
                steps = session.act(Action(req.action, req.amount))
            except SessionStateError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except IllegalActionError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            _log_decision(session, authorization)
            return PlayResponse(state=session.view(), steps=[s.__dict__ for s in steps])

    @app.get("/api/sessions/{session_id}/hands/{hand_number}/review", dependencies=lim("review"))
    def review_hand(session_id: str, hand_number: int, owner: str = Depends(require_owner)) -> dict:
        """Coaching review of the latest finished hand (only once it is over)."""
        session = _get(session_id, owner)
        with session.lock:
            hand = session.coach.pending(hand_number)
        if hand is None:
            raise HTTPException(status_code=404, detail="No finished hand to review")
        # The analysis is slow; it runs outside the lock so play is never blocked.
        return session.coach.review_hand(hand)

    @app.get("/api/sessions/{session_id}/hands/{hand_number}/record", dependencies=lim("review"))
    def hand_record(session_id: str, hand_number: int, owner: str = Depends(require_owner)) -> dict:
        """The hand-history record of a recently finished hand, for saving to a profile.

        Only public information: the opponent's cards appear only if they were shown."""
        session = _get(session_id, owner)
        record = session.hand_record(hand_number)  # slow the first time: outside the lock
        if record is None:
            raise HTTPException(status_code=404, detail="No recently finished hand")
        return record

    # Training scenarios contain no hidden cards, so seeds are always allowed here.
    @app.get("/api/training/scenario", dependencies=lim("training"))
    def training_scenario(
        difficulty: TrainingDifficulty = "beginner",
        concept: TrainingConcept = "pot_odds",
        seed: int | None = Query(None, ge=0, lt=2**31),
        focus: Literal["large_bets", "river"] | None = None,
    ) -> dict:
        seed = random.SystemRandom().randrange(2**31) if seed is None else seed
        try:
            return training.scenario_view(training.generate(difficulty, concept, seed, focus))
        except training.ScenarioError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/training/practice", dependencies=lim("training"))
    def training_practice(req: PracticeRequest) -> dict:
        try:
            spot = Spot.from_dict(req.spot)
            return training.scenario_view(training.from_spot(spot, req.difficulty, req.chosen))
        except (SpotError, training.ScenarioError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/training/answer", dependencies=lim("training"))
    def training_answer(req: AnswerRequest) -> dict:
        try:
            return training.answer(req.id, req.choice)
        except (SpotError, training.ScenarioError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------ simulation lab

    @app.get("/api/lab/strategies", dependencies=lim("lab_read") + lab_on)
    def lab_strategies() -> dict:
        """The strategies the lab can compare, its limits and defaults (v0.5.0)."""
        return {
            "strategies": [s.view() for s in STRATEGIES.values()],
            "workers": lab_jobs.workers,
            "limits": {
                "min_hands": lab_config.MIN_HANDS,
                "max_hands": lab_config.MAX_HANDS,
                "max_total_hands": lab_config.MAX_TOTAL_HANDS,
                "min_strategies": lab_config.MIN_STRATEGIES,
                "max_strategies": lab_config.MAX_STRATEGIES,
                "stacks_bb": list(lab_config.STACKS_BB),
                "session_range": list(lab_config.SESSION_RANGE),
                "max_seed": lab_config.MAX_SEED,
                "max_seconds": lab_jobs.max_seconds,  # estimated run time allowed (or None)
                "max_runtime_seconds": lab_jobs.max_runtime,  # actual run time allowed
            },
            "defaults": lab_jobs.default_config().view(),
            "version": __version__,
        }

    def _lab_config(req: LabRequest) -> LabConfig:
        try:
            return LabConfig.build(**req.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/lab/estimate", dependencies=lim("lab_read") + lab_on)
    def lab_estimate(req: LabRequest) -> dict:
        """Validate an experiment and estimate how long it will take, without running it."""
        cfg = _lab_config(req)
        return {
            "config": cfg.view(),
            "matchups": len(cfg.matchups),
            "total_hands": cfg.total_hands,
            "estimate_seconds": lab_jobs.estimate(cfg),
            "max_seconds": lab_jobs.max_seconds,
            "workers": lab_jobs.workers,
        }

    @app.post("/api/lab/experiments", status_code=202, dependencies=lim("lab_submit") + lab_on)
    def lab_submit(req: LabRequest, owner: str = Depends(require_owner)) -> dict:
        """Start an experiment in the background; poll it with GET."""
        cfg = _lab_config(req)
        try:
            return lab_jobs.submit(cfg, owner)
        except Busy as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except OverBudget as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/lab/experiments", dependencies=lim("lab_read") + lab_on)
    def lab_list(owner: str = Depends(require_owner)) -> dict:
        """This client's recent experiments, newest first."""
        return {"experiments": lab_jobs.list(owner)}

    @app.get("/api/lab/experiments/{job_id}", dependencies=lim("lab_read") + lab_on)
    def lab_get(job_id: str, owner: str = Depends(require_owner)) -> dict:
        job = lab_jobs.get(job_id, owner)
        if job is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        return job

    @app.delete("/api/lab/experiments/{job_id}", dependencies=lim("lab_read") + lab_on)
    def lab_cancel(job_id: str, owner: str = Depends(require_owner)) -> dict:
        """Stop an experiment (finished sessions are reported), or discard one that a
        restart interrupted."""
        job = lab_jobs.cancel(job_id, owner)
        if job is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        return job

    @app.post(
        "/api/lab/experiments/{job_id}/resume",
        status_code=202,
        dependencies=lim("lab_submit") + lab_on,
    )
    def lab_resume(job_id: str, owner: str = Depends(require_owner)) -> dict:
        """Continue an experiment that a restart interrupted, playing only what is missing."""
        try:
            job = lab_jobs.resume(job_id, owner)
        except Busy as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except NotResumable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if job is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        return job

    @app.get("/api/lab/experiments/{job_id}/deals.csv", dependencies=lim("lab_read") + lab_on)
    def lab_deals(job_id: str, owner: str = Depends(require_owner)) -> StreamingResponse:
        """Every deal's result for strategy A, in bb, for analysis elsewhere."""
        rows = lab_jobs.deals(job_id, owner)
        if rows is None:
            raise HTTPException(status_code=404, detail="No finished experiment with this id")

        def lines():
            yield "a,b,session,deal,button,a_net_bb_table1,a_net_bb_table2\n"
            for r in rows:
                yield ",".join("" if v is None else str(v) for v in r) + "\n"

        return StreamingResponse(
            lines(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="pokerlab-lab-{job_id}.csv"'},
        )

    @app.post("/api/equity", response_model=EquityResponse, dependencies=lim("equity"))
    def equity(req: EquityRequest) -> EquityResponse:
        try:
            r = calculate_equity(
                req.players,
                board=req.board or None,
                dead=req.dead or None,
                iterations=req.iterations,
                seed=req.seed,
            )
        except ValueError as exc:  # includes RangeError and bad card codes
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return EquityResponse(
            method=r.method,
            trials=r.trials,
            seed=r.seed,
            players=[
                {"equity": p.equity, "win": p.win, "tie": p.tie, "std_error": p.std_error}
                for p in r.players
            ],
        )

    kuhn_runs = add_kuhn_routes(app, lim, _progress, _authed, allow_seed, lab_on)

    if static_dir is None:
        static_dir = os.getenv("POKERLAB_STATIC_DIR", "").strip() or None
    if static_dir:
        mount_frontend(app, static_dir)  # last: its catch-all route must not hide the API
    return app


app = create_app()
