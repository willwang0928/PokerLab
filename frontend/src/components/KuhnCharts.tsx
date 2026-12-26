import { type PointerEvent, useState } from "react";
import { nearest, niceTicks, SERIES } from "../lib/analytics";
import { antes, num, signedAntes } from "../lib/kuhn";
import type { KuhnCheckpoint } from "../types";
import { useWidth } from "./LabCharts";

const H = 200;
const PAD = { l: 58, r: 14, t: 12, b: 26 };
const GRID = "rgba(255,255,255,0.06)";
const REFERENCE = "#94a3b8";

interface Tick {
  at: number;
  label: string;
}

/** One line over a horizontal axis, with an optional dashed reference, and a readout. */
function LineChart({ title, color, xs, ys, xTicks, yTicks, reference, describe, testId }: {
  title: string;
  color: string;
  xs: number[];
  ys: number[];
  xTicks: Tick[];
  yTicks: Tick[];
  reference?: { ys: [number, number]; label: string };
  describe: (i: number) => string;
  testId: string;
}) {
  const [ref, W] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const [x0, x1] = [xs[0], xs[xs.length - 1]];
  const lo = Math.min(yTicks[0].at, ...ys);
  const hi = Math.max(yTicks[yTicks.length - 1].at, ...ys);
  const sx = (v: number) => PAD.l + ((v - x0) / (x1 - x0 || 1)) * (W - PAD.l - PAD.r);
  const sy = (v: number) => PAD.t + ((hi - v) / (hi - lo || 1)) * (H - PAD.t - PAD.b);
  const i = hover !== null && hover < xs.length ? hover : xs.length - 1;
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    setHover(nearest(xs.map((n) => ({ n })), x0 + ((px - PAD.l) / (W - PAD.l - PAD.r)) * (x1 - x0)));
  };
  return (
    <figure className="min-w-0" data-testid={testId}>
      <figcaption className="flex flex-wrap items-baseline justify-between gap-x-3 text-xs">
        <span className="font-semibold text-slate-200">{title}</span>
        <span className="tabular-nums text-slate-400">{describe(i)}</span>
      </figcaption>
      <div ref={ref} className="mt-1">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full touch-none select-none" role="img"
          aria-label={`${title}. ${describe(xs.length - 1)}`} onPointerMove={move} onPointerLeave={() => setHover(null)}>
          {yTicks.map((t) => (
            <g key={t.at}>
              <line x1={PAD.l} x2={W - PAD.r} y1={sy(t.at)} y2={sy(t.at)} stroke={GRID} />
              <text x={PAD.l - 6} y={sy(t.at) + 3.5} textAnchor="end" className="fill-slate-500 text-[10px] tabular-nums">{t.label}</text>
            </g>
          ))}
          {xTicks.map((t) => (
            <text key={t.at} x={sx(t.at)} y={H - 8} textAnchor="middle" className="fill-slate-500 text-[10px] tabular-nums">{t.label}</text>
          ))}
          {reference && (
            <g>
              <line x1={sx(x0)} x2={sx(x1)} y1={sy(reference.ys[0])} y2={sy(reference.ys[1])} stroke={REFERENCE} strokeDasharray="5 4" />
              <text x={W - PAD.r} y={sy(reference.ys[1]) - 5} textAnchor="end" className="fill-slate-400 text-[10px]">{reference.label}</text>
            </g>
          )}
          <path d={`M${xs.map((x, k) => `${sx(x).toFixed(1)},${sy(ys[k]).toFixed(1)}`).join("L")}`} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />
          <circle cx={sx(xs[i])} cy={sy(ys[i])} r={4} fill={color} stroke="#10161e" strokeWidth={2} />
        </svg>
      </div>
    </figure>
  );
}

const log = Math.log10;
const decades = (lo: number, hi: number): Tick[] => {
  const [a, b] = [Math.floor(lo + 1e-9), Math.ceil(hi - 1e-9)];
  return Array.from({ length: b - a + 1 }, (_, k) => {
    const v = 10 ** (a + k);
    return { at: a + k, label: v >= 1 ? num(v) : String(Number(v.toPrecision(1))) };
  });
};

/** Exploitability (log scale) and game value at each checkpoint of a run. */
export function ConvergenceCharts({ checkpoints, value }: { checkpoints: KuhnCheckpoint[]; value: number }) {
  if (checkpoints.length < 2) return null;
  const xs = checkpoints.map((c) => log(c.iterations));
  const xTicks = decades(0, xs[xs.length - 1]).filter((t) => t.at <= xs[xs.length - 1]);
  // Zero has no logarithm; it can only appear if a run lands exactly on an equilibrium.
  const ex = checkpoints.map((c) => log(Math.max(c.exploitability, 1e-12)));
  const values = checkpoints.map((c) => c.value);
  const at = (i: number) => `${num(checkpoints[i].iterations)} iterations`;
  const vt = niceTicks(Math.min(value, ...values), Math.max(value, ...values), 4);
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <LineChart title="Exploitability, antes per hand (log scale)" color={SERIES.actual} xs={xs} ys={ex} xTicks={xTicks}
        yTicks={decades(Math.min(...ex), Math.max(...ex))} describe={(i) => `${at(i)}: ${antes(checkpoints[i].exploitability)}`} testId="kuhn-exploitability" />
      <LineChart title="Game value to the first player, antes per hand" color={SERIES.adjusted} xs={xs} ys={values} xTicks={xTicks}
        yTicks={vt.map((t) => ({ at: t, label: signedAntes(t, 2) }))} reference={{ ys: [value, value], label: "exact: −1/18" }}
        describe={(i) => `${at(i)}: ${signedAntes(values[i], 4)}`} testId="kuhn-value" />
    </div>
  );
}

/** Cumulative result of a match, beside what exact arithmetic predicts. */
export function MatchChart({ series, exact }: { series: [number, number][]; exact: number }) {
  if (series.length < 2) return null;
  const xs = [0, ...series.map((p) => p[0])];
  const ys = [0, ...series.map((p) => p[1])];
  const n = xs[xs.length - 1];
  const yt = niceTicks(Math.min(0, exact * n, ...ys), Math.max(0, exact * n, ...ys), 4);
  return (
    <LineChart title="Antes won by the first agent" color={SERIES.actual} xs={xs} ys={ys}
      xTicks={niceTicks(0, n, 4).filter((t) => t <= n).map((t) => ({ at: t, label: num(t) }))}
      yTicks={yt.map((t) => ({ at: t, label: signedAntes(t, 0) }))} reference={{ ys: [0, exact * n], label: "exact expectation" }}
      describe={(i) => `${num(xs[i])} hands: ${signedAntes(ys[i], 0)}`} testId="kuhn-match-chart" />
  );
}
