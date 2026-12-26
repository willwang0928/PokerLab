import type { KuhnAgent, KuhnCheckpoint, KuhnRun, KuhnStrategy } from "../types";

/** Information sets in reading order, in words. The key is "<card>:<betting>". */
export const SITUATIONS: { suffix: string; text: string; bet: string }[] = [
  { suffix: "", text: "First to act", bet: "bets" },
  { suffix: "pb", text: "Checked, then faces a bet", bet: "calls" },
  { suffix: "p", text: "Second, after a check", bet: "bets" },
  { suffix: "b", text: "Second, facing a bet", bet: "calls" },
];
export const CARDS = ["K", "Q", "J"] as const;
export const CARD_NAME: Record<string, string> = { K: "King", Q: "Queen", J: "Jack" };

export const num = (x: number) => x.toLocaleString("en-US");
/** An exploitability in antes per hand. Small ones need more digits; below 1e-9 is rounding error. */
export const antes = (x: number) => (x < 1e-9 ? "0" : x < 0.001 ? x.toFixed(Math.min(10, 1 - Math.floor(Math.log10(x)))) : x.toFixed(4));
export const signedAntes = (x: number, digits = 3) => {
  const s = Math.abs(x).toFixed(digits);
  return Number(s) === 0 ? s : `${x > 0 ? "+" : "−"}${s}`;
};
export const pct0 = (x: number) => `${Math.round(x * 100)}%`;
export const range = ([lo, hi]: [number, number]) => (hi - lo < 0.005 ? pct0(lo) : `${pct0(lo)}–${pct0(hi)}`);

export function situation(infoset: string): string {
  const [card, history] = infoset.split(":");
  const s = SITUATIONS.find((x) => x.suffix === history);
  return `${CARD_NAME[card]}: ${s ? s.text.toLowerCase() : history}`;
}

export interface AgentGroup {
  label: string;
  options: { ref: string; label: string }[];
}

const points = (kind: "run" | "saved", r: { id: string; algorithm: string; checkpoints: KuhnCheckpoint[] }) =>
  [...r.checkpoints].reverse().map((c) => ({
    ref: `${kind}:${r.id}@${c.iterations}`,
    label: `${r.algorithm} after ${num(c.iterations)} (exploitability ${antes(c.exploitability)})`,
  }));

/** Every agent that can be chosen now: built in, the current run, and saved runs. */
export function agentGroups(agents: KuhnAgent[], run: KuhnRun | null, saved: KuhnStrategy[]): AgentGroup[] {
  const groups: AgentGroup[] = [{ label: "Built in", options: agents.map((a) => ({ ref: a.ref, label: `${a.label}: ${a.note}` })) }];
  if (run?.checkpoints.length) groups.push({ label: "This training run", options: points("run", run) });
  for (const s of saved) {
    groups.push({ label: `Saved: ${s.algorithm}, ${num(s.checkpoints.at(-1)!.iterations)} iterations, seed ${s.seed}`, options: points("saved", s) });
  }
  return groups;
}

export const hasAgent = (groups: AgentGroup[], ref: string) => groups.some((g) => g.options.some((o) => o.ref === ref));
export const agentLabel = (groups: AgentGroup[], ref: string) =>
  groups.flatMap((g) => g.options).find((o) => o.ref === ref)?.label.replace(/[:(].*$/, "").trim() ?? ref;
