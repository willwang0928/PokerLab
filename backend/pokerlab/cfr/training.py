"""Training runs: a solver, its progress at checkpoints, and the strategy at each of them.

A run is a function of (algorithm, iterations, seed): repeated, it gives the same strategies.
Only the times differ. Every checkpoint keeps the average strategy, so an agent can be played
as it was after 10, 100 or 1,000 iterations.

Runs happen in one background thread, one at a time over the whole server: a run is a few
seconds of Python, and the limits below keep it that way. The solver pauses between chunks so
that games stay responsive.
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

from . import evaluate
from .agents import bets_of, tree
from .solvers import ALGORITHMS, make

log = logging.getLogger(__name__)

ITERATION_LIMITS = {
    "cfr": 20_000, "cfr-alt": 20_000, "cfr+": 20_000, "external": 500_000, "outcome": 500_000,
}  # fmt: skip
MAX_SECONDS = 60.0
MAX_SEED = 2**31 - 1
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
    algorithm: str, iterations: int, seed: int, stop: Callable[[], bool] = lambda: False
) -> Iterator[dict[str, Any]]:
    """Yield a checkpoint each time one is reached, until done or ``stop()``."""
    check(algorithm, iterations, seed)
    t = tree()
    solver = make(algorithm, t, seed=seed)
    chunk = 100 if algorithm in ("external", "outcome") else 10
    seconds = 0.0
    for target in checkpoints(iterations):
        while solver.t < target:
            if stop():
                return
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


ACTIVE = ("queued", "running")


@dataclass
class _Run:
    owner: str
    algorithm: str
    iterations: int
    seed: int
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "queued"  # queued, running, done, stopped, failed
    checkpoints: list[dict[str, Any]] = field(default_factory=list)
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "algorithm": self.algorithm,
            "iterations": self.iterations,
            "seed": self.seed,
            "status": self.status,
            "checkpoints": list(self.checkpoints),
        }


class TrainingRuns:
    """Background runs, each visible only to the client that started it. A stopped run keeps
    the checkpoints it reached: they are complete strategies."""

    def __init__(self, max_seconds: float = MAX_SECONDS):
        self.max_seconds = max_seconds
        self._runs: OrderedDict[str, _Run] = OrderedDict()
        self._lock = threading.Lock()
        self._turn = threading.Lock()  # one run computes at a time

    def start(self, owner: str, algorithm: str, iterations: int, seed: int) -> dict[str, Any]:
        check(algorithm, iterations, seed)
        run = _Run(owner, algorithm, iterations, seed)
        with self._lock:
            active = [r for r in self._runs.values() if r.status in ACTIVE]
            if any(r.owner == owner for r in active):
                raise Busy("A training run is already going")
            if len(active) >= MAX_ACTIVE:
                raise Busy("The server is busy training; try again in a minute")
            self._runs[run.id] = run
            self._trim(owner)
            run.thread = threading.Thread(target=self._work, args=(run,), daemon=True)
            run.thread.start()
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
            run.cancel.set()
        assert run.thread is not None
        run.thread.join(5)
        return self.get(run_id, owner)

    def shutdown(self) -> None:
        with self._lock:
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
            self._runs.pop(r.id, None)

    def _work(self, run: _Run) -> None:
        while not self._turn.acquire(timeout=0.1):
            if run.cancel.is_set():
                run.status = "stopped"
                return
        try:
            end = time.monotonic() + self.max_seconds
            run.status = "running"
            for c in train(
                run.algorithm,
                run.iterations,
                run.seed,
                lambda: run.cancel.is_set() or time.monotonic() > end,
            ):
                run.checkpoints.append(c)
            complete = run.checkpoints and run.checkpoints[-1]["iterations"] == run.iterations
            run.status = "done" if complete else "stopped"
        except Exception:
            log.exception("training run failed")
            run.status = "failed"
        finally:
            self._turn.release()
