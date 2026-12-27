import type { GameConfig, GameState } from "../types";
import type { SessionTally } from "./session";

const KEY = "pokerlab.match.v1";

/** An unfinished match as it stood after its last finished hand, enough to continue it. */
export interface SavedMatch {
  config: GameConfig;
  stacks: [number, number];
  button: 0 | 1;
  hand_number: number;
  tally: SessionTally;
}

/**
 * Keep the saved match in step with the table. A hand in play is never saved: its cards
 * exist only on the server, so after a crash that hand is void and both players have the
 * chips they started it with.
 */
export function rememberMatch(state: GameState, config: GameConfig, tally: SessionTally | null): void {
  try {
    if (state.status === "game_over" || (state.status === "in_hand" && state.hand_number === 1)) {
      localStorage.removeItem(KEY);
    } else if (state.status === "waiting" && state.hand_number > 0 && tally) {
      const match = {
        // The table's own settings: the dialog may already show the next match's.
        config: { ...config, ...state.config },
        stacks: state.players.map((p) => p.stack),
        button: state.button,
        hand_number: state.hand_number,
        tally,
      };
      localStorage.setItem(KEY, JSON.stringify(match));
    }
  } catch {
    /* storage unavailable: the match cannot be continued after a restart */
  }
}

/** The match to offer to continue, or ``null`` (none, or not readable). */
export function savedMatch(): SavedMatch | null {
  try {
    const m = JSON.parse(localStorage.getItem(KEY) ?? "null") as SavedMatch | null;
    const ok =
      m &&
      Array.isArray(m.stacks) &&
      m.stacks.length === 2 &&
      m.stacks.every((s) => Number.isInteger(s) && s > 0) &&
      m.stacks[0] + m.stacks[1] === 2 * m.config.starting_stack &&
      (m.button === 0 || m.button === 1) &&
      Number.isInteger(m.hand_number) &&
      m.hand_number > 0 &&
      Array.isArray(m.tally.hands);
    return ok ? m : null;
  } catch {
    return null;
  }
}
