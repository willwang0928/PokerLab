import { describe, expect, it } from "vitest";
import { gameState, player } from "../test/fixtures";
import type { GameState } from "../types";
import { summarize, tally } from "./session";
import { DEFAULT_CONFIG, sanitizeConfig } from "./table";

const over = (hand: number, stack: number, winnings: Record<string, number>, uncontested = false): GameState =>
  gameState({
    status: "waiting",
    hand_number: hand,
    players: [player({ stack, bet: 0 }), player({ seat: 1, name: "Bot", is_human: false, stack: 2000 - stack, bet: 0 })],
    result: { winnings, uncontested, pots: [], showdown: null },
  });

describe("session tally", () => {
  it("adds each finished hand once, from the change in the player's stack", () => {
    let t = tally(null, gameState());
    expect(t!.hands).toEqual([]);
    t = tally(t, over(1, 1040, { "0": 80 }));
    expect(tally(t, over(1, 1040, { "0": 80 }))).toBe(t);
    t = tally(t, over(2, 990, { "1": 100 }));
    t = tally(t, over(3, 1000, { "0": 20 }, true));
    t = tally(t, over(4, 1000, { "0": 30, "1": 30 }));
    const s = summarize(t!);
    expect(s).toMatchObject({ hands: 4, net: 0, won: 2, showdowns: 3, showdownsWon: 1, biggestPot: 80, line: [0, 40, -10, 0, 0] });
    expect(t!.hands.map((h) => h.net)).toEqual([40, -50, 10, 0]);
    expect(t!.hands[3].split).toBe(true);
  });

  it("starts again with a new match", () => {
    const t = tally(null, over(1, 1100, { "0": 200 }));
    expect(tally(t, { ...gameState(), session_id: "next" })!.hands).toEqual([]);
  });
});

it("repairs stored table settings instead of trusting them", () => {
  expect(sanitizeConfig(null)).toEqual(DEFAULT_CONFIG);
  expect(sanitizeConfig({ starting_stack: 7, small_blind: 5, big_blind: 50, difficulty: "god", adaptive: 1, player_name: "  " })).toEqual(DEFAULT_CONFIG);
  expect(sanitizeConfig({ small_blind: 25, big_blind: 50, difficulty: "advanced", player_name: "Ana" })).toMatchObject({ small_blind: 25, big_blind: 50, difficulty: "advanced", player_name: "Ana" });
});
