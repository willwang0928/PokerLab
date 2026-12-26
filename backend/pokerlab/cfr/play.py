"""Playing Kuhn poker: a person against an agent, and agents against each other.

:class:`KuhnGame` holds both cards, but only three things leave it: the player's view (their
card, the betting; the other card once shown down), the decision row for the log (the same,
without the other card or the result) and, once the hand is over, its outcome. The agent is
asked with its own information set only (:meth:`.agents.Agent.act`).

Seats alternate every hand. As in poker, a hand won by a fold is not shown.
"""

from __future__ import annotations

import math
import random
import threading
import time
import uuid
from typing import Any

from ..decisions import DECISION_VERSION, split_of
from ..history import record_id
from . import evaluate
from .agents import Agent, action_values, equilibrium_bets, tree
from .kuhn import Kuhn

NAMES = "JQK"
RULES = Kuhn(3)
OVER = {"pp", "bp", "bb", "pbp", "pbb"}
METHOD = "exact, from the opponent's strategy and the odds of each card given the betting"
TOLERANCE = 1e-9
MAX_MATCH_HANDS = 200_000


def words(history: str) -> list[str]:
    """Each action in poker terms: a pass is a check, or a fold when facing a bet."""
    out = []
    for k, a in enumerate(history):
        facing = k > 0 and history[k - 1] == "b"
        out.append(("call" if a == "b" else "fold") if facing else ("bet" if a == "b" else "check"))
    return out


class IllegalMove(ValueError):
    pass


class KuhnGame:
    def __init__(self, agent: Agent, seed: int | None = None):
        self.id = uuid.uuid4().hex
        self.agent = agent
        self.rng: random.Random = random.Random(seed) if seed is not None else random.SystemRandom()
        self.lock = threading.RLock()
        self.last_active = time.monotonic()
        self.status = "playing"  # (the session store asks for these two)
        self.hand_number = 0
        self.net = 0
        self.hero = self.rng.randrange(2)  # the seat; 0 acts first
        self.cards = (0, 1)
        self.history = "pp"  # no hand yet
        self.rows: list[dict[str, Any]] = []
        # The opponent's strategy is fixed, so what each choice is worth can be known at once.
        self._values = [action_values(agent.profile(), p) for p in (0, 1)]

    @property
    def over(self) -> bool:
        return self.history in OVER

    def _infoset(self, seat: int) -> str:
        return f"{NAMES[self.cards[seat]]}:{self.history}"

    def deal(self) -> None:
        if not self.over:
            raise IllegalMove("The hand is not over")
        self.hand_number += 1
        self.hero ^= 1
        first, second = self.rng.sample(range(3), 2)
        self.cards, self.history, self.rows = (first, second), "", []
        self._opponent()

    def _opponent(self) -> None:
        while not self.over and len(self.history) % 2 != self.hero:
            self.history += self.agent.act(self._infoset(1 - self.hero), self.rng.random())

    def act(self, action: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """The player's move: ``(decision row, outcome or None)``."""
        if self.over or not self.hand_number:
            raise IllegalMove("There is no hand in progress")
        if action not in ("p", "b"):
            raise IllegalMove("Choose p or b")
        row = self._row(action)  # before the move: nothing later can enter it
        self.rows.append(row)
        self.history += action
        self._opponent()
        if not self.over:
            return row, None
        self.net += self._net()
        return row, self._outcome()

    # ------------------------------------------------------------------ data

    def _net(self) -> int:
        v = RULES.payoff((self.cards, self.history))
        return v if self.hero == 0 else -v

    def _row(self, action: str) -> dict[str, Any]:
        key = self._infoset(self.hero)
        hand_id = record_id(self.id, self.hand_number)
        values = self._values[self.hero][key]
        best = max(values)
        low, high = equilibrium_bets()[key]
        facing = self.history.endswith("b")
        return {
            "v": DECISION_VERSION,
            "game": "kuhn",
            "id": f"{hand_id}-{len(self.rows)}",
            "hand_id": hand_id,
            "session": self.id,
            "hand_number": self.hand_number,
            "index": len(self.rows),
            "t": time.time() * 1000,
            "source": "live",
            "split": split_of(self.id),
            "opponent": {"ref": self.agent.ref, "label": self.agent.label},
            "infoset": key,
            "card": key[0],
            "betting": words(self.history),
            "position": "first" if self.hero == 0 else "second",
            "pot": 2 + self.history.count("b"),
            "to_call": int(facing),
            "legal": words(self.history + "p")[-1:] + words(self.history + "b")[-1:],
            "action": words(self.history + action)[-1],
            "estimates": {
                "method": METHOD,
                "values": {"p": values[0], "b": values[1]},
                "recommended": [
                    a for a, v in zip("pb", values, strict=True) if v >= best - TOLERANCE
                ],
                "ev_loss": max(0.0, best - values["pb".index(action)]),
                "equilibrium_bet_range": [low, high],
            },
        }

    def _outcome(self) -> dict[str, Any]:
        shown = self.history[-2:] in ("pp", "bb")
        return {
            "id": record_id(self.id, self.hand_number),
            "session": self.id,
            "split": split_of(self.id),
            "t": time.time() * 1000,
            "hand_number": self.hand_number,
            "opponent": {"ref": self.agent.ref, "label": self.agent.label},
            "position": "first" if self.hero == 0 else "second",
            "card": NAMES[self.cards[self.hero]],
            "opponent_card": NAMES[self.cards[1 - self.hero]] if shown else None,
            "betting": words(self.history),
            "showdown": shown,
            "net": self._net(),
        }

    def view(self) -> dict[str, Any]:
        """What the player may see now."""
        turn = bool(self.hand_number) and not self.over
        done = bool(self.hand_number) and self.over
        return {
            "id": self.id,
            "opponent": {"ref": self.agent.ref, "label": self.agent.label, "note": self.agent.note},
            "hand_number": self.hand_number,
            "position": "first" if self.hero == 0 else "second",
            "card": NAMES[self.cards[self.hero]] if self.hand_number else None,
            "betting": words(self.history) if self.hand_number else [],
            "pot": 2 + self.history.count("b") if self.hand_number else 0,
            "legal": (
                [{"action": a, "label": words(self.history + a)[-1]} for a in "pb"] if turn else []
            ),
            "result": self._outcome() if done else None,
            # Only afterwards: the values describe the opponent's strategy.
            "review": (
                [
                    {k: r[k] for k in ("infoset", "betting", "legal", "action", "estimates")}
                    for r in self.rows
                ]
                if done
                else None
            ),
            "net": self.net,
        }


def match(a: Agent, b: Agent, hands: int, seed: int, points: int = 200) -> dict[str, Any]:
    """Play ``hands`` hands between two agents and set the result beside the exact one.

    Hands come in pairs with the seats swapped (different cards), so a pair is one
    independent observation: the interval is computed from pairs."""
    if not 2 <= hands <= MAX_MATCH_HANDS or hands % 2:
        raise ValueError(f"hands must be an even number from 2 to {MAX_MATCH_HANDS:,}")
    rnd = random.Random(seed).random
    deals = [(x, y) for x in range(3) for y in range(3) if x != y]
    seats = ((a, b), (b, a))
    total, squares, pairs = 0, 0, hands // 2
    step = max(1, pairs // points)
    series = []
    for k in range(1, pairs + 1):
        pair = 0
        for sign, players in ((1, seats[0]), (-1, seats[1])):
            cards = deals[int(rnd() * 6)]
            history = ""
            while history not in OVER:
                seat = len(history) % 2
                history += players[seat].act(f"{NAMES[cards[seat]]}:{history}", rnd())
            pair += sign * RULES.payoff((cards, history))
        total += pair
        squares += pair * pair
        if k % step == 0 or k == pairs:
            series.append([2 * k, total])
    mean = total / hands
    se = None
    if pairs > 1:
        variance = (squares - total * total / pairs) / (pairs - 1)
        se = math.sqrt(max(variance, 0.0) / pairs) / 2
    t = tree()
    return {
        "hands": hands,
        "seed": seed,
        "mean": mean,
        "low": None if se is None else mean - 1.96 * se,
        "high": None if se is None else mean + 1.96 * se,
        "exact": evaluate.head_to_head(t, a.profile(), b.profile()),
        "series": series,
    }
