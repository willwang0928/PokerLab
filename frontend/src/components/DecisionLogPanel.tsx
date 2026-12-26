import { useEffect, useState } from "react";
import { type DecisionLog, profileApi } from "../lib/api";

const n = (x: number, word: string) => `${x.toLocaleString("en-US")} ${word}${x === 1 ? "" : "s"}`;
const size = (b: number) => (b < 1e6 ? `${Math.ceil(b / 1000)} KB` : `${(b / 1e6).toFixed(1)} MB`);

/** What the decision log holds, and its export. */
export function DecisionLogPanel({
  token,
  version,
  save,
}: {
  token: string;
  version: number;
  save: (name: string, data: Blob) => void;
}) {
  const [log, setLog] = useState<DecisionLog | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setLog(null);
    profileApi.decisionLog(token).then(
      (l) => live && setLog(l),
      () => {}, // the sync status above already says when the server is unreachable
    );
    return () => {
      live = false;
    };
  }, [token, version]);

  if (!log) return null;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-white/5 pt-3 text-[12px] text-slate-400" data-testid="decision-log">
      <span className="mr-auto">
        Decision log: {n(log.decisions, "decision")} from {n(log.hands, "hand")}
        {log.unfinished_hands > 0 && <> ({log.unfinished_hands} unfinished)</>}
        {!!log.kuhn_decisions && <>, {n(log.kuhn_decisions, "Kuhn poker decision")}</>}, {size(log.bytes)} on this server.
        {log.full && <span className="text-amber-300"> The log is full; new decisions are no longer added.</span>}
        {error && (
          <span className="text-amber-200" role="alert">
            {" "}
            {error}
          </span>
        )}
      </span>
      <button
        type="button"
        disabled={busy || log.decisions + (log.kuhn_decisions ?? 0) === 0}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            save("pokerlab-decisions.zip", await profileApi.exportDecisions(token));
          } catch {
            setError("The export failed. Try again.");
          }
          setBusy(false);
        }}
        className="btn-dark rounded-lg px-3 py-1.5 font-semibold disabled:opacity-50"
      >
        Export decisions
      </button>
    </div>
  );
}
