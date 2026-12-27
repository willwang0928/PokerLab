import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type kuhnApi } from "../lib/api";
import type { KuhnAgent, KuhnCheckpoint, KuhnGame, KuhnInfo, KuhnRun } from "../types";
import { antes } from "../lib/kuhn";
import { KuhnView } from "./KuhnView";

const KEYS = ["J", "Q", "K"].flatMap((c) => ["", "p", "b", "pb"].map((h) => `${c}:${h}`));
const bet = Object.fromEntries(KEYS.map((k) => [k, 0.5]));
const agent = (ref: string, label: string): KuhnAgent => ({ ref, label, note: "a note", bet, exploitability: 0.1, value: -0.05, distance: 0.1 });
const info: KuhnInfo = {
  agents: [agent("exact", "Exact equilibrium"), agent("preset:cfr+-1000", "CFR+"), agent("preset:cfr-10", "Beginner CFR"), agent("fixed:random", "Random"), agent("fixed:maniac", "Always bets")],
  algorithms: [
    { id: "cfr+", about: "Turns", max_iterations: 20000, random: false },
    { id: "external", about: "Samples", max_iterations: 500000, random: true },
  ],
  equilibrium: Object.fromEntries(KEYS.map((k) => [k, [0, 1 / 3]])),
  max_match_hands: 200000,
};
const cp = (iterations: number, exploitability: number): KuhnCheckpoint => ({ iterations, nodes: iterations * 50, seconds: 0.01, exploitability, value: -0.05, bet });
const run = (over: Partial<KuhnRun> = {}): KuhnRun => ({ id: "r1", algorithm: "cfr+", iterations: 100, seed: 1, status: "done", checkpoints: [cp(1, 0.4), cp(10, 0.05), cp(100, 0.002)], ...over });
const game: KuhnGame = {
  id: "g1", opponent: { ref: "preset:cfr+-1000", label: "CFR+", note: "" }, hand_number: 1, position: "second", card: "Q", betting: ["bet"], pot: 3,
  legal: [{ action: "p", label: "fold" }, { action: "b", label: "call" }], result: null, review: null, net: 0,
};
const finished: KuhnGame = {
  ...game, betting: ["bet", "call"], pot: 4, legal: [], net: -2, saved: true,
  result: { net: -2, showdown: true, opponent_card: "K" },
  review: [{ infoset: "Q:b", betting: ["bet"], legal: ["fold", "call"], action: "call",
    estimates: { values: { p: -1, b: -1 }, recommended: ["p", "b"], ev_loss: 0, equilibrium_bet_range: [1 / 3, 1 / 3] } }],
};

function fake(over: Partial<typeof kuhnApi> = {}): typeof kuhnApi {
  return {
    info: vi.fn(async () => info),
    train: vi.fn(async () => run({ status: "running", checkpoints: [cp(1, 0.4)] })),
    run: vi.fn(async () => run()),
    stop: vi.fn(async () => run({ status: "stopped" })),
    resume: vi.fn(async () => run({ status: "running", checkpoints: [cp(1, 0.4)] })),
    strategies: vi.fn(async () => ({ strategies: [] })),
    save: vi.fn(async () => ({ strategy: { ...run(), t: 1 }, new: true })),
    remove: vi.fn(async () => {}),
    compare: vi.fn(async (refs: string[]) => ({
      agents: refs.map((r) => info.agents.find((a) => a.ref === r)!),
      matrix: refs.map((_, i) => refs.map((__, j) => (i === j ? 0 : i < j ? 0.125 : -0.125))),
      equilibrium: info.equilibrium,
    })),
    match: vi.fn(async (_a: string, _b: string, hands: number, seed: number) => ({ hands, seed, mean: 0.14, low: 0.11, high: 0.17, exact: 0.139, series: [[5000, 700], [10000, 1400]] as [number, number][] })),
    newGame: vi.fn(async () => game),
    game: vi.fn(async () => game),
    deal: vi.fn(async () => ({ ...game, hand_number: 2 })),
    act: vi.fn(async () => finished),
    summary: vi.fn(async () => ({
      decisions: 1, hands: 1, net: -2, ev_loss_per_hand: 0,
      infosets: [{ infoset: "Q:b", decisions: 1, bet_rate: 1, low: 0.2, high: 1, equilibrium: [1 / 3, 1 / 3] as [number, number], ev_loss: 0 }],
      opponents: [{ label: "CFR+", hands: 1, net: -2 }],
    })),
    ...over,
  };
}
const show = (api: typeof kuhnApi, props: { token?: string | null; link?: () => Promise<void> } = {}) =>
  render(<KuhnView token={props.token === undefined ? "t" : props.token} link={props.link ?? (async () => {})} api={api} pollMs={5} />);
const click = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));

beforeEach(() => localStorage.clear());

describe("playing", () => {
  it("makes sure a profile exists, hides the other card, and judges the decision without the result", async () => {
    const order: string[] = [];
    const api = fake({ newGame: vi.fn(async () => (order.push("game"), game)) });
    show(api, { link: async () => void order.push("link") });
    await userEvent.click(await screen.findByRole("button", { name: "Start playing" }));
    expect(await screen.findByText("You face a bet of 1.")).toBeInTheDocument();
    expect(order).toEqual(["link", "game"]);
    expect(screen.getByTestId("card-Qs")).toBeInTheDocument();
    expect(screen.getByTestId("card-back")).toBeInTheDocument();
    expect(screen.queryByTestId("kuhn-review")).toBeNull();

    await click("call");
    expect(api.act).toHaveBeenCalledWith("g1", "b");
    expect(await screen.findByText("You lose 2 antes at showdown against the king.")).toBeInTheDocument();
    const review = screen.getByTestId("kuhn-review");
    expect(review).toHaveTextContent("Best against this opponent"); // although the hand was lost
    expect(review).toHaveTextContent("Perfect play calls here 33% of the time");
    expect(await screen.findByTestId("kuhn-record")).toHaveTextContent("1 hand, −2 antes");
    await click("Next hand");
    expect(api.deal).toHaveBeenCalledWith("g1");
  });

  it("plays a double click once", async () => {
    let done: (g: KuhnGame) => void = () => {};
    const act = vi.fn(() => new Promise<KuhnGame>((r) => (done = r)));
    show(fake({ act }));
    await userEvent.click(await screen.findByRole("button", { name: "Start playing" }));
    await userEvent.dblClick(await screen.findByRole("button", { name: "call" }));
    expect(act).toHaveBeenCalledTimes(1);
    done(finished);
    await screen.findByRole("button", { name: "Next hand" });
  });

  it("says when a decision was not saved", async () => {
    show(fake({ act: vi.fn(async () => ({ ...finished, saved: false })) }), { token: null });
    await userEvent.click(await screen.findByRole("button", { name: "Start playing" }));
    await userEvent.click(await screen.findByRole("button", { name: "call" }));
    expect(await screen.findByText(/could not be saved/)).toBeInTheDocument();
  });

  it("returns to the game in progress, and forgets one the server lost", async () => {
    localStorage.setItem("pokerlab.kuhn.game", "g1");
    const { unmount } = show(fake());
    expect(await screen.findByText("You face a bet of 1.")).toBeInTheDocument();
    unmount();
    show(fake({ game: vi.fn(async () => Promise.reject(new ApiError("Game not found", 404))) }));
    expect(await screen.findByRole("button", { name: "Start playing" })).toBeInTheDocument();
    await waitFor(() => expect(localStorage.getItem("pokerlab.kuhn.game")).toBeNull());
  });
});

describe("training", () => {
  it("trains, shows convergence, saves, and plays a checkpoint", async () => {
    const api = fake();
    show(api);
    await userEvent.click(await screen.findByRole("button", { name: "train" }));
    await click("Train");
    expect(api.train).toHaveBeenCalledWith("cfr+", 1000, 1);
    expect(await screen.findByText("Finished")).toBeInTheDocument();
    expect(screen.getByTestId("kuhn-exploitability")).toHaveTextContent("100 iterations: 0.0020");
    expect(screen.getByTestId("kuhn-value")).toHaveTextContent("exact: −1/18");
    await click("Save checkpoints");
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(api.save).toHaveBeenCalledWith("r1");
    await click("Play the agent after 10 iterations");
    expect(screen.getByLabelText("Opponent")).toHaveValue("run:r1@10");
    await click("Start playing");
    expect(api.newGame).toHaveBeenCalledWith("run:r1@10");
  });

  it("resumes a training run that a restart interrupted, or discards it", async () => {
    localStorage.setItem("pokerlab.kuhn.run", "r1");
    const cut = run({ status: "interrupted", resumable: true, checkpoints: [cp(1, 0.4)] });
    const api = fake({ run: vi.fn().mockResolvedValueOnce(cut).mockResolvedValue(run()) });
    const first = render(<KuhnView token={null} link={vi.fn()} api={api} pollMs={5} />);
    await userEvent.click(await screen.findByRole("button", { name: "train" }));
    const box = within(await screen.findByTestId("kuhn-run"));
    expect(box.getByRole("status")).toHaveTextContent("Interrupted when PokerLab closed");
    await userEvent.click(box.getByRole("button", { name: "Resume" }));
    expect(api.resume).toHaveBeenCalledWith("r1");
    await waitFor(() => expect(box.getByRole("status")).toHaveTextContent("Finished"));
    first.unmount();

    const old = fake({ run: vi.fn(async () => ({ ...cut, resumable: false })) });
    render(<KuhnView token={null} link={vi.fn()} api={old} pollMs={5} />);
    await userEvent.click(await screen.findByRole("button", { name: "train" }));
    const again = within(await screen.findByTestId("kuhn-run"));
    expect(again.queryByRole("button", { name: "Resume" })).toBeNull();
    await userEvent.click(again.getByRole("button", { name: "Discard" }));
    await waitFor(() => expect(screen.queryByTestId("kuhn-run")).toBeNull());
    expect(old.stop).toHaveBeenCalledWith("r1");
    expect(localStorage.getItem("pokerlab.kuhn.run")).toBeNull();
  });

  it("refuses too many iterations and asks for a seed only when chance is used", async () => {
    show(fake());
    await userEvent.click(await screen.findByRole("button", { name: "train" }));
    expect(screen.queryByLabelText("Seed")).toBeNull();
    const n = screen.getByLabelText(/^Iterations/);
    await userEvent.clear(n);
    await userEvent.type(n, "50000");
    expect(screen.getByRole("button", { name: "Train" })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Algorithm"), "external");
    expect(screen.getByRole("button", { name: "Train" })).toBeEnabled();
    expect(screen.getByLabelText("Seed")).toBeInTheDocument();
  });

  it("waits for a new profile before saving", async () => {
    localStorage.setItem("pokerlab.kuhn.run", "r1");
    const api = fake();
    const { rerender } = show(api, { token: null });
    await userEvent.click(await screen.findByRole("button", { name: "train" }));
    await userEvent.click(await screen.findByRole("button", { name: "Save checkpoints" }));
    expect(api.save).not.toHaveBeenCalled();
    rerender(<KuhnView token="new" link={async () => {}} api={api} pollMs={5} />);
    await waitFor(() => expect(api.save).toHaveBeenCalledTimes(1));
  });

  it("deletes a saved strategy only after a second click", async () => {
    const api = fake({ strategies: vi.fn(async () => ({ strategies: [{ ...run(), id: "s1", t: 1 }] })) });
    show(api);
    await userEvent.click(await screen.findByRole("button", { name: "train" }));
    await userEvent.click(await screen.findByRole("button", { name: /^Delete cfr\+/ }));
    expect(api.remove).not.toHaveBeenCalled();
    await click(/^Confirm deleting/);
    expect(api.remove).toHaveBeenCalledWith("s1");
  });
});

describe("comparing", () => {
  it("shows exact results, strategies and a match", async () => {
    const api = fake();
    show(api);
    await userEvent.click(await screen.findByRole("button", { name: "compare" }));
    const matrix = await screen.findByTestId("kuhn-matrix");
    expect(within(matrix).getAllByText("+0.125")).toHaveLength(6);
    expect(screen.getByTestId("kuhn-strategies")).toHaveTextContent("0%–33%");
    await click("Remove Random");
    await waitFor(() => expect(api.compare).toHaveBeenLastCalledWith(["exact", "preset:cfr+-1000", "preset:cfr-10"]));
    await click("Play match");
    expect(await screen.findByTestId("kuhn-match")).toHaveTextContent("CFR+ against Random: +0.140 antes per hand (95% interval +0.110 to +0.170). Exact: +0.139.");
    await click("Again with new cards");
    expect(api.match).toHaveBeenLastCalledWith("preset:cfr+-1000", "fixed:random", 10000, 2);
  });
});

it("offers a retry when the server cannot be reached", async () => {
  const load = vi.fn().mockRejectedValueOnce(new ApiError("Cannot reach the PokerLab server.", 0)).mockResolvedValue(info);
  show(fake({ info: load }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach");
  await click("Retry");
  expect(await screen.findByTestId("kuhn")).toBeInTheDocument();
});

it("writes small exploitabilities as plain decimals and rounding error as zero", () => {
  expect([5.6e-17, 8.7e-5, 6.7e-6, 0.0962].map(antes)).toEqual(["0", "0.000087", "0.0000067", "0.0962"]);
});
