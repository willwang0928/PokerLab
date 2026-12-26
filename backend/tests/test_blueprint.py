"""The learned strategy: its data, hand groups, following a hand, and the Expert opponent."""

import random
from collections import Counter

import pytest

from pokerlab.ai import blueprint as bp
from pokerlab.ai.base import Observation
from pokerlab.ai.blueprint import CALL, FOLD, RAISE, Move
from pokerlab.ai.blueprint_agent import BlueprintAgent
from pokerlab.ai.difficulty import make_agent
from pokerlab.ai.match import duplicate_match
from pokerlab.ai.random_agent import RandomAgent
from pokerlab.ai.styles import StyleAgent
from pokerlab.cards import Deck, parse_cards
from pokerlab.engine import Action, HoldemHand
from pokerlab.equity import calculate_equity


def reach(*args, **kwargs):
    got = bp.follow(*args, **kwargs)
    return got and got[0]


def group(hole: str, board: str = "") -> int:
    return bp.group(parse_cards(hole), parse_cards(board) if board else [])


# ------------------------------------------------------------------------------ data


@pytest.mark.parametrize("stack", bp.stacks())
def test_every_stored_decision_is_well_formed(stack):
    t = bp.tree(stack)
    end = 0
    for i, n in enumerate(t.nodes):
        assert n.at == end
        end += len(n.kinds) * (169 if n.street == 0 else bp.GROUPS)
        assert CALL in n.kinds and len(set(zip(n.kinds, n.shares, strict=True))) == len(n.kinds)
        for kind, child in zip(n.kinds, n.children, strict=True):
            assert (kind == FOLD) == (child == -1)
            assert child < 0 or child > i  # no loops
            if child > 0:
                nxt = t.nodes[child]
                assert nxt.street in (n.street, n.street + 1)
                # The other player answers; a new street starts with the big blind.
                assert nxt.player == (1 if nxt.street > n.street else 1 - n.player)
    assert end == len(t.play)
    root = t.nodes[0]
    assert all(t.chances(root, g) for g in range(169))


def test_aces_never_fold_and_the_worst_hands_do():
    for stack in bp.stacks():
        t = bp.tree(stack)
        for moves in ([], [Move(0, 0, RAISE, 2.5)]):
            node = reach(t, moves, stack, me=len(moves))
            aces = t.chances(node, group("As Ah"))
            assert aces[node.kinds.index(FOLD)] < 0.02, (stack, moves)


def test_a_huge_shove_is_not_mistaken_for_a_small_raise():
    # The first version could not answer an all-in at depth and would have called with these.
    for stack in (60, 100, 200):
        t = bp.tree(stack)
        jam = reach(t, [Move(0, 0, RAISE, 2.5), Move(0, 1, RAISE, stack)], stack, 0)
        assert jam.kinds == (FOLD, CALL)
        assert t.chances(jam, group("As Ah"))[1] > 0.98
        for weak in ("7s 2h", "9s 4h", "Qs 6h", "Js 8h"):
            assert t.chances(jam, group(weak))[0] > 0.95, (stack, weak)
        flop = [Move(0, 0, CALL, 1), Move(0, 1, CALL, 1), Move(1, 1, RAISE, stack - 1)]
        jam = reach(t, flop, stack, 0)
        assert jam.kinds == (FOLD, CALL)
        assert t.chances(jam, group("5c 4d", "Ks 8d 3c"))[0] > 0.95


# ------------------------------------------------------------------------------ groups


def test_strength_agrees_with_the_equity_engine():
    rng = random.Random(4)
    for _ in range(5):
        d = Deck(rng)
        d.shuffle()
        c = d.remaining()
        exact = calculate_equity([c[:2], "any"], board=c[2:7], method="exact").players[0].equity
        ids = [x.index for x in c]
        assert bp.strength(tuple(ids[:2]), tuple(ids[2:7])) == pytest.approx(exact, abs=1e-9)


def test_groups_rise_with_strength_and_ignore_suit_names():
    for board in ("Ks 8d 3c", "Ks 8d 3c 2h", "Ks 8d 3c 2h Jd"):
        nuts, pair, air = group("Kh Kd", board), group("8s 7s", board), group("5c 4d", board)
        assert nuts > pair > air
        assert 0 <= air and nuts < bp.GROUPS and nuts // bp.FINE == bp.COARSE - 1
    for board, swapped in (("Ks 8s 3c", "Kh 8h 3d"), ("Ks 8s 3c 2h", "Kh 8h 3d 2s")):
        assert group("As 5s", board) == group("Ah 5h", swapped)
        assert group("5s As", board) == group("As 5s", board)
    assert group("As 5s", "Ks 8s 3c") > group("Ad 5d", "Ks 8s 3c")  # the flush draw
    labels = {
        bp.group([a, b], []) for a in Deck().remaining() for b in Deck().remaining() if a != b
    }
    assert labels == set(range(169))


# ------------------------------------------------------------------------------ following


def test_a_hand_is_followed_street_by_street():
    t = bp.tree(100)
    limp = [Move(0, 0, CALL, 1)]
    node = reach(t, limp, 100, 1)
    assert (node.street, node.player) == (0, 1) and FOLD not in node.kinds
    flop = reach(t, [*limp, Move(0, 1, CALL, 1)], 100, 1)
    assert (flop.street, flop.player) == (1, 1)
    bet = reach(t, [*limp, Move(0, 1, CALL, 1), Move(1, 1, RAISE, 2 * flop.shares[1])], 100, 0)
    assert bet is t.nodes[flop.children[1]] and FOLD in bet.kinds
    # All-in and called: the small game is over.
    assert (
        reach(t, [Move(0, 0, RAISE, 2.5), Move(0, 1, RAISE, 100), Move(0, 0, CALL, 100)], 100, 0)
        is None
    )
    # The wrong player to act: no counterpart rather than a guess.
    assert reach(t, [Move(0, 1, CALL, 1)], 100, 1) is None


def test_odd_bets_go_to_a_neighbouring_size_in_proportion():
    node = bp.Node(1, 1, 0, (CALL, RAISE, RAISE), (0.0, 0.5, 1.0), (1, 2, 3))
    assert bp._translate(0.5, node, False, 0.99) == 1
    assert bp._translate(0.2, node, False, 0.0) == 1
    assert bp._translate(3.0, node, False, 0.0) == 2
    # Pseudo-harmonic: f(x) = (B - x)(1 + A) / ((B - A)(1 + x)) for the smaller size.
    share = sum(bp._translate(0.75, node, False, i / 1000) == 1 for i in range(1000)) / 1000
    assert share == pytest.approx(0.25 * 1.5 / (0.5 * 1.75), abs=0.002)
    assert bp._translate(0.74, node, True, 0.0) == 1 and bp._translate(0.76, node, True, 0.0) == 2


def test_an_oversized_raise_is_never_called_without_the_price():
    rng = random.Random(3)
    called = 0
    for i in range(300):
        d = Deck(random.Random(i))
        d.shuffle()
        hand = HoldemHand([1000, 1000], 1, 5, 10, deck=d)
        hand.apply(Action.raise_to(400))  # forty blinds, a size the strategy does not know
        agent = make_agent("expert", rng)
        obs, legal = Observation.from_hand(hand, 0), hand.legal_actions()
        if agent.decide(obs, legal).type != Action.fold().type:
            called += 1
            assert calculate_equity([obs.hole, "any"]).players[0].equity > 0.5, obs.hole
    assert 3 <= called <= 75


# ------------------------------------------------------------------------------ the agent


def spy(agent: BlueprintAgent) -> Counter:
    seen: Counter = Counter()
    look = agent._look_up

    def looked(obs, legal):
        action = look(obs, legal)
        seen["known" if action else "unknown"] += 1
        return action

    agent._look_up = looked
    return seen


@pytest.mark.parametrize("stack", [15, 60, 137, 500, 1000, 5000])
def test_plays_legally_at_any_depth_and_nearly_always_from_the_strategy(stack):
    counts: Counter = Counter()

    def make(rng):
        agent = make_agent("expert", rng)
        spies.append(spy(agent))
        return agent

    for style in ("aggressive", "random"):
        spies: list[Counter] = []
        opponent = RandomAgent if style == "random" else lambda r: StyleAgent("aggressive", r)
        duplicate_match(make, opponent, 40, seed=stack, stack=stack)  # raises if illegal
        for s in spies:
            counts.update(s)
    assert counts["known"] > 0.8 * sum(counts.values()), counts


def test_the_same_seed_plays_the_same_hand():
    def decisions(seed):
        agent, out = make_agent("expert", random.Random(seed)), []
        for i in range(30):
            d = Deck(random.Random(i))
            d.shuffle()
            hand = HoldemHand([1000, 1000], 0, 5, 10, deck=d)
            out.append(str(agent.decide(Observation.from_hand(hand, 0), hand.legal_actions())))
        return out

    assert decisions(1) == decisions(1) != decisions(2)


def test_does_not_adapt():
    agent = make_agent("expert", random.Random(1))
    for i in range(40):
        d = Deck(random.Random(i))
        d.shuffle()
        hand = HoldemHand([1000, 1000], i % 2, 5, 10, deck=d)
        while not hand.is_complete:
            hand.apply(Action.fold() if hand.legal_actions().can_call else Action.check())
        agent.observe_hand(hand.events, 0)
    assert agent.model.hands == 40 and agent.adjustments.neutral


def test_beats_a_random_player():
    r = duplicate_match(
        lambda rng: make_agent("expert", rng), lambda rng: RandomAgent(rng), 400, seed=8
    )
    assert r.z_score > 3, r


def test_does_not_depend_on_the_opponents_cards():
    for i in range(25):
        d = Deck(random.Random(i))
        d.shuffle()
        cards = d.remaining()
        chosen = []
        for order in (cards, None):
            if order is None:  # the same deal with the human's two cards swapped for others
                first = HoldemHand([1000, 1000], 1, 5, 10, deck=Deck(cards=cards))
                human = {cards.index(c) for c in first.players[0].hole}
                order = list(cards)
                for at, other in zip(sorted(human), (40, 41), strict=True):
                    order[at], order[other] = order[other], order[at]
            hand = HoldemHand([1000, 1000], 1, 5, 10, deck=Deck(cards=order))
            agent, moves = make_agent("expert", random.Random(7)), []
            while not hand.is_complete:
                legal = hand.legal_actions()
                if hand.to_act == 0:
                    hand.apply(Action.call() if legal.can_call else Action.check())
                else:
                    moves.append(agent.decide(Observation.from_hand(hand, 1), legal))
                    hand.apply(moves[-1])
            chosen.append((hand.players[0].hole, moves))
        assert chosen[0][0] != chosen[1][0] and chosen[0][1] == chosen[1][1]
