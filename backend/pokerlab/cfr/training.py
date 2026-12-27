"""Training runs: a solver, its progress at checkpoints, and the strategy at each of them.

A run is a function of (algorithm, iterations, seed): repeated, it gives the same strategies.
Only the times differ. Every checkpoint keeps the average strategy, so an agent can be played
as it was after 10, 100 or 1,000 iterations.

Runs happen in one background thread, one at a time over the whole server: a run is a few
seconds of Python, and the limits below keep it that way. The solver pauses between chunks so
that games stay responsive.

With a :class:`pokerlab.runs.RunStore` a run's solver (regrets, strategy sums, random
generator) is saved about once a second. A run cut off by a restart is then ``interrupted``
and can be resumed; it goes on exactly where the saved solver was and ends with the same
strategies as if nothing had happened. A run that was stopped is final.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from ..runs import RunStore, SavedRun
from . import evaluate
from .agents import bets_of, tree
from .solvers import ALGORITHMS, make

log = logging.getLogger(__name__)

ITERATION_LIMITS = {
    "cfr": 20_000, "cfr-alt": 20_000, "cfr+": 20_000, "external": 500_000, "outcome": 500_000,
}  # fmt: skip
MAX_SECONDS = 60.0
MAX_SEED = 2**31 - 1
KIND = "kuhn"  # in the run store
SAVE_SECONDS = 1.0
KEEP = 5  # finished runs kept in memory per player
MAX_RUNS = 100  # and over everyone
MAX_ACTIVE = 8  # runs queued or running over everyone
ABOUT = {
    "cfr": "Every hand, both players at once",
    "cfr-alt": "Every hand, players take turns",
    "cfr+": "Turns, forgets negative regret, later play counts more",
    "external": "Samples the cards and the opponent",
    "outcome": "Samples one hand at a time",
}


def checkpoints(iterations: int) -> list[int]:
    """1, 2, 5, 10, 20, 50, ... and the last iteration."""
    out, scale = [], 1
    while scale < iterations:
        out += [scale * k for k in (1, 2, 5) if scale * k < iterations]
        scale *= 10
    return [*out, iterations]


def check(algorithm: str, iterations: int, seed: int) -> None:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"unknown algorithm {algorithm!r}")
    if not 1 <= iterations <= ITERATION_LIMITS[algorithm]:
        raise ValueError(f"iterations must be 1 to {ITERATION_LIMITS[algorithm]:,}")
    if not 0 <= seed <= MAX_SEED:
        raise ValueError("bad seed")


def train(
    algorithm: str,
    iterations: int,
    seed: int,
    stop: Callable[[], bool] = lambda: False,
    state: dict[str, Any] | None = None,
    save: Callable[[dict[str, Any]], None] | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield a checkpoint each time one is reached, until done or ``stop()``. ``save``
    receives the state now and then and when stopping; with ``state`` the run continues
    from one, repeating the checkpoint it had just reached, if any."""
    check(algorithm, iterations, seed)
    t = tree()
    solver = make(algorithm, t, seed=seed)
    chunk = 100 if algorithm in ("external", "outcome") else 10
    seconds = 0.0
    if state is not None:
        solver.restore(state["solver"])
        seconds = float(state["seconds"])
    saved_at = time.monotonic()

    def keep() -> None:
        nonlocal saved_at
        if save is not None:
            save({"solver": solver.state(), "seconds": seconds})
            saved_at = time.monotonic()

    for target in checkpoints(iterations):
        if target < solver.t:
            continue
        while solver.t < target:
            if stop():
                keep()
                return
            if time.monotonic() - saved_at > SAVE_SECONDS:
                keep()
            began = time.perf_counter()
            solver.run(min(chunk, target - solver.t))
            seconds += time.perf_counter() - began
            time.sleep(0)  # let waiting requests run
        average = solver.average()
        yield {
            "iterations": solver.t,
            "nodes": solver.touched,
            "seconds": round(seconds, 4),
            "exploitability": evaluate.exploitability(t, average),
            "value": evaluate.expected_value(t, average),
            "bet": bets_of(average),
        }


class Busy(Exception):
    pass


class NotResumable(Exception):
    pass


ACTIVE = ("queued", "running")


@dataclass
class _Run:
    owner: str
    algorithm: str
    iterations: int
    seed: int
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "queued"  # queued, running, done, stopped, failed, interrupted
    checkpoints: list[dict[str, Any]] = field(default_factory=list)
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    created: float = field(default_factory=time.time)
    state: dict[str, Any] | None = None  # the solver, as last saved
    resumable: bool = False
    stopped: bool = False  # by its owner

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "algorithm": self.algorithm,
            "iterations": self.iterations,
            "seed": self.seed,
            "status": self.status,
            "checkpoints": list(self.checkpoints),
            "resumable": self.resumable and self.status == "interrupted",
        }


class TrainingRuns:
    """Background runs, each visible only to the client that started it. A stopped run keeps
    the checkpoints it reached: they are complete strategies."""

    def __init__(self, max_seconds: float = MAX_SECONDS):
        self.max_seconds = max_seconds
        self._runs: OrderedDict[str, _Run] = OrderedDict()
        self._lock = threading.Lock()
        self._turn = threading.Lock()  # one run computes at a time
        self._store: RunStore | None = None
        self._closed = False

    def attach(self, store: RunStore) -> None:
        """Save runs in ``store`` from now on, and list the ones it holds."""
        with self._lock:
            if self._store is not None:
                return
            self._store = store
            for r in store.load(KIND):
                try:
                    self._runs[r.id] = self._restore(r)
                except (LookupError, TypeError, ValueError) as exc:
                    log.warning("Saved training run %s cannot be read (%s)", r.id, exc)
                    store.delete(r.id)
            self._prune()

    @staticmethod
    def _restore(r: SavedRun) -> _Run:
        run = _Run(r.owner, r.meta["algorithm"], r.meta["iterations"], r.meta["seed"], id=r.id)
        check(run.algorithm, run.iterations, run.seed)
        run.created = r.created
        run.checkpoints = list(r.state["checkpoints"])
        if r.meta["status"] == "done":
            run.status = "done"
        else:
            run.status = "interrupted"
            run.state = r.state["train"]
            run.resumable = r.current
            if run.state is not None and run.resumable:  # refuse a state that does not fit
                make(run.algorithm, tree(), seed=run.seed).restore(run.state["solver"])
        return run

    def _save(self, run: _Run, new: bool = False) -> None:
        if self._store is None:
            return
        meta = {"algorithm": run.algorithm, "iterations": run.iterations, "seed": run.seed,
                "status": "done" if run.status == "done" else "unfinished"}  # fmt: skip
        state = {"checkpoints": run.checkpoints, "train": run.state}
        write = self._store.save if new else self._store.update
        write(KIND, run.id, run.owner, run.created, meta, state)

    def _prune(self) -> None:
        if self._store is not None:
            active = [r.id for r in self._runs.values() if r.status in ACTIVE]
            for run_id in self._store.prune(KIND, active):
                if run_id in self._runs and self._runs[run_id].status == "interrupted":
                    del self._runs[run_id]

    def _drop(self, run_id: str) -> None:
        self._runs.pop(run_id, None)
        if self._store is not None:
            self._store.delete(run_id)

    def _check_room(self, owner: str) -> None:
        active = [r for r in self._runs.values() if r.status in ACTIVE]
        if any(r.owner == owner for r in active):
            raise Busy("A training run is already going")
        if len(active) >= MAX_ACTIVE:
            raise Busy("The server is busy training; try again in a minute")

    def _launch(self, run: _Run) -> None:
        run.thread = threading.Thread(target=self._work, args=(run,), daemon=True)
        run.thread.start()

    def resume(self, run_id: str, owner: str) -> dict[str, Any] | None:
        """Continue an interrupted run where its last saved solver was."""
        with self._lock:
            run = self._runs.get(run_id)
            if run is None or run.owner != owner:
                return None
            if run.status != "interrupted":
                raise NotResumable("This training run is not waiting to be resumed")
            if not run.resumable:
                raise NotResumable(
                    "This training run was started by another version of PokerLab; discard it "
                    "and train again"
                )
            self._check_room(owner)
            run.status = "queued"
            self._launch(run)
            return run.view()

    def start(self, owner: str, algorithm: str, iterations: int, seed: int) -> dict[str, Any]:
        check(algorithm, iterations, seed)
        run = _Run(owner, algorithm, iterations, seed)
        with self._lock:
            self._check_room(owner)
            self._runs[run.id] = run
            self._trim(owner)
            self._save(run, new=True)
            self._prune()
            self._launch(run)
            return run.view()

    def get(self, run_id: str, owner: str) -> dict[str, Any] | None:
        with self._lock:
            run = self._runs.get(run_id)
            return run.view() if run is not None and run.owner == owner else None

    def stop(self, run_id: str, owner: str) -> dict[str, Any] | None:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None or run.owner != owner:
                return None
            if run.status == "interrupted":  # discard it
                self._drop(run.id)
                return {**run.view(), "status": "discarded", "resumable": False}
            run.stopped = True
            run.cancel.set()
        if run.thread is None:  # finished before a restart
            return run.view()
        run.thread.join(5)
        return self.get(run_id, owner)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            runs = list(self._runs.values())
        for run in runs:
            run.cancel.set()
        for run in runs:
            if run.thread is not None:
                run.thread.join(5)

    def _trim(self, owner: str) -> None:
        done = [r for r in self._runs.values() if r.status not in ACTIVE]
        mine = [r for r in done if r.owner == owner]
        for r in mine[: max(0, len(mine) - KEEP + 1)] + done[: max(0, len(done) - MAX_RUNS)]:
            self._drop(r.id)

    def _work(self, run: _Run) -> None:
        while not self._turn.acquire(timeout=0.1):
            if run.cancel.is_set():
                self._end(run)
                return
        try:
            before = run.state["seconds"] if run.state is not None else 0.0
            end = time.monotonic() + self.max_seconds - before
            run.status = "running"

            def save(state: dict[str, Any]) -> None:
                run.state = state
                self._save(run)

            for c in train(
                run.algorithm,
                run.iterations,
                run.seed,
                lambda: run.cancel.is_set() or time.monotonic() > end,
                run.state,
                save,
            ):
                if not run.checkpoints or run.checkpoints[-1]["iterations"] < c["iterations"]:
                    run.checkpoints.append(c)
            self._end(run)
        except Exception:
            log.exception("training run failed")
            run.status = "failed"
            if self._store is not None:
                self._store.delete(run.id)
        finally:
            self._turn.release()

    def _end(self, run: _Run) -> None:
        """Settle a run that has ended, in any way but an error."""
        if run.checkpoints and run.checkpoints[-1]["iterations"] == run.iterations:
            run.state = None
            run.status = "done"
            self._save(run)
        elif self._closed and not run.stopped:
            run.status = "interrupted"  # its last state is saved
        else:
            run.status = "stopped"
            if self._store is not None:
                self._store.delete(run.id)
