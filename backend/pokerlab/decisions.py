"""The decision log: every decision the player makes, as data for later study.

**One row per decision**, written as soon as the move is made, so unfinished hands are kept
too. A row holds what the player could see (:class:`~pokerlab.coach.spot.Spot`: own cards,
board, betting so far, stacks, the opponent's tendencies known *then*), the legal options
and the action taken. It never holds the result of the hand, later cards or the opponent's
cards: outcomes are exported separately, so using one to judge a decision has to be done on
purpose.

**Two sources, one format.** ``live`` rows come from the game as it is played. When a
finished hand is saved, :func:`from_record` derives the same rows from its record; they fill
any gap and are ignored where a live row exists (same id). That is also how hands saved
before this log existed get their rows.

**Estimates** (expected values, recommended actions, confidence) stay in the hand record,
where the coach stored them, and are joined on export by :func:`estimates`. They are
one-street model estimates, not solutions of the game (see :mod:`pokerlab.coach.analysis`).

**Training and evaluation data** are separated by whole session (:func:`split_of`): hands of
one session share an opponent that adapts, so splitting them would leak. The assignment is a
fixed function of the session id and is stored with the row.

Export from the command line (the server may be running)::

    python -m pokerlab.decisions export --out FOLDER [--db PATH] [--profile ID]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import sys
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from .ai.base import Observation
from .cards import parse_cards
from .coach.spot import Spot, SpotError
from .engine import LegalActions
from .history import record_id

log = logging.getLogger(__name__)

DECISION_VERSION = 1
SPLITS = ("training", "evaluation")
SPLIT_RULE = "pokerlab-split-v1"  # changing the rule needs a new name
EVALUATION_PERCENT = 20
MIN_SAMPLE = 30  # fewer decisions than this say nothing about a tendency
SUMMARY_WINDOW = 20_000

METHOD = "one-street estimate against a modelled range"
LIMITS = (
    "Estimates look one street ahead: later betting is ignored.",
    "They depend on a model of the opponent's range, not on their actual cards.",
    "They are not game-theoretic solutions and do not prove an action optimal.",
)


def split_of(session: str) -> str:
    h = int(hashlib.sha256(f"{SPLIT_RULE}:{session}".encode()).hexdigest()[:12], 16)
    return "evaluation" if h % 100 < EVALUATION_PERCENT else "training"


# --------------------------------------------------------------------------- building


def _row(
    *,
    session: str,
    hand_number: int,
    index: int,
    t_ms: float,
    source: str,
    spot: Spot,
    obs: Observation,
    legal: LegalActions,
    action: Mapping[str, Any],
    difficulty: str | None,
    adaptive: bool | None,
) -> dict[str, Any]:
    hand_id = record_id(session, hand_number)
    opponent = max(obs.opponent_stacks)
    return {
        "v": DECISION_VERSION,
        "id": f"{hand_id}-{index}",
        "hand_id": hand_id,
        "session": session,
        "hand_number": hand_number,
        "index": index,
        "t": float(t_ms),
        "source": source,
        "split": split_of(session),
        "difficulty": difficulty,
        "adaptive": adaptive,
        "spot": spot.to_dict(),
        # Convenient facts; all of them follow from the spot.
        "street": obs.street.value,
        "position": "button" if obs.is_button else "big blind",
        "pot": obs.pot,
        "to_call": legal.call_amount if legal.can_call else 0,
        "stack": obs.stack,
        "opponent_stack": opponent,
        "legal": {
            "fold": legal.can_fold,
            "check": legal.can_check,
            "call": legal.call_amount if legal.can_call else None,
            "raise": (
                {
                    "type": legal.raise_type.value,
                    "min": legal.min_raise_to,
                    "max": legal.max_raise_to,
                }
                if legal.can_raise
                else None
            ),
        },
        "action": {
            "type": action["action"],
            "amount": action["amount"],  # chips called, or the total bet raised to
            "all_in": bool(action["all_in"]),
        },
    }


def from_play(
    *,
    session: str,
    hand_number: int,
    index: int,
    t_ms: float,
    spot: Spot,
    obs: Observation,
    legal: LegalActions,
    action: Mapping[str, Any],
    difficulty: str,
    adaptive: bool,
) -> dict[str, Any]:
    """The row of a decision just made. ``obs`` and ``legal`` are from *before* the move;
    ``action`` is the engine's event for it."""
    return _row(
        session=session, hand_number=hand_number, index=index, t_ms=t_ms, source="live",
        spot=spot, obs=obs, legal=legal, action=action, difficulty=difficulty, adaptive=adaptive,
    )  # fmt: skip


def from_record(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rows of a valid hand record (see :func:`pokerlab.history.validate_record`).

    Each situation is rebuilt from the events *before* the decision and replayed through the
    engine, which also yields the legal options. Only the opponent tendencies come from the
    coaching data. ``t`` is when the hand ended: records do not time single decisions.
    """
    events = record["events"]
    start = events[0]
    hero = record["hero"]
    if len(start["stacks"]) != 2:
        return []
    coached = (record.get("coaching") or {}).get("decisions") or []
    hero_cards = parse_cards("".join(record["hero_cards"]))
    board: list[str] = []
    actions: list[tuple[str, int | None]] = []
    rows: list[dict[str, Any]] = []
    index = 0
    for e in events:
        if e["type"] == "street":
            board = list(e["board"])
        if e["type"] != "action":
            continue
        if e["seat"] == hero:
            k = e.get("decision")
            known = coached[k].get("spot_data") if k is not None and k < len(coached) else None
            stats = (known or {}).get("villain_stats") or {}
            spot = Spot(
                hero=(hero_cards[0], hero_cards[1]),
                board=tuple(parse_cards("".join(board))),
                actions=tuple(actions),
                button=start["button"],
                stacks=(start["stacks"][0], start["stacks"][1]),
                small_blind=start["small_blind"],
                big_blind=start["big_blind"],
                hero_seat=hero,
                villain_stats={s: (float(c), float(o)) for s, (c, o) in stats.items()},
            )
            _, obs, legal = spot.replay()
            rows.append(
                _row(
                    session=record["session"],
                    hand_number=record["hand_number"],
                    index=index,
                    t_ms=record["t"],
                    source="hand",
                    spot=spot,
                    obs=obs,
                    legal=legal,
                    action=e,
                    difficulty=record.get("difficulty"),
                    adaptive=record.get("adaptive"),
                )  # fmt: skip
            )
            index += 1
        actions.append((e["action"], e["amount"] if e["action"] in ("bet", "raise") else None))
    return rows


def rows_of(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """:func:`from_record`, or nothing if this hand cannot be turned into rows. The hand
    itself matters more than its rows, so this never blocks saving it."""
    try:
        return from_record(record)
    except (SpotError, KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        log.warning("Hand %s: decisions not logged: %s", record.get("id"), exc)
        return []


# --------------------------------------------------------------------------- estimates


def estimates(record: Mapping[str, Any] | None, index: int) -> dict[str, Any] | None:
    """What the coach estimated for decision ``index`` of a saved hand, or ``None`` when the
    hand was not finished or not reviewed."""
    if record is None or not record.get("decisions_linked"):
        return None
    decisions = (record.get("coaching") or {}).get("decisions") or []
    if index >= len(decisions):
        return None
    d = decisions[index]
    return {
        "method": METHOD,
        "app_version": record.get("app_version"),  # unknown for older hands
        "options": [
            {k: o.get(k) for k in ("key", "action", "amount", "ev", "basis")}
            for o in d.get("options") or []
        ],
        "chosen": d.get("chosen"),
        "recommended": list(d.get("best") or []),
        "ev_loss": d.get("ev_loss"),
        "grade": d.get("grade"),
        "confidence": d.get("confidence"),
        "holds_for_other_ranges": d.get("robust"),
        "equity": d.get("equity"),
        "equity_se": d.get("equity_se"),
        "required_equity": d.get("required_equity"),
        "mistake_tags": list(d.get("tags") or []),
        "caveats": list(d.get("caveats") or []),
    }


# --------------------------------------------------------------------------- tendencies


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """A 95% interval for a proportion."""
    p, d = k / n, 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def _situation(row: Mapping[str, Any]) -> str:
    where = "preflop" if row["street"] == "preflop" else "postflop"
    return f"{where}, {'facing a bet' if row['to_call'] else 'no bet to call'}"


def tendencies(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """How often each action is taken by situation, with the change between the earlier and
    the later half of the decisions. Descriptive: it says what is done, not whether it is
    right (recurring mistakes are in the leak report)."""
    groups: dict[str, list[tuple[float, str]]] = {}
    for r in rows:
        kind = {"bet": "raise"}.get(r["action"]["type"], r["action"]["type"])
        groups.setdefault(_situation(r), []).append((r["t"], kind))
    out = []
    for name in sorted(groups):
        taken = [a for _, a in sorted(groups[name], key=lambda x: x[0])]
        n, half = len(taken), len(taken) // 2
        actions = {}
        for a in ("fold", "check", "call", "raise"):
            k = taken.count(a)
            if not k:
                continue
            low, high = wilson(k, n)
            actions[a] = {
                "count": k,
                "rate": round(k / n, 4),
                "low": round(low, 4),
                "high": round(high, 4),
                "earlier": round(taken[:half].count(a) / half, 4) if half >= MIN_SAMPLE else None,
                "recent": (
                    round(taken[half:].count(a) / (n - half), 4) if half >= MIN_SAMPLE else None
                ),
            }
        out.append(
            {"situation": name, "decisions": n, "enough": n >= MIN_SAMPLE, "actions": actions}
        )
    return out


# --------------------------------------------------------------------------- export

README = """PokerLab decision data
======================

decisions.<split>.jsonl  One decision per line: what the player could see ("spot"), the legal
                         options, the action taken, and the coach's estimates if the hand was
                         finished and reviewed ("estimates", otherwise null).
outcomes.<split>.jsonl   One finished hand per line: its result in big blinds.
kuhn_*.jsonl             The same two for Kuhn poker. Results are in antes, and the estimates
                         are exact values against that opponent's strategy.
manifest.json            Counts, checksums and format versions.

Join the two on "hand_id" only when a result is really needed. A result says little about a
decision: good decisions often lose, and bad ones often win.

"training" and "evaluation" never share a session. Do not tune anything on evaluation data.

"spot": cards, stacks at the start of the hand, every earlier action (bets and raises as the
total bet), and "villain_stats", the opponent's tendencies seen in earlier hands of the
session as [count, chances]. The opponent's cards are never included.

Amounts are chips. "t" is milliseconds since 1970: the moment of the decision when "source"
is "live", the end of the hand when it is "hand".
"""


class _Counting:
    """A text sink that hashes and counts what is written."""

    def __init__(self, raw: IO[bytes]):
        self.raw, self.rows, self.bytes = raw, 0, 0
        self.sha = hashlib.sha256()

    def line(self, obj: Mapping[str, Any]) -> None:
        data = (json.dumps(obj, separators=(",", ":"), sort_keys=True) + "\n").encode()
        self.raw.write(data)
        self.sha.update(data)
        self.rows += 1
        self.bytes += len(data)


def _decision_lines(store: Any, profile: Any, split: str) -> Iterator[dict[str, Any]]:
    hand_id, record = None, None
    for row in store.iter_decisions(profile, split):
        if row["hand_id"] != hand_id:
            hand_id, record = row["hand_id"], store.hand(profile, row["hand_id"])
        yield {**row, "estimates": estimates(record, row["index"])}


def _kuhn_outcomes(store: Any, profile: Any, split: str) -> Iterator[dict[str, Any]]:
    keep = ("session", "t", "opponent", "position", "showdown", "net")
    for h in store.iter_kuhn_hands(profile):
        if h["split"] == split:
            yield {"hand_id": h["id"], **{k: h[k] for k in keep}}


def write_zip(store: Any, profile: Any, target: str | Path | IO[bytes]) -> dict[str, Any]:
    """Export a profile's decision data as one zip file; returns the manifest."""
    files: dict[str, Any] = {}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for split in SPLITS:
            for kind, lines in (
                ("decisions", _decision_lines(store, profile, split)),
                ("outcomes", store.iter_outcomes(profile, split)),
                ("kuhn_decisions", store.iter_decisions(profile, split, "kuhn")),
                ("kuhn_outcomes", _kuhn_outcomes(store, profile, split)),
            ):
                name = f"{kind}.{split}.jsonl"
                with z.open(name, "w", force_zip64=True) as raw:
                    sink = _Counting(raw)
                    for obj in lines:
                        sink.line(obj)
                files[name] = {
                    "rows": sink.rows, "bytes": sink.bytes, "sha256": sink.sha.hexdigest(),
                }  # fmt: skip
        manifest = {
            "format": "pokerlab-decisions",
            "version": DECISION_VERSION,
            "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "split_rule": f"{SPLIT_RULE}: whole sessions, about {EVALUATION_PERCENT}% evaluation",
            "estimate_method": METHOD,
            "estimate_limits": list(LIMITS),
            "files": files,
        }
        z.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        z.writestr("README.txt", README)
    return manifest


def main(argv: list[str] | None = None) -> int:
    from .storage import ProgressStore, default_path

    ap = argparse.ArgumentParser(prog="python -m pokerlab.decisions")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export", help="write each profile's decision data to a zip file")
    p.add_argument("--out", required=True)
    p.add_argument("--db", default=None)
    p.add_argument("--profile", default=None, help="public profile id (default: all)")
    a = ap.parse_args(argv)
    path = a.db or default_path()
    if not Path(path).is_file():
        print(f"error: no database at {path}", file=sys.stderr)
        return 1
    store = ProgressStore(path)
    try:
        if not store.available:
            print(f"error: {store.error}", file=sys.stderr)
            return 1
        profiles = [x for x in store.profiles() if a.profile in (None, x.public_id)]
        if not profiles:
            print("error: no such profile", file=sys.stderr)
            return 1
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        for x in profiles:
            target = out / f"pokerlab-decisions-{x.public_id}.zip"
            part = target.with_name(target.name + ".part")
            manifest = write_zip(store, x, part)
            part.replace(target)  # an interrupted export never looks complete
            print(target, {k: v["rows"] for k, v in manifest["files"].items()})
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
