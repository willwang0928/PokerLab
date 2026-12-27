import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, kuhnApi } from "../lib/api";
import { type AgentGroup, agentGroups, agentLabel, antes, CARD_NAME, CARDS, hasAgent, num, pct0, range, signedAntes, SITUATIONS, situation } from "../lib/kuhn";
import type { KuhnComparison, KuhnGame, KuhnInfo, KuhnMatch, KuhnRun, KuhnStrategy, KuhnSummary } from "../types";
import { ConvergenceCharts, MatchChart } from "./KuhnCharts";
import { PlayingCard } from "./PlayingCard";

type Api = typeof kuhnApi;
const VALUE = -1 / 18;
const ACTIVE = (r: KuhnRun | null) => r?.status === "queued" || r?.status === "running";
const RUN_KEY = "pokerlab.kuhn.run";
const GAME_KEY = "pokerlab.kuhn.game";

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong talking to the server.");

function remember(key: string, id: string | null) {
  try {
    if (id) localStorage.setItem(key, id);
    else localStorage.removeItem(key);
  } catch {
    /* a convenience only */
  }
}
function recall(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

interface Props {
  token: string | null;
  /** Creates the profile that decisions and strategies are saved to, if there is none. */
  link: () => Promise<void>;
  api?: Api;
  pollMs?: number;
}

/** Kuhn poker: play trained agents, train them, and compare them. */
export function KuhnView({ token, link, api = kuhnApi, pollMs = 300 }: Props) {
  const [tab, setTab] = useState<"play" | "train" | "compare">("play");
  const [info, setInfo] = useState<KuhnInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [run, setRun] = useState<KuhnRun | null>(null);
  const [saved, setSaved] = useState<KuhnStrategy[]>([]);
  const [opponent, setOpponent] = useState("preset:cfr+-1000");

  const load = useCallback(() => {
    setError(null);
    api.info().then(setInfo, (e) => setError(errorText(e)));
  }, [api]);
  useEffect(load, [load]);

  // The run from before the page was left, if the server still has it.
  useEffect(() => {
    const id = recall(RUN_KEY);
    if (id) api.run(id).then(setRun, () => remember(RUN_KEY, null));
  }, [api]);

  const loadSaved = useCallback(async () => {
    if (!token) return setSaved([]);
    try {
      setSaved((await api.strategies()).strategies);
    } catch {
      /* the built-in agents still work */
    }
  }, [api, token]);
  useEffect(() => void loadSaved(), [loadSaved]);

  useEffect(() => {
    if (!run || !ACTIVE(run)) return;
    let live = true;
    const t = setTimeout(() => {
      api.run(run.id).then(
        (r) => live && setRun(r),
        (e) => {
          if (!live) return;
          // Gone after a restart; anything else is worth another try.
          setRun(e instanceof ApiError && e.status === 404 ? null : { ...run });
        },
      );
    }, pollMs);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [api, run, pollMs]);

  const groups = useMemo(() => (info ? agentGroups(info.agents, run, saved) : []), [info, run, saved]);

  if (error)
    return (
      <section role="alert" className="surface flex flex-wrap items-center gap-3 rounded-2xl p-5 text-sm text-orange-100">
        <span className="flex-1">{error}</span>
        <button type="button" className="btn-dark rounded-xl px-3 py-1.5 text-xs font-semibold" onClick={load}>
          Retry
        </button>
      </section>
    );
  if (!info) return <div className="surface rounded-2xl p-6 text-slate-400">Loading Kuhn poker…</div>;

  return (
    <div className="flex w-full flex-col gap-4" data-testid="kuhn">
      <section className="surface flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl p-4">
        <div className="min-w-0 flex-1 basis-80">
          <h2 className="font-display text-[19px] font-bold text-amber-50">Kuhn poker</h2>
          <p className="text-xs text-slate-400">
            Three cards: king, queen, jack. Each player antes 1 and gets one card; there is a single bet of 1. Small enough that perfect play is known
            exactly, so every agent and every decision here is measured against the truth.
          </p>
        </div>
        <div className="flex rounded-xl bg-black/20 p-0.5" role="group" aria-label="Kuhn poker section">
          {(["play", "train", "compare"] as const).map((t) => (
            <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}
              className={`rounded-[10px] px-3 py-1.5 text-xs font-semibold capitalize ${tab === t ? "bg-amber-300 text-slate-950" : "text-slate-300 hover:text-white"}`}>
              {t}
            </button>
          ))}
        </div>
      </section>
      {tab === "play" && <Play api={api} groups={groups} opponent={opponent} onOpponent={setOpponent} token={token} link={link} />}
      {tab === "train" && (
        <Train api={api} info={info} run={run} saved={saved} token={token} link={link} onSaved={loadSaved}
          onRun={(r) => {
            setRun(r);
            remember(RUN_KEY, r?.id ?? null);
          }}
          onPlay={(ref) => {
            setOpponent(ref);
            setTab("play");
          }} />
      )}
      {tab === "compare" && <Compare api={api} info={info} groups={groups} />}
    </div>
  );
}

function AgentSelect({ label, groups, value, onChange }: { label: string; groups: AgentGroup[]; value: string; onChange: (ref: string) => void }) {
  return (
    <label className="flex min-w-0 max-w-full flex-col gap-1 text-xs text-slate-400">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="w-80 max-w-full rounded-lg bg-slate-900 px-2 py-1.5 text-sm text-slate-100 ring-1 ring-white/10">
        {!hasAgent(groups, value) && <option value={value}>No longer available</option>}
        {groups.map((g) => (
          <optgroup key={g.label} label={g.label}>
            {g.options.map((o) => (
              <option key={o.ref} value={o.ref}>
                {o.label}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </label>
  );
}

const Problem = ({ children }: { children: ReactNode }) => (
  <p role="alert" className="text-sm text-orange-100">
    {children}
  </p>
);

// ------------------------------------------------------------------ play

function Play({ api, groups, opponent, onOpponent, token, link }: {
  api: Api;
  groups: AgentGroup[];
  opponent: string;
  onOpponent: (ref: string) => void;
  token: string | null;
  link: () => Promise<void>;
}) {
  const [game, setGame] = useState<KuhnGame | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<KuhnSummary | null>(null);
  const [unsaved, setUnsaved] = useState(false);
  const inFlight = useRef(false);

  useEffect(() => {
    const id = recall(GAME_KEY);
    if (!id) return;
    api.game(id).then(
      (g) => {
        setGame(g);
        onOpponent(g.opponent.ref);
      },
      () => remember(GAME_KEY, null),
    );
    // Only when the page opens.
  }, [api]);

  const handOver = Boolean(game?.result);
  useEffect(() => {
    if (!token) return setSummary(null);
    let live = true;
    api.summary().then(
      (s) => live && setSummary(s),
      () => {},
    );
    return () => {
      live = false;
    };
  }, [api, token, handOver]);

  const call = async (f: () => Promise<KuhnGame>) => {
    if (inFlight.current) return; // a double click must not play twice
    inFlight.current = true;
    setBusy(true);
    setError(null);
    try {
      const g = await f();
      setGame(g);
      remember(GAME_KEY, g.id);
      if (g.saved !== undefined) setUnsaved(!g.saved);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404 && game) setGame(null);
      setError(errorText(e));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };
  const start = () =>
    call(async () => {
      await link();
      return api.newGame(opponent);
    });

  const changed = game !== null && game.opponent.ref !== opponent;
  const last = game?.betting.at(-1);
  return (
    <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]">
      <section className="surface flex flex-col gap-4 rounded-2xl p-4" aria-label="Table">
        <div className="flex flex-wrap items-end gap-3">
          <AgentSelect label="Opponent" groups={groups} value={opponent} onChange={onOpponent} />
          {(!game || changed) && (
            <button type="button" className="btn-gold rounded-xl px-4 py-2 text-sm font-semibold" disabled={busy || !hasAgent(groups, opponent)} onClick={() => void start()}>
              {game ? "Switch opponent" : "Start playing"}
            </button>
          )}
          {game && (
            <span className="ml-auto text-xs text-slate-400">
              Hand <b className="text-slate-100">#{game.hand_number}</b> · Result <b className="tabular-nums text-slate-100" data-testid="kuhn-net">{signedAntes(game.net, 0)}</b> antes
            </span>
          )}
        </div>
        {error && <Problem>{error}</Problem>}
        {game && (
          <>
            <div className="flex items-start justify-center gap-10 py-2 sm:gap-16">
              <Hand name={game.opponent.label} card={game.result?.opponent_card ?? null} k={`o${game.hand_number}`} />
              <div className="self-center text-center">
                <div className="eyebrow text-slate-500">Pot</div>
                <div className="font-display text-2xl font-bold tabular-nums text-amber-50">{game.pot}</div>
              </div>
              <Hand name="You" card={game.card} k={`y${game.hand_number}`} />
            </div>
            <p className="min-h-10 text-center text-sm text-slate-300" role="status">
              {game.betting.length > 0 && <span className="block text-xs text-slate-500">{narrate(game)}</span>}
              {game.result ? resultText(game) : last === "bet" ? "You face a bet of 1." : game.position === "first" ? "You act first." : "Your opponent checked."}
            </p>
            <div className="flex flex-wrap justify-center gap-3">
              {game.result ? (
                <button type="button" className="btn-gold rounded-xl px-6 py-2.5 text-sm font-semibold" disabled={busy} onClick={() => void call(() => api.deal(game.id))}>
                  Next hand
                </button>
              ) : (
                game.legal.map((l) => (
                  <button key={l.action} type="button" disabled={busy} onClick={() => void call(() => api.act(game.id, l.action))}
                    className={`${l.action === "b" ? "btn-gold" : "btn-dark"} min-w-28 rounded-xl px-5 py-2.5 text-sm font-semibold capitalize`}>
                    {l.label}
                  </button>
                ))
              )}
            </div>
            {unsaved && <p className="text-center text-xs text-amber-200">Your last decision could not be saved. You can keep playing.</p>}
            {game.review && <Review game={game} />}
          </>
        )}
      </section>
      <Record summary={summary} />
    </div>
  );
}

function Hand({ name, card, k }: { name: string; card: string | null; k: string }) {
  return (
    <div className="flex w-28 flex-col items-center gap-2 text-center">
      <PlayingCard key={k} code={card ? `${card}s` : null} faceUp={card !== null} size="lg" />
      <span className="text-xs font-semibold text-slate-300">{name}</span>
    </div>
  );
}

function narrate(g: KuhnGame): string {
  const you = g.position === "first" ? 0 : 1;
  return g.betting.map((a, i) => (i % 2 === you ? `you ${a}` : `opponent ${a}s`)).join(", ").replace(/^./, (c) => c.toUpperCase());
}

function resultText(g: KuhnGame): string {
  const r = g.result!;
  const won = r.net > 0;
  const n = Math.abs(r.net);
  const how = r.showdown ? `at showdown against the ${CARD_NAME[r.opponent_card ?? ""]?.toLowerCase()}` : won ? "because your opponent folded" : "by folding";
  return `You ${won ? "win" : "lose"} ${n} ${n === 1 ? "ante" : "antes"} ${how}.`;
}

function Review({ game }: { game: KuhnGame }) {
  return (
    <div className="border-t border-white/5 pt-3" data-testid="kuhn-review">
      <h3 className="eyebrow text-slate-500">Your decisions</h3>
      <ul className="mt-2 flex flex-col gap-2 text-sm text-slate-300">
        {game.review!.map((d) => {
          const e = d.estimates;
          const good = e.ev_loss < 1e-6;
          const [pass, bet] = d.legal;
          return (
            <li key={d.infoset} className="rounded-xl bg-black/20 p-3">
              <div className="flex flex-wrap justify-between gap-x-3">
                <span>{situation(d.infoset)}. You chose to <b className="text-slate-100">{d.action}</b>.</span>
                <span className={good ? "text-emerald-300" : "text-orange-200"}>{good ? "Best against this opponent" : `Gave up ${e.ev_loss.toFixed(3)} antes`}</span>
              </div>
              <div className="mt-1 text-xs tabular-nums text-slate-400">
                Expected result: {pass} {signedAntes(e.values.p)}, {bet} {signedAntes(e.values.b)}. Perfect play {bet === "call" ? "calls" : "bets"} here {range(e.equilibrium_bet_range)} of the time.
              </div>
            </li>
          );
        })}
      </ul>
      <p className="mt-2 text-xs text-slate-500">
        Judged on what you knew: your card, the betting and how this opponent plays. Neither the other card nor the result counts.
      </p>
    </div>
  );
}

function Record({ summary }: { summary: KuhnSummary | null }) {
  return (
    <section className="surface rounded-2xl p-4" aria-label="Your record" data-testid="kuhn-record">
      <h3 className="font-display text-base font-bold text-amber-50">Your record</h3>
      {!summary?.decisions ? (
        <p className="mt-1 text-xs text-slate-400">Decisions are saved as you make them. Your habits and results appear here.</p>
      ) : (
        <>
          <p className="mt-1 text-xs text-slate-400">
            {num(summary.hands)} {summary.hands === 1 ? "hand" : "hands"}, {signedAntes(summary.net, 0)} antes.
            {summary.ev_loss_per_hand !== null && <> Mistakes cost {summary.ev_loss_per_hand.toFixed(3)} antes per hand on average.</>}
          </p>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs tabular-nums text-slate-300">
              <thead className="text-slate-500">
                <tr>
                  <th className="pb-1 pr-2 font-medium">Situation</th>
                  <th className="pb-1 pr-2 font-medium">You bet or call</th>
                  <th className="pb-1 font-medium">Perfect play</th>
                </tr>
              </thead>
              <tbody>
                {summary.infosets.map((s) => (
                  <tr key={s.infoset} className="border-t border-white/5 align-top">
                    <td className="py-1.5 pr-2">{situation(s.infoset)}</td>
                    <td className="py-1.5 pr-2">
                      {pct0(s.bet_rate)}
                      <span className="block text-slate-500">
                        {pct0(s.low)}–{pct0(s.high)}, n={s.decisions}
                      </span>
                    </td>
                    <td className="py-1.5">{range(s.equilibrium)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            The smaller figures are 95% intervals. Departing from perfect play is right against an opponent who makes mistakes.
          </p>
          <h4 className="eyebrow mt-3 text-slate-500">By opponent</h4>
          <ul className="mt-1 text-xs text-slate-300">
            {summary.opponents.map((o) => (
              <li key={o.label} className="flex justify-between gap-3 py-0.5">
                <span>{o.label}</span>
                <span className="tabular-nums">
                  {signedAntes(o.net, 0)} in {num(o.hands)}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ train

function Train({ api, info, run, saved, token, link, onRun, onSaved, onPlay }: {
  api: Api;
  info: KuhnInfo;
  run: KuhnRun | null;
  saved: KuhnStrategy[];
  token: string | null;
  link: () => Promise<void>;
  onRun: (r: KuhnRun | null) => void;
  onSaved: () => Promise<void>;
  onPlay: (ref: string) => void;
}) {
  const [algorithm, setAlgorithm] = useState("cfr+");
  const [iterations, setIterations] = useState("1000");
  const [seed, setSeed] = useState("1");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [wantSave, setWantSave] = useState<string | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const algo = info.algorithms.find((a) => a.id === algorithm)!;
  const n = Number(iterations);
  const valid = Number.isInteger(n) && n >= 1 && n <= algo.max_iterations && /^\d{1,9}$/.test(seed);

  const guard = async (f: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await f();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  // Saving needs a profile. A new one arrives with the next render, so the save waits for it.
  useEffect(() => {
    if (!wantSave || !token) return;
    setWantSave(null);
    void guard(async () => {
      const r = await api.save(wantSave);
      await onSaved();
      setNote(r.new ? "Saved." : "This training run was already saved.");
    });
  }, [wantSave, token]);

  return (
    <>
      <section className="surface flex flex-col gap-3 rounded-2xl p-4" aria-label="Train an agent">
        <p className="text-xs text-slate-400">
          Counterfactual regret minimisation: the agent plays against itself and shifts towards the actions it regrets not taking. Its average strategy
          approaches perfect play.
        </p>
        <form className="flex flex-wrap items-end gap-3 text-xs text-slate-400"
          onSubmit={(e) => {
            e.preventDefault();
            void guard(async () => onRun(await api.train(algorithm, n, Number(seed))));
          }}>
          <label className="flex max-w-full flex-col gap-1">
            Algorithm
            <select value={algorithm} onChange={(e) => setAlgorithm(e.target.value)} className="max-w-full rounded-lg bg-slate-900 px-2 py-1.5 text-sm text-slate-100 ring-1 ring-white/10">
              {info.algorithms.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.id}: {a.about.toLowerCase()}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            Iterations (up to {num(algo.max_iterations)})
            <input type="number" min={1} max={algo.max_iterations} value={iterations} onChange={(e) => setIterations(e.target.value)} className="w-40 rounded-lg bg-slate-900 px-2 py-1.5 text-sm text-slate-100 ring-1 ring-white/10" />
          </label>
          {algo.random && (
            <label className="flex flex-col gap-1">
              Seed
              <input type="number" min={0} value={seed} onChange={(e) => setSeed(e.target.value)} className="w-28 rounded-lg bg-slate-900 px-2 py-1.5 text-sm text-slate-100 ring-1 ring-white/10" />
            </label>
          )}
          <button type="submit" className="btn-gold rounded-xl px-4 py-2 text-sm font-semibold disabled:opacity-50" disabled={!valid || busy || ACTIVE(run)}>
            Train
          </button>
        </form>
        {error && <Problem>{error}</Problem>}
      </section>
      {run && (
        <section className="surface flex flex-col gap-3 rounded-2xl p-4" aria-label="Training run" data-testid="kuhn-run">
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="font-display text-base font-bold text-amber-50">
              {run.algorithm}, {num(run.iterations)} iterations
            </h3>
            <span className="text-xs text-slate-400" role="status">
              {{ queued: "Waiting…", running: "Training…", done: "Finished", stopped: "Stopped early; the checkpoints it reached are complete", failed: "Failed",
                interrupted: run.resumable ? "Interrupted when PokerLab closed" : "Interrupted, and PokerLab was updated since: discard it and train again",
                discarded: "Discarded" }[run.status]}
            </span>
            <span className="ml-auto flex items-center gap-2 text-xs">
              {note && <span className="text-emerald-300">{note}</span>}
              {run.status === "interrupted" && (
                <>
                  {run.resumable && (
                    <button type="button" className="btn-gold rounded-lg px-3 py-1.5 font-semibold" disabled={busy} onClick={() => void guard(async () => onRun(await api.resume(run.id)))}>
                      Resume
                    </button>
                  )}
                  <button type="button" className="btn-dark rounded-lg px-3 py-1.5 font-semibold" disabled={busy}
                    onClick={() => void guard(async () => {
                      await api.stop(run.id);
                      onRun(null);
                    })}>
                    Discard
                  </button>
                </>
              )}
              {ACTIVE(run) ? (
                <button type="button" className="btn-dark rounded-lg px-3 py-1.5 font-semibold" onClick={() => void guard(async () => onRun(await api.stop(run.id)))}>
                  Stop
                </button>
              ) : (
                run.checkpoints.length > 0 && (
                  <button type="button" className="btn-dark rounded-lg px-3 py-1.5 font-semibold disabled:opacity-50" disabled={busy || wantSave !== null}
                    onClick={() => void guard(async () => {
                      await link();
                      setWantSave(run.id);
                    })}>
                    Save checkpoints
                  </button>
                )
              )}
            </span>
          </div>
          <ConvergenceCharts checkpoints={run.checkpoints} value={VALUE} />
          <Checkpoints run={run} onPlay={(i) => onPlay(`run:${run.id}@${i}`)} />
        </section>
      )}
      <section className="surface rounded-2xl p-4" aria-label="Saved strategies" data-testid="kuhn-saved">
        <h3 className="font-display text-base font-bold text-amber-50">Saved strategies</h3>
        {saved.length === 0 ? (
          <p className="mt-1 text-xs text-slate-400">None yet. A saved run keeps every checkpoint, ready to play or compare.</p>
        ) : (
          <ul className="mt-2 text-sm text-slate-300">
            {saved.map((s) => {
              const c = s.checkpoints.at(-1)!;
              const name = `${s.algorithm}, ${num(c.iterations)} iterations, seed ${s.seed}`;
              return (
                <li key={s.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-white/5 py-2">
                  <span className="mr-auto">
                    {name}
                    <span className="block text-xs text-slate-500">
                      Exploitability {antes(c.exploitability)}, saved {new Date(s.t).toLocaleDateString()}
                    </span>
                  </span>
                  <button type="button" className="btn-dark rounded-lg px-3 py-1.5 text-xs font-semibold" aria-label={`Play ${name}`} onClick={() => onPlay(`saved:${s.id}@${c.iterations}`)}>
                    Play
                  </button>
                  <button type="button" className="btn-dark rounded-lg px-3 py-1.5 text-xs font-semibold" aria-label={`${asking === s.id ? "Confirm deleting" : "Delete"} ${name}`}
                    onBlur={() => setAsking(null)}
                    onClick={() => {
                      if (asking !== s.id) return setAsking(s.id);
                      setAsking(null);
                      void guard(async () => {
                        await api.remove(s.id);
                        await onSaved();
                      });
                    }}>
                    {asking === s.id ? "Really delete?" : "Delete"}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </>
  );
}

function Checkpoints({ run, onPlay }: { run: KuhnRun; onPlay: (iterations: number) => void }) {
  if (!run.checkpoints.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs tabular-nums text-slate-300">
        <thead className="text-slate-500">
          <tr>
            {["Iterations", "Exploitability", "Game value", "Nodes visited", "Training time", ""].map((h) => (
              <th key={h} className="pb-1 pr-4 font-medium">{h || <span className="sr-only">Play</span>}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...run.checkpoints].reverse().map((c) => (
            <tr key={c.iterations} className="border-t border-white/5">
              <td className="py-1 pr-4">{num(c.iterations)}</td>
              <td className="py-1 pr-4">{antes(c.exploitability)}</td>
              <td className="py-1 pr-4">{signedAntes(c.value, 4)}</td>
              <td className="py-1 pr-4">{num(c.nodes)}</td>
              <td className="py-1 pr-4">{c.seconds < 1 ? `${Math.round(c.seconds * 1000)} ms` : `${c.seconds.toFixed(1)} s`}</td>
              <td className="py-1 text-right">
                <button type="button" className="btn-dark rounded-md px-2 py-0.5 font-semibold" aria-label={`Play the agent after ${num(c.iterations)} iterations`} onClick={() => onPlay(c.iterations)}>
                  Play
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ------------------------------------------------------------------ compare

const MATCH_HANDS = [1_000, 10_000, 100_000];

function Compare({ api, info, groups }: { api: Api; info: KuhnInfo; groups: AgentGroup[] }) {
  const [chosen, setChosen] = useState<string[]>(["exact", "preset:cfr+-1000", "preset:cfr-10", "fixed:random"]);
  const [adding, setAdding] = useState("fixed:maniac");
  const [result, setResult] = useState<KuhnComparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!chosen.length) return setResult(null);
    let live = true;
    setError(null);
    api.compare(chosen).then(
      (r) => live && setResult(r),
      (e) => live && setError(errorText(e)),
    );
    return () => {
      live = false;
    };
  }, [api, chosen]);

  return (
    <>
      <section className="surface flex flex-col gap-3 rounded-2xl p-4" aria-label="Compare strategies">
        <div className="flex flex-wrap items-end gap-3">
          <AgentSelect label="Add an agent (up to 8)" groups={groups} value={adding} onChange={setAdding} />
          <button type="button" className="btn-dark rounded-xl px-3 py-2 text-xs font-semibold disabled:opacity-50"
            disabled={chosen.length >= 8 || chosen.includes(adding) || !hasAgent(groups, adding)} onClick={() => setChosen([...chosen, adding])}>
            Add
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          {chosen.map((r) => (
            <button key={r} type="button" className="btn-dark rounded-lg px-2.5 py-1 text-xs" aria-label={`Remove ${agentLabel(groups, r)}`} onClick={() => setChosen(chosen.filter((x) => x !== r))}>
              {agentLabel(groups, r)} <span aria-hidden>×</span>
            </button>
          ))}
        </div>
        {error && <Problem>{error}</Problem>}
        {result && <Comparison result={result} />}
      </section>
      <Match api={api} groups={groups} maxHands={info.max_match_hands} />
    </>
  );
}

const head = "pb-1.5 pr-4 align-bottom font-medium";
const cell = "py-1.5 pr-4";

function Comparison({ result }: { result: KuhnComparison }) {
  const { agents, matrix, equilibrium } = result;
  return (
    <div className="flex flex-col gap-5 text-left text-xs tabular-nums text-slate-300">
      <div className="overflow-x-auto">
        <h3 className="mb-1 text-sm font-semibold text-slate-100">Winnings of each row against each column</h3>
        <p className="mb-2 text-slate-500">Antes per hand, each seat equally often. Calculated exactly, not simulated.</p>
        <table className="w-full" data-testid="kuhn-matrix">
          <thead className="text-slate-500">
            <tr>
              <th className={head}>Agent</th>
              <th className={head}>Exploitability</th>
              {agents.map((a) => <th key={a.ref} className={head}>vs {a.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {agents.map((a, i) => (
              <tr key={a.ref} className="border-t border-white/5">
                <th className={`${cell} font-semibold text-slate-100`}>{a.label}</th>
                <td className={cell}>{antes(a.exploitability)}</td>
                {matrix[i].map((v, j) => (
                  <td key={agents[j].ref} className={`${cell} ${Math.abs(v) < 0.0005 ? "text-slate-500" : v > 0 ? "text-sky-300" : "text-orange-300"}`}>{signedAntes(v)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="overflow-x-auto">
        <h3 className="mb-2 text-sm font-semibold text-slate-100">How often each agent bets or calls</h3>
        <table className="w-full" data-testid="kuhn-strategies">
          <thead className="text-slate-500">
            <tr>
              <th className={head}>Situation</th>
              <th className={head}>Card</th>
              <th className={head}>Perfect play</th>
              {agents.map((a) => <th key={a.ref} className={head}>{a.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {SITUATIONS.flatMap((s) =>
              CARDS.map((c, k) => (
                <tr key={c + s.suffix} className={k === 0 ? "border-t border-white/10" : ""}>
                  <td className={cell}>{k === 0 ? `${s.text}: ${s.bet}` : ""}</td>
                  <td className={cell}>{CARD_NAME[c]}</td>
                  <td className={`${cell} text-slate-100`}>{range(equilibrium[`${c}:${s.suffix}`])}</td>
                  {agents.map((a) => <td key={a.ref} className={cell}>{pct0(a.bet[`${c}:${s.suffix}`])}</td>)}
                </tr>
              )),
            )}
          </tbody>
        </table>
        <p className="mt-2 text-slate-500">
          Perfect play is a family of strategies, so some figures are ranges. They move together: being inside every range is not enough to be unexploitable.
        </p>
      </div>
    </div>
  );
}

function Match({ api, groups, maxHands }: { api: Api; groups: AgentGroup[]; maxHands: number }) {
  const [a, setA] = useState("preset:cfr+-1000");
  const [b, setB] = useState("fixed:random");
  const [hands, setHands] = useState(10_000);
  const [seed, setSeed] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [m, setM] = useState<{ a: string; b: string; r: KuhnMatch } | null>(null);
  const play = async (s: number) => {
    setBusy(true);
    setError(null);
    try {
      setM({ a: agentLabel(groups, a), b: agentLabel(groups, b), r: await api.match(a, b, hands, s) });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="surface flex flex-col gap-3 rounded-2xl p-4" aria-label="Agent match">
      <div>
        <h3 className="font-display text-base font-bold text-amber-50">Play a match</h3>
        <p className="text-xs text-slate-400">Simulated hands beside the exact answer, to see how long luck hides the difference.</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <AgentSelect label="First agent" groups={groups} value={a} onChange={setA} />
        <AgentSelect label="Second agent" groups={groups} value={b} onChange={setB} />
        <label className="flex flex-col gap-1 text-xs text-slate-400">
          Hands
          <select value={hands} onChange={(e) => setHands(Number(e.target.value))} className="rounded-lg bg-slate-900 px-2 py-1.5 text-sm text-slate-100 ring-1 ring-white/10">
            {MATCH_HANDS.filter((h) => h <= maxHands).map((h) => <option key={h} value={h}>{num(h)}</option>)}
          </select>
        </label>
        <button type="button" className="btn-gold rounded-xl px-4 py-2 text-sm font-semibold disabled:opacity-50" disabled={busy || !hasAgent(groups, a) || !hasAgent(groups, b)} onClick={() => void play(seed)}>
          Play match
        </button>
        {m && (
          <button type="button" className="btn-dark rounded-xl px-3 py-2 text-xs font-semibold disabled:opacity-50" disabled={busy}
            onClick={() => {
              setSeed(seed + 1);
              void play(seed + 1);
            }}>
            Again with new cards
          </button>
        )}
      </div>
      {error && <Problem>{error}</Problem>}
      {m && (
        <div data-testid="kuhn-match">
          <p className="mb-2 text-sm text-slate-300">
            {m.a} against {m.b}: <b className="text-slate-100">{signedAntes(m.r.mean)}</b> antes per hand
            {m.r.low !== null && m.r.high !== null && <> (95% interval {signedAntes(m.r.low)} to {signedAntes(m.r.high)})</>}. Exact: <b className="text-slate-100">{signedAntes(m.r.exact)}</b>.
            <span className="ml-2 text-xs text-slate-500">{num(m.r.hands)} hands, seed {m.r.seed}</span>
          </p>
          <MatchChart series={m.r.series} exact={m.r.exact} />
        </div>
      )}
    </section>
  );
}
