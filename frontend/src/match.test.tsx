/** A match survives a crash or a quit: saved after each hand, continued from the menu. */
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import { rememberMatch, savedMatch } from "./lib/match";
import { continued, summarize, tally } from "./lib/session";
import { gameState } from "./test/fixtures";
import type { GameConfig, GameState } from "./types";

const KEY = "pokerlab.match.v1";
const config: GameConfig = {
  starting_stack: 1000,
  small_blind: 5,
  big_blind: 10,
  player_name: "You",
  difficulty: "advanced",
  adaptive: true,
};
const base = gameState();
const won = { "0": 40 };

/** Hand ``n`` is over and the player holds ``chips``. */
function after(n: number, chips: number, extra: Partial<GameState> = {}): GameState {
  return {
    ...base,
    status: "waiting",
    legal: null,
    to_act: null,
    hand_number: n,
    config: { ...base.config, starting_stack: 1000, small_blind: 5, big_blind: 10, difficulty: "advanced" },
    players: base.players.map((p, i) => ({ ...p, stack: i === 0 ? chips : 2000 - chips })),
    result: { winnings: won, uncontested: true, pots: [], showdown: null },
    ...extra,
  };
}

function save(n: number, chips: number) {
  const s = after(n, chips);
  rememberMatch(s, config, tally(null, s));
}

beforeEach(() => localStorage.setItem("pokerlab.settings.v1", JSON.stringify({ speed: "instant", autoDeal: false })));
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

it("keeps the match after a finished hand, through the next, and drops it when it is over", () => {
  save(4, 1200);
  expect(savedMatch()).toMatchObject({ stacks: [1200, 800], button: base.button, hand_number: 4 });
  rememberMatch({ ...after(5, 1100), status: "in_hand" }, config, null);
  expect(savedMatch()?.hand_number).toBe(4);
  rememberMatch(after(6, 2000, { status: "game_over" }), config, null);
  expect(savedMatch()).toBeNull();
});

it("forgets the old match once another one has been dealt", () => {
  save(4, 1200);
  rememberMatch({ ...after(1, 1000), status: "in_hand" }, config, null);
  expect(savedMatch()).toBeNull();
});

it("saves the table's own settings, not the ones chosen for the next match", () => {
  const s = after(4, 1200);
  rememberMatch(s, { ...config, starting_stack: 5000, big_blind: 50 }, tally(null, s));
  expect(savedMatch()?.config).toMatchObject({ starting_stack: 1000, big_blind: 10 });
});

it("ignores a damaged or impossible saved match", () => {
  for (const raw of ["{", "null", "{}", '{"stacks":[1,2]}']) {
    localStorage.setItem(KEY, raw);
    expect(savedMatch()).toBeNull();
  }
  save(4, 1200);
  const m = JSON.parse(localStorage.getItem(KEY) ?? "");
  localStorage.setItem(KEY, JSON.stringify({ ...m, stacks: [1200, 900] }));
  expect(savedMatch()).toBeNull();
});

it("carries the running result into the continued match", () => {
  const old = tally(null, after(4, 1200));
  const next = continued(old!);
  const resumed = tally(next, after(4, 1200, { session_id: "new", result: null }));
  expect(resumed?.session).toBe("new");
  const later = tally(resumed, after(5, 1150, { session_id: "new" }));
  expect(summarize(later!)).toMatchObject({ hands: 2, net: 150 });
  // The dead game still on screen does not claim the saved result.
  expect(tally(next, { ...after(5, 1200), status: "in_hand" })).toBe(next);
});

it("continues an interrupted match from the menu", async () => {
  save(4, 1200);
  const bodies: Record<string, unknown>[] = [];
  const dealt = { ...after(5, 1190, { session_id: "new", result: null }), status: base.status, legal: base.legal, to_act: base.to_act };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/sessions")) {
        bodies.push(JSON.parse(String(init?.body)));
        return new Response(JSON.stringify({ state: after(4, 1200, { session_id: "new", result: null }), steps: [] }));
      }
      if (url.endsWith("/hands") && init?.method === "POST") return new Response(JSON.stringify({ state: dealt, steps: [] }));
      return new Response("{}", { status: 404 });
    }),
  );
  render(<App />);
  expect(screen.getByRole("button", { name: "Start a new match" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Continue your match/ }));
  await screen.findByRole("button", { name: /Call 5/ });
  expect(bodies).toHaveLength(1);
  expect(bodies[0]).toMatchObject({
    difficulty: "advanced",
    starting_stack: 1000,
    resume: { stacks: [1200, 800], button: base.button, hand_number: 4 },
  });
  await waitFor(() => expect(savedMatch()?.hand_number).toBe(4));
});

it("offers to continue when the server has lost the game mid-hand", async () => {
  let created = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/sessions")) {
        created++;
        return new Response(JSON.stringify({ state: after(4, 1200, { session_id: `s${created}`, result: null }), steps: [] }));
      }
      const hand = { ...after(5, 1190, { session_id: `s${created}`, result: null }), status: base.status, legal: base.legal, to_act: base.to_act };
      if (url.endsWith("/hands") && init?.method === "POST") return new Response(JSON.stringify({ state: hand, steps: [] }));
      return new Response(JSON.stringify({ detail: "Session not found" }), { status: 404 });
    }),
  );
  save(4, 1200);
  render(<App />);
  await userEvent.click(screen.getByRole("button", { name: /Continue your match/ }));
  await userEvent.click(await screen.findByRole("button", { name: /Call 5/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/continue from your last finished hand/);
  await userEvent.click(screen.getByRole("button", { name: "Continue match" }));
  await waitFor(() => expect(created).toBe(2));
  await screen.findByRole("button", { name: /Call 5/ });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
