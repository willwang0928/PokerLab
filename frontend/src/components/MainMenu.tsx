import { motion } from "motion/react";
import { type ReactNode, useEffect, useRef } from "react";
import { signed } from "../lib/analytics";
import { formatChips } from "../lib/betting";
import type { SavedMatch } from "../lib/match";
import { type SessionTally, summarize } from "../lib/session";
import type { GameConfig } from "../types";
import { PlayingCard } from "./PlayingCard";
import { DIFFICULTY_LABEL } from "./StartScreen";
import { SuitIcon } from "./SuitIcon";

export type Destination = "train" | "history" | "progress" | "stats" | "lab" | "kuhn";

const PLACES: { id: Destination; title: string; text: string }[] = [
  { id: "train", title: "Training", text: "Practise single decisions" },
  { id: "history", title: "Hand history", text: "Replay and review your hands" },
  { id: "progress", title: "Progress", text: "Skills, leaks and saved data" },
  { id: "stats", title: "Statistics", text: "Results over time" },
  { id: "lab", title: "Simulation Lab", text: "AI against AI, with statistics" },
  { id: "kuhn", title: "Kuhn poker", text: "Three-card game theory" },
];

const FAN = ["Ah", "Kc", "Qd", "Js"];

interface Props {
  config: GameConfig;
  busy: boolean;
  error: string | null;
  /** The match in progress, which can be returned to. */
  session: SessionTally | null;
  playing: boolean;
  /** A match cut short by a crash or a quit, which can be continued. */
  interrupted?: SavedMatch | null;
  onContinue?: () => void;
  onPlay: () => void;
  onResume: () => void;
  onSetup: () => void;
  onGo: (to: Destination) => void;
}

/** The first screen: sit down at once with the last settings, or go anywhere else. */
export function MainMenu({ config, busy, error, session, playing, interrupted, onContinue, onPlay, onResume, onSetup, onGo }: Props) {
  const primary = useRef<HTMLButtonElement>(null);
  useEffect(() => primary.current?.focus({ preventScroll: true }), []);
  const match = playing ? null : interrupted;
  const back = playing || Boolean(match);
  const tally = playing ? session : match?.tally;
  const s = tally ? summarize(tally) : null;
  return (
    <motion.main
      className="menu fixed inset-0 z-40 overflow-y-auto"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, scale: 1.03, transition: { duration: 0.22, ease: "easeIn" } }}
      transition={{ duration: 0.25 }}
      aria-labelledby="menu-title"
      data-testid="main-menu"
    >
      <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col items-center justify-center gap-7 px-4 py-8">
        <div className="flex flex-col items-center text-center">
          <div className="relative mb-4 flex h-[130px] w-[300px] items-end justify-center" aria-hidden>
            {FAN.map((code, i) => (
              <motion.div
                key={code}
                className="menu-card absolute bottom-3"
                initial={{ rotate: 0, y: 24, opacity: 0 }}
                animate={{ rotate: (i - 1.5) * 15, y: 0, opacity: 1 }}
                transition={{ type: "spring", stiffness: 130, damping: 15, delay: 0.05 * i }}
              >
                <PlayingCard code={code} />
              </motion.div>
            ))}
            <span className="menu-mark relative grid h-[72px] w-[72px] place-items-center rounded-[21px] text-white">
              <SuitIcon suit="s" className="h-9 w-9 drop-shadow" />
            </span>
          </div>
          <h1 id="menu-title" className="font-display text-[46px] font-bold leading-none text-amber-50">
            PokerLab
          </h1>
          <p className="eyebrow mt-3 text-amber-200/80">Heads-up No-Limit Hold'em</p>
        </div>

        <div className="flex w-full max-w-sm flex-col gap-2.5">
          {error && (
            <p role="alert" className="rounded-xl bg-rose-500/10 px-3 py-2 text-center text-sm text-rose-300 ring-1 ring-rose-400/30">
              {error}
            </p>
          )}
          {back && (
            <button ref={primary} type="button" disabled={busy} onClick={playing ? onResume : onContinue} className="btn-gold rounded-2xl px-4 py-3 text-center">
              <span className="block text-lg font-bold">{playing ? "Return to the table" : "Continue your match"}</span>
              {s && s.hands > 0 && (
                <span className="block text-xs font-medium tabular-nums opacity-75">
                  {s.hands} {s.hands === 1 ? "hand" : "hands"} played, {signed(s.net, 0)} chips
                </span>
              )}
            </button>
          )}
          <button
            ref={back ? undefined : primary}
            type="button"
            disabled={busy}
            onClick={onPlay}
            aria-label={back ? "Start a new match" : "Take a seat"}
            aria-describedby="menu-table"
            className={`${back ? "btn-dark" : "btn-gold"} rounded-2xl px-4 py-3 text-center transition active:scale-[0.98] disabled:opacity-50`}
          >
            <span className="block text-lg font-bold">{busy ? "Shuffling…" : back ? "Start a new match" : "Take a seat"}</span>
            <span id="menu-table" className="block text-xs font-medium tabular-nums opacity-75">
              {DIFFICULTY_LABEL[config.difficulty]} opponent, {formatChips(config.starting_stack)} chips, blinds {config.small_blind}/{config.big_blind}
            </span>
          </button>
          <button type="button" onClick={onSetup} disabled={busy} className="btn-dark rounded-2xl px-4 py-2.5 text-sm font-semibold">
            Change opponent, stack or blinds
          </button>
        </div>

        <nav aria-label="Other rooms" className="grid w-full grid-cols-2 gap-2 sm:grid-cols-3">
          {PLACES.map((p) => (
            <Place key={p.id} onClick={() => onGo(p.id)} title={p.title}>
              {p.text}
            </Place>
          ))}
        </nav>
      </div>
    </motion.main>
  );
}

function Place({ title, children, onClick }: { title: string; children: ReactNode; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="menu-place rounded-xl px-3.5 py-2.5 text-left transition active:scale-[0.98]">
      <span className="block text-sm font-semibold text-amber-50">{title}</span>
      <span className="block text-xs text-slate-400">{children}</span>
    </button>
  );
}
