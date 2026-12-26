"""An opponent that plays the strategy learned by self-play (:mod:`pokerlab.ai.blueprint`)."""

from __future__ import annotations

import random

from ..engine import Action, LegalActions, Street
from . import blueprint as bp
from .base import Observation, make_legal
from .equity_agent import AgentProfile, EquityAgent

WORSE = 1.25  # a bet this many times the size it was read as gets its price checked


class BlueprintAgent(EquityAgent):
    """Looks its move up. Where the learned game has no counterpart (a rare betting
    sequence), it decides like the equity agent it extends."""

    def __init__(self, rng: random.Random | None = None, profile: AgentProfile | None = None):
        super().__init__(rng, profile=profile)
        # Which of two known sizes an odd bet is taken for. Fixed for a match, so that a hand
        # is read the same way from one decision to the next.
        self.salt = self.rng.randrange(2**32)

    def decide(self, obs: Observation, legal: LegalActions) -> Action:
        action = self._look_up(obs, legal)
        return make_legal(action, legal) if action else super().decide(obs, legal)

    def _look_up(self, obs: Observation, legal: LegalActions) -> Action | None:
        found = self.situation(obs)
        if found is None:
            return None
        tree, node, larger = found
        chances = tree.chances(node, bp.group(obs.hole, obs.board))
        if chances is None:
            return None
        i = self.rng.choices(range(len(chances)), chances)[0]
        kind = node.kinds[i]
        if kind == bp.FOLD:
            return Action.check() if legal.can_check else Action.fold()
        if kind == bp.CALL:
            if not legal.can_call:
                return Action.check()
            # The bet was larger than the one it stands for, so the price is worse: calling
            # must also pay against the hands the opponent is likely to have.
            if larger > WORSE and self.equity(obs) < self.required_equity(obs, legal):
                return Action.fold()
            return Action.call()
        if not legal.can_raise:
            return Action.call()
        if kind == bp.ALL_IN:
            return Action(legal.raise_type, legal.max_raise_to)
        pot = obs.pot + legal.call_amount
        return Action(legal.raise_type, legal.current_bet + round(node.shares[i] * pot))

    def situation(self, obs: Observation) -> tuple[bp.Tree, bp.Node, float] | None:
        """The learned game's decision that stands for this one (see ``blueprint.follow``)."""
        if obs.num_players != 2:
            return None
        bb = obs.big_blind
        put, moves = self._history(obs)
        me = 0 if obs.is_button else 1
        behind = [0, 0]
        behind[me], behind[1 - me] = obs.stack, obs.opponent_stacks[0]
        stack = min(put[0] + behind[0], put[1] + behind[1]) / bb
        if stack <= 1:
            return None  # the blinds are all-in already
        tree = bp.nearest(stack)
        # Shares of the pot carry over between depths; "all-in" means all of the real stack.
        reached = bp.follow(tree, moves, stack, me, self.salt)
        if reached is None:
            return None
        node, larger = reached
        if node.player != me or bp.STREETS[node.street] != obs.street:
            return None
        return tree, node, larger

    @staticmethod
    def _history(obs: Observation) -> tuple[list[int], list[bp.Move]]:
        """Chips each player has put in this hand (button first), and the actions."""
        bb = obs.big_blind
        base, bets, street = [0, 0], [bb // 2, bb], Street.PREFLOP
        moves = []
        for a in obs.actions:
            p = 0 if a.seat == obs.button else 1
            if a.street != street:
                base = [x + y for x, y in zip(base, bets, strict=True)]
                bets, street = [0, 0], a.street
            if a.action == "fold":
                kind = bp.FOLD
            elif a.action in ("check", "call"):
                kind = bp.CALL
                bets[p] = max(bets) if a.action == "call" else bets[p]
            else:
                kind = bp.RAISE
                bets[p] = a.amount
            moves.append(bp.Move(bp.STREETS.index(a.street), p, kind, bets[p] / bb))
        return [x + y for x, y in zip(base, bets, strict=True)], moves
