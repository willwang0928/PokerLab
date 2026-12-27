import type { GameState } from "../types";

/** One finished hand of this match, from the player's side. */
export interface HandTally {
  hand: number;
  /** Chips won or lost in the hand. */
  net: number;
  showdown: boolean;
  /** The pot, when the player won all of it. */
  won: number;
  split: boolean;
}

export interface SessionTally {
  session: string;
  startStack: number;
  bigBlind: number;
  hands: HandTally[];
}

/** The running result of a match continued after a restart, until its new session exists. */
export function continued(t: SessionTally): SessionTally {
  return { ...t, session: "" };
}

/**
 * Add the hand ``state`` has just finished, or return ``prev`` unchanged when it has
 * nothing new. A hand's result is the change in the player's stack since the last one, so a
 * hand that was missed (the page lost contact) is counted together with the next.
 */
export function tally(prev: SessionTally | null, state: GameState | null, seat = 0): SessionTally | null {
  if (!state) return prev;
  if (prev?.session === "") {
    const resumed = state.status === "waiting" && !state.result && state.hand_number > 0;
    return resumed ? { ...prev, session: state.session_id } : prev;
  }
  const t: SessionTally =
    prev?.session === state.session_id
      ? prev
      : { session: state.session_id, startStack: state.config.starting_stack, bigBlind: state.config.big_blind, hands: [] };
  const last = t.hands.at(-1);
  if (state.status === "in_hand" || !state.result || state.hand_number === (last?.hand ?? 0)) return t;
  const before = t.startStack + t.hands.reduce((sum, h) => sum + h.net, 0);
  const winners = Object.keys(state.result.winnings);
  const split = winners.length > 1;
  return {
    ...t,
    hands: [
      ...t.hands,
      {
        hand: state.hand_number,
        net: state.players[seat].stack - before,
        showdown: !state.result.uncontested,
        won: !split && winners[0] === String(seat) ? state.result.winnings[winners[0]] : 0,
        split,
      },
    ],
  };
}

export interface SessionSummary {
  hands: number;
  net: number;
  netBb: number;
  won: number;
  showdowns: number;
  showdownsWon: number;
  biggestPot: number;
  /** Running result after each hand, starting at 0. */
  line: number[];
  last: HandTally | null;
}

export function summarize(t: SessionTally): SessionSummary {
  const line = [0];
  for (const h of t.hands) line.push(line[line.length - 1] + h.net);
  const net = line[line.length - 1];
  const down = t.hands.filter((h) => h.showdown);
  return {
    hands: t.hands.length,
    net,
    netBb: net / t.bigBlind,
    won: t.hands.filter((h) => h.won > 0).length,
    showdowns: down.length,
    showdownsWon: down.filter((h) => h.won > 0).length,
    biggestPot: Math.max(0, ...t.hands.map((h) => h.won)),
    line,
    last: t.hands.at(-1) ?? null,
  };
}
