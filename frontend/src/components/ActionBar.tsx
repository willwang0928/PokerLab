import { useEffect, useMemo, useRef, useState } from "react";
import { clamp, formatChips, potSizedRaiseTo } from "../lib/betting";
import { restoreFocus, shortcutBlocked } from "../lib/keys";
import type { ActionType, LegalView } from "../types";

interface Props {
  legal: LegalView;
  pot: number;
  currentBet: number;
  bigBlind: number;
  preflop?: boolean;
  disabled: boolean;
  onAction: (action: ActionType, amount?: number) => void;
}

const POT_PRESETS = [
  { label: "⅓ Pot", fraction: 1 / 3 },
  { label: "½ Pot", fraction: 0.5 },
  { label: "¾ Pot", fraction: 0.75 },
  { label: "Pot", fraction: 1 },
];
/** Before the flop raises are sized from the blind or the raise in front, not from the pot. */
const OPEN_PRESETS = [2.5, 3, 4];
const RERAISE_PRESETS = [2.5, 3, 4];

export interface BetPreset {
  label: string;
  value: number;
}

/** The sizes offered between the smallest and largest bet; ones outside it are left out. */
export function betPresets(legal: LegalView, pot: number, currentBet: number, bigBlind: number, preflop: boolean): BetPreset[] {
  const { min_raise_to: min, max_raise_to: max } = legal;
  const all = preflop
    ? currentBet <= bigBlind
      ? OPEN_PRESETS.map((k) => ({ label: `${k} BB`, value: Math.round(k * bigBlind) }))
      : RERAISE_PRESETS.map((k) => ({ label: `${k}×`, value: Math.round(k * currentBet) }))
    : POT_PRESETS.map((p) => ({ label: p.label, value: potSizedRaiseTo(legal, pot, currentBet, p.fraction) }));
  return all.filter((p, i) => p.value > min && p.value < max && all.findIndex((q) => q.value === p.value) === i);
}

export function ActionBar({ legal, pot, currentBet, bigBlind, preflop = false, disabled, onAction }: Props) {
  const { min_raise_to: min, max_raise_to: max } = legal;
  const [amount, setAmount] = useState(min);
  const [draft, setDraft] = useState(String(min));
  const passiveRef = useRef<HTMLButtonElement>(null);

  // The controls reappear each turn; if focus was lost when they went away, bring it back
  // so keyboard players don't have to Tab through the header again.
  useEffect(() => restoreFocus(passiveRef.current), []);

  useEffect(() => {
    setAmount(min);
    setDraft(String(min));
  }, [min, max]);

  const setBoth = (v: number) => {
    const c = clamp(Math.round(v), min, max);
    setAmount(c);
    setDraft(String(c));
  };

  const raiseWord = legal.raise_type === "bet" ? "Bet" : "Raise to";
  const isAllIn = legal.raise_is_all_in && amount === max;
  const fill = max > min ? ((amount - min) / (max - min)) * 100 : 100;
  const presets = useMemo(
    () => betPresets(legal, pot, currentBet, bigBlind, preflop),
    [legal, pot, currentBet, bigBlind, preflop],
  );

  // Number keys pick a size, from the smallest to all-in.
  const sizes = [min, ...presets.map((p) => p.value), max];
  // What the chosen amount adds, against the pot after calling: how bets are usually read.
  const potShare = (amount - currentBet) / (pot + legal.call_amount);

  const doRaise = () => {
    if (isAllIn) onAction("all_in");
    else onAction(legal.raise_type, amount);
  };
  const doPassive = () => (legal.can_check ? onAction("check") : onAction("call"));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (disabled || shortcutBlocked(e)) return;
      const k = e.key.toLowerCase();
      if (k === "f" && legal.can_fold) onAction("fold");
      else if (k === "c") doPassive();
      else if (k === "r" && legal.can_raise) doRaise();
      else if (legal.can_raise && /^[1-9]$/.test(k) && sizes[Number(k) - 1] !== undefined) setBoth(sizes[Number(k) - 1]);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const btn =
    "relative flex flex-1 items-center justify-center rounded-xl px-3 py-3 text-[15px] font-bold tracking-wide transition active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-35 disabled:saturate-50 sm:text-base";
  const kbd = "ml-2 hidden rounded-[5px] bg-black/20 px-1.5 py-0.5 text-[10px] font-semibold leading-none opacity-70 ring-1 ring-black/10 sm:inline";

  return (
    <div className="surface flex w-full flex-col gap-2.5 rounded-2xl p-2.5 sm:p-3" role="group" aria-label="Betting controls">
      {legal.can_raise && (
        <div className="flex flex-col gap-2.5 md:flex-row md:items-center md:gap-3">
          <div className="flex flex-wrap gap-1.5">
            <Preset label="Min" onClick={() => setBoth(min)} disabled={disabled} active={amount === min} />
            {presets.map((p) => (
              <Preset
                key={p.label}
                label={p.label}
                onClick={() => setBoth(p.value)}
                disabled={disabled}
                active={amount === p.value}
              />
            ))}
            <Preset
              label={legal.raise_is_all_in ? "All-in" : "Max"}
              onClick={() => setBoth(max)}
              disabled={disabled}
              active={amount === max}
            />
          </div>
          <div className="flex flex-1 items-center gap-2">
            <Nudge label="−" title={`-${bigBlind}`} onClick={() => setBoth(amount - bigBlind)} disabled={disabled || amount <= min} />
            <input
              type="range"
              className="bet-slider flex-1"
              min={min}
              max={max}
              step={1}
              value={amount}
              onChange={(e) => setBoth(Number(e.target.value))}
              disabled={disabled}
              aria-label="Raise amount"
              aria-valuetext={`${formatChips(amount)}, ${Math.round(potShare * 100)}% of the pot`}
              style={{ ["--fill" as string]: `${fill}%` }}
            />
            <input
              type="number"
              inputMode="numeric"
              className="w-[5.5rem] rounded-lg bg-black/40 px-2.5 py-1.5 text-right text-base font-bold sm:text-[15px] tabular-nums text-amber-100 ring-1 ring-white/10 focus:outline-none focus:ring-2 focus:ring-amber-300/60"
              min={min}
              max={max}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onBlur={() => setBoth(Number(draft) || min)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  setBoth(Number(draft) || min);
                  (e.target as HTMLInputElement).blur();
                }
              }}
              disabled={disabled}
              aria-label="Raise amount in chips"
            />
            <Nudge label="+" title={`+${bigBlind}`} onClick={() => setBoth(amount + bigBlind)} disabled={disabled || amount >= max} />
          </div>
        </div>
      )}

      {legal.can_raise && (
        <p className="-mt-1 hidden justify-between text-[11px] tabular-nums text-slate-400 sm:flex" data-testid="bet-size">
          <span>
            {(amount / bigBlind).toFixed(1)} bb, {Math.round(potShare * 100)}% of the pot
          </span>
          <span aria-hidden>Keys 1 to {sizes.length} pick a size</span>
        </p>
      )}

      <div className="flex gap-2 sm:gap-2.5">
        <button
          type="button"
          className={`${btn} btn-dark`}
          onClick={() => onAction("fold")}
          disabled={disabled || !legal.can_fold}
          aria-keyshortcuts="F"
        >
          Fold<span className={kbd} aria-hidden>F</span>
        </button>
        <button
          type="button"
          className={`${btn} btn-green`}
          onClick={doPassive}
          disabled={disabled}
          ref={passiveRef}
          aria-keyshortcuts="C"
        >
          {legal.can_check ? "Check" : `Call ${formatChips(legal.call_amount)}`}
          <span className={kbd} aria-hidden>C</span>
        </button>
        {legal.can_raise && (
          <button
            type="button"
            className={`${btn} btn-gold`}
            onClick={doRaise}
            disabled={disabled}
            aria-keyshortcuts="R"
          >
            {isAllIn ? `All-in ${formatChips(amount)}` : `${raiseWord} ${formatChips(amount)}`}
            <span className={kbd} aria-hidden>R</span>
          </button>
        )}
      </div>
    </div>
  );
}

function Preset({
  label,
  onClick,
  disabled,
  active,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  active?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`min-h-10 rounded-lg px-3 py-1.5 text-xs font-semibold transition disabled:opacity-30 sm:min-h-0 ${
        active
          ? "bg-amber-300 text-slate-950 shadow-[inset_0_1px_0_rgba(255,255,255,.5)]"
          : "bg-white/[0.06] text-slate-200 ring-1 ring-white/[0.06] hover:bg-white/10"
      }`}
    >
      {label}
    </button>
  );
}

function Nudge({
  label,
  title,
  onClick,
  disabled,
}: {
  label: string;
  title: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      title={title}
      aria-label={`Adjust raise ${title}`}
      onClick={onClick}
      disabled={disabled}
      className="grid h-10 w-10 shrink-0 place-items-center rounded-full sm:h-8 sm:w-8 bg-white/[0.06] text-lg font-bold text-slate-200 ring-1 ring-white/[0.06] transition hover:bg-white/10 disabled:opacity-30"
    >
      {label}
    </button>
  );
}
