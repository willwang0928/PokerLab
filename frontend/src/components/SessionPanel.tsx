import { signed } from "../lib/analytics";
import { formatChips } from "../lib/betting";
import { summarize, type SessionTally } from "../lib/session";

/** A small line of the running result; the numbers beside it carry the information. */
export function ResultLine({ line, className = "" }: { line: number[]; className?: string }) {
  if (line.length < 2) return null;
  const [W, H] = [240, 44];
  const lo = Math.min(...line);
  const hi = Math.max(...line);
  const x = (i: number) => (i / (line.length - 1)) * (W - 6) + 3;
  const y = (v: number) => 4 + ((hi - v) / (hi - lo || 1)) * (H - 8);
  const end = line.length - 1;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={`h-11 w-full ${className}`} preserveAspectRatio="none" aria-hidden data-testid="result-line">
      <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="rgba(255,255,255,.16)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
      <path d={`M${line.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("L")}`} fill="none" stroke="#f0c96a" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      <line x1={x(end)} x2={x(end)} y1={y(line[end])} y2={y(line[end])} stroke="#f0c96a" strokeWidth="7" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** The four figures of a match, shared by the table and the end-of-match dialog. */
export function SessionFigures({ session }: { session: SessionTally }) {
  const s = summarize(session);
  const figures: [string, string][] = [
    ["Hands", String(s.hands)],
    ["Won", s.hands ? `${Math.round((s.won / s.hands) * 100)}%` : "—"],
    ["Showdowns won", `${s.showdownsWon} of ${s.showdowns}`],
    ["Biggest pot", formatChips(s.biggestPot)],
  ];
  return (
    <dl className="grid grid-cols-4 gap-2 text-left">
      {figures.map(([label, value]) => (
        <div key={label} className="flex min-w-0 flex-col justify-between">
          <dt className="text-[11px] leading-tight text-slate-400">{label}</dt>
          <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-100">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** How this match is going (hands already finished; nothing about the one in play). */
export function SessionPanel({ session }: { session: SessionTally | null }) {
  if (!session?.hands.length) return null;
  const s = summarize(session);
  const tone = s.net > 0 ? "text-emerald-300" : s.net < 0 ? "text-orange-200" : "text-slate-200";
  return (
    <section className="surface mb-3 shrink-0 rounded-2xl p-4" aria-label="This match" data-testid="session-panel">
      <div className="flex items-baseline justify-between">
        <h2 className="eyebrow text-slate-400">This match</h2>
        <span className={`text-sm font-bold tabular-nums ${tone}`}>
          {signed(s.net, 0)} <span className="font-medium text-slate-400">({signed(s.netBb, 1)} bb)</span>
        </span>
      </div>
      <ResultLine line={s.line} className="my-2" />
      <SessionFigures session={session} />
    </section>
  );
}
