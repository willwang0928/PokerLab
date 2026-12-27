import { AnimatePresence, MotionConfig, useReducedMotion } from "motion/react";
import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ActionBar } from "./components/ActionBar";
import { GameOverModal } from "./components/GameOverModal";
import { EquityPanel } from "./components/EquityPanel";
import { HandLog } from "./components/HandLog";
import { TendenciesPanel } from "./components/TendenciesPanel";
import { CoachPanel } from "./components/CoachPanel";
import type { Plan } from "./components/TrainingView";

// Loaded on first use: most sessions start at the table.
const TrainingView = lazy(() => import("./components/TrainingView").then((m) => ({ default: m.TrainingView })));
const HistoryView = lazy(() => import("./components/HistoryView").then((m) => ({ default: m.HistoryView })));
const ProgressDashboard = lazy(() =>
  import("./components/ProgressDashboard").then((m) => ({ default: m.ProgressDashboard })),
);
const AnalyticsView = lazy(() => import("./components/AnalyticsView").then((m) => ({ default: m.AnalyticsView })));
const LabView = lazy(() => import("./components/LabView").then((m) => ({ default: m.LabView })));
const KuhnView = lazy(() => import("./components/KuhnView").then((m) => ({ default: m.KuhnView })));
import { MuteButton, SettingsMenu } from "./components/SettingsMenu";
import { DIFFICULTY_LABEL, StartScreen } from "./components/StartScreen";
import { SuitIcon } from "./components/SuitIcon";
import { Table } from "./components/Table";
import { AI, type GameError, usePokerGame } from "./hooks/usePokerGame";
import { useGameSounds } from "./hooks/useGameSounds";
import { SPEED_SCALE, useSettings } from "./hooks/useSettings";
import { canTravel, durationScale, type MotionPrefs, MotionPrefsContext, revealLag } from "./lib/motion";
import { restoreFocus, shortcutBlocked } from "./lib/keys";
import { sound } from "./lib/sound";
import { ApiError, coachApi } from "./lib/api";
import { type SavedMatch, rememberMatch, savedMatch } from "./lib/match";
import { loadConfig, saveConfig } from "./lib/table";
import { continued, type SessionTally, tally } from "./lib/session";
import { MainMenu } from "./components/MainMenu";
import { SessionPanel } from "./components/SessionPanel";
import { useProgressStore } from "./hooks/useProgressStore";
import { useLeakReport } from "./hooks/useLeakReport";
import { recordAnswer, recordHandReview } from "./lib/skills";
import type { DecisionReview, GameConfig, GameState, HandReview, TrainingScenario } from "./types";

type Mode = "play" | "train" | "history" | "progress" | "stats" | "lab" | "kuhn";
const MODE_LABEL: Record<Mode, string> = {
  play: "Play",
  train: "Train",
  history: "History",
  progress: "Progress",
  stats: "Stats",
  lab: "Lab",
  kuhn: "Kuhn",
};
const COACH_DETAIL_KEY = "pokerlab.coach.detailed";

export default function App() {
  const [settings, updateSettings] = useSettings();
  const reducedMotion = Boolean(useReducedMotion());
  const [showMenu, setShowMenu] = useState(true);
  const [showSetup, setShowSetup] = useState(false);
  const [gameOver, setGameOver] = useState(false);
  const [mode, setMode] = useState<Mode>("play");
  // No automatic dealing while a dialog covers the table or another tab is open.
  const game = usePokerGame(settings, showMenu || showSetup || gameOver || mode !== "play");
  const motionPrefs = useMemo<MotionPrefs>(
    () => ({ scale: SPEED_SCALE[settings.speed], reduced: reducedMotion }),
    [settings.speed, reducedMotion],
  );
  const { state } = game;
  useGameSounds(game.lastEvent, settings, motionPrefs);

  // Before paint, so a saved theme never flashes the default felt.
  useLayoutEffect(() => {
    document.documentElement.dataset.tableTheme = settings.theme;
  }, [settings.theme]);
  const [config, setConfig] = useState<GameConfig>(loadConfig);

  const start = async (c: GameConfig, match: SavedMatch | null = null) => {
    setConfig(c);
    saveConfig(c);
    setShowSetup(false);
    setShowMenu(false);
    setMode("play");
    if (match) setSession(continued(match.tally));
    await game.newGame(c, match);
  };

  // If the very first request fails, return to the menu to show the error.
  useEffect(() => {
    if (game.error && !state) setShowMenu(true);
  }, [game.error, state]);

  // A "table refreshed" notice clears itself; real problems stay until handled.
  const { error, clearError } = game;
  useEffect(() => {
    if (error?.kind !== "resynced") return;
    const t = setTimeout(clearError, 5000);
    return () => clearTimeout(t);
  }, [error, clearError]);

  // ---- learning progress: saved on this device at once, synced to the server
  const store = useProgressStore();
  const { progress } = store;
  const updateProgress = store.record;
  const saveHand = store.saveHand;
  // The leak report (v0.4.4): one fetch shared by Progress, History and training.
  const leakReport = useLeakReport(
    store.active.token,
    store.handsVersion,
    store.syncState.status === "synced" ? store.syncState.at : null,
  );
  // Links between views: a hand (and decision) to open in History, a leak to show in Progress.
  const [openHand, setOpenHand] = useState<{ id: string; decision: number | null; n: number } | null>(null);
  const [focusLeak, setFocusLeak] = useState<{ key: string; n: number } | null>(null);
  const showHand = (id: string, decision: number | null) => {
    setOpenHand((o) => ({ id, decision, n: (o?.n ?? 0) + 1 }));
    setMode("history");
  };
  const showLeak = (key: string) => {
    setFocusLeak((f) => ({ key, n: (f?.n ?? 0) + 1 }));
    setMode("progress");
  };
  const trainPlan = (plan: Plan) => {
    setPractice(null);
    setStartPlan({ ...plan });
    setMode("train");
  };
  const [detailed, setDetailed] = useState(() => {
    try {
      return localStorage.getItem(COACH_DETAIL_KEY) === "1";
    } catch {
      return false;
    }
  });
  const toggleDetailed = () =>
    setDetailed((d) => {
      try {
        localStorage.setItem(COACH_DETAIL_KEY, d ? "0" : "1");
      } catch {
        /* not persisted */
      }
      return !d;
    });

  // ---- post-hand review: fetched once the hand is over and its animations have played
  const [review, setReview] = useState<HandReview | null>(null);
  const [reviewState, setReviewState] = useState<{ key: string; loading: boolean; error: string | null }>({
    key: "",
    loading: false,
    error: null,
  });
  const reviewKey =
    state && state.status !== "in_hand" && state.result && !game.animating
      ? `${state.session_id}#${state.hand_number}`
      : null;
  // The most recently requested review. A review is not abandoned when the next hand is
  // dealt before it arrives (that used to leave "Reviewing…" on screen and drop the hand
  // from skill progress): it is still recorded, and shown unless a newer review, or a
  // new game, has replaced it.
  const latestReview = useRef<string | null>(null);
  useEffect(() => {
    if (!reviewKey || !state || reviewState.key === reviewKey) return;
    const sessionId = state.session_id;
    const hand = state.hand_number;
    latestReview.current = reviewKey;
    setReviewState({ key: reviewKey, loading: true, error: null });
    coachApi
      .review(sessionId, hand)
      .then((r) => {
        updateProgress((p) => recordHandReview(p, sessionId, r));
        if (latestReview.current !== reviewKey) return;
        setReview(r);
        setReviewState({ key: reviewKey, loading: false, error: null });
      })
      .catch((e) => {
        if (latestReview.current !== reviewKey) return;
        const gone = e instanceof ApiError && e.status === 404;
        setReviewState({ key: reviewKey, loading: false, error: gone ? null : "The review could not be loaded." });
      })
      // Then save the hand to the history (its record reuses the review just computed).
      // Not cancelled by a new hand: the server keeps recent hands for exactly this.
      .finally(() => {
        coachApi
          .record(sessionId, hand)
          .then(saveHand)
          .catch(() => {
            /* the hand is too old or the server is gone: nothing to save */
          });
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reviewKey]);
  // A new game starts with an empty coach panel; a review still in flight for the old
  // game is recorded but not shown.
  const sessionId = state?.session_id;
  useEffect(() => {
    latestReview.current = null;
    setReview(null);
    setReviewState((r) => (r.loading ? { ...r, loading: false } : r));
  }, [sessionId]);

  // ---- practising a decision from a reviewed hand
  const [practice, setPractice] = useState<TrainingScenario | null>(null);
  const [startPlan, setStartPlan] = useState<Plan | null>(null);
  const practise = async (d: DecisionReview) => {
    if (!d.spot_data) return;
    try {
      const s = await coachApi.practice(d.spot_data, "intermediate", d.chosen);
      setStartPlan(null);
      setPractice(s);
      setMode("train");
    } catch {
      setReviewState((r) => ({ ...r, error: "That spot could not be opened for practice." }));
    }
  };

  // The running result of this match, for the table and the end of the match.
  const [session, setSession] = useState<SessionTally | null>(null);
  useEffect(() => {
    if (!game.animating) setSession((t) => tally(t, state));
  }, [state, game.animating]);
  // Kept on this device after every hand, so a crash or a quit does not end the match.
  useEffect(() => {
    if (state && !game.animating && (state.status !== "waiting" || session?.session === state.session_id))
      rememberMatch(state, config, session);
  }, [state, game.animating, config, session]);
  const interrupted = !state || game.error?.kind === "expired" ? savedMatch() : null;
  const resume = () => {
    if (interrupted) void start(interrupted.config, interrupted);
  };

  const busy = game.animating || game.pending;
  const humanTurn = Boolean(state?.legal) && !busy;
  const matchEnded = state?.status === "game_over" && !busy;
  // Let the final showdown sink in before covering the table.
  useEffect(() => {
    if (!matchEnded) {
      setGameOver(false);
      return;
    }
    const t = setTimeout(() => setGameOver(true), 2200);
    return () => clearTimeout(t);
  }, [matchEnded]);

  return (
    <MotionConfig reducedMotion="user">
    <MotionPrefsContext value={motionPrefs}>
    {/* Out of reach while the menu covers it. */}
    <div className="flex min-h-screen flex-col" inert={showMenu}>
      {!showMenu && <h1 className="sr-only">PokerLab</h1>}
      <header className="flex flex-wrap items-center gap-2 px-4 py-3 sm:justify-between sm:gap-3 sm:px-6">
        <button
          type="button"
          onClick={() => setShowMenu(true)}
          className="flex items-center gap-3 rounded-xl text-left"
          aria-label="Main menu"
          title="Main menu"
        >
          <div
            className="grid h-9 w-9 place-items-center rounded-[11px] bg-gradient-to-br from-emerald-400 via-emerald-600 to-teal-900 text-white shadow-lg ring-1 ring-white/15"
            style={{ boxShadow: "inset 0 1px 0 rgba(255,255,255,.3), 0 6px 16px -6px rgba(16,185,129,.6)" }}
            aria-hidden
          >
            <SuitIcon suit="s" className="h-[18px] w-[18px] drop-shadow" />
          </div>
          <div className="sr-only leading-tight min-[420px]:not-sr-only min-[420px]:block">
            <div className="font-display text-[19px] font-bold tracking-wide text-amber-50">PokerLab</div>
            <div className="hidden text-[11px] font-medium uppercase tracking-[0.14em] text-slate-400 sm:block">
              {mode === "kuhn" ? "Kuhn poker" : "Heads-up No-Limit Hold'em"}
            </div>
          </div>
        </button>
        <div className="flex min-w-0 flex-wrap items-center justify-end gap-2 max-sm:contents sm:gap-2.5">
          <div className="surface flex rounded-xl p-0.5 max-sm:ml-auto" role="tablist" aria-label="Mode">
            {(["play", "train", "history", "progress", "stats", "lab", "kuhn"] as const).map((m) => (
              <button
                key={m}
                type="button"
                role="tab"
                aria-selected={mode === m}
                onClick={() => {
                  if (m !== "train") {
                    // A practice spot or dashboard plan is used once, not on every return.
                    setPractice(null);
                    setStartPlan(null);
                  }
                  setMode(m);
                }}
                className={`rounded-[10px] px-2.5 py-1.5 text-xs font-semibold sm:px-3 ${
                  mode === m ? "bg-amber-300 text-slate-950" : "text-slate-300 hover:text-white"
                }`}
              >
                {MODE_LABEL[m]}
              </button>
            ))}
          </div>
          {state && mode === "play" && (
            <div className="surface flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs text-slate-400 sm:gap-3">
              <span>
                <span className="hidden sm:inline">Hand </span>
                <b className="tabular-nums font-semibold text-slate-100">#{state.hand_number}</b>
              </span>
              <span className="h-3 w-px bg-white/10" />
              <span>
                <span className="hidden sm:inline">Blinds </span>
                <b className="tabular-nums font-semibold text-slate-100">
                  {state.config.small_blind}/{state.config.big_blind}
                </b>
              </span>
              {state.config.difficulty && (
                <>
                  <span className="h-3 w-px bg-white/10" />
                  <span data-testid="difficulty-badge">
                    <span className="hidden sm:inline">Opponent </span>
                    <b className="font-semibold text-slate-100">{DIFFICULTY_LABEL[state.config.difficulty]}</b>
                  </span>
                </>
              )}
            </div>
          )}
          <div className="flex items-center gap-2 max-sm:ml-auto sm:gap-2.5">
            <MuteButton
              muted={!settings.sound || settings.volume === 0}
              onToggle={() =>
                updateSettings(
                  settings.sound && settings.volume > 0
                    ? { sound: false }
                    : { sound: true, volume: settings.volume > 0 ? settings.volume : 0.6 },
                )
              }
            />
            <SettingsMenu
              settings={settings}
              onChange={updateSettings}
              onPreviewSound={() => {
                sound.unlock();
                sound.play("chip");
              }}
            />
            {mode === "play" && (
              <button
                type="button"
                onClick={() => setShowSetup(true)}
                className="btn-dark whitespace-nowrap rounded-xl px-3 py-2 text-sm font-semibold"
                aria-label="New game"
              >
                <span className="sm:hidden">New</span>
                <span className="max-sm:hidden">New game</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {mode === "train" && (
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-3 pb-5 sm:px-6">
          <Suspense fallback={<div className="surface rounded-2xl p-6 text-slate-400">Loading…</div>}>
          <TrainingView
            progress={progress}
            initial={practice}
            startPlan={startPlan}
            leaks={leakReport.state.status === "none" ? undefined : leakReport.state.report?.leaks}
            onAnswered={(sc, a, plan) =>
              updateProgress((p) =>
                recordAnswer(p, {
                  id: sc.id,
                  concept: sc.concept,
                  difficulty: sc.difficulty,
                  grade: a.analysis.grade,
                  ...(plan?.review ? { review: true } : {}),
                  ...(plan?.leak ? { leak: plan.leak } : {}),
                }),
              )
            }
          />
          </Suspense>
        </main>
      )}
      {mode === "history" && (
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-3 pb-5 sm:px-6">
          <Suspense fallback={<div className="surface rounded-2xl p-6 text-slate-400">Loading…</div>}>
          <HistoryView
            store={store}
            progress={progress}
            detailed={detailed}
            onToggleDetailed={toggleDetailed}
            onPractice={(d) => void practise(d)}
            onTrain={trainPlan}
            leaks={leakReport.state}
            openHand={openHand}
            onShowLeak={showLeak}
          />
          </Suspense>
        </main>
      )}
      {mode === "progress" && (
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-3 pb-5 sm:px-6">
          <Suspense fallback={<div className="surface rounded-2xl p-6 text-slate-400">Loading…</div>}>
          <ProgressDashboard
            progress={progress}
            onStart={trainPlan}
            store={store}
            leaks={leakReport.state}
            onRetryLeaks={() => void leakReport.reload()}
            onShowHand={showHand}
            focusLeak={focusLeak}
          />
          </Suspense>
        </main>
      )}
      {mode === "lab" && (
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-3 pb-5 sm:px-6">
          <Suspense fallback={<div className="surface rounded-2xl p-6 text-slate-400">Loading…</div>}>
            <LabView />
          </Suspense>
        </main>
      )}
      {mode === "kuhn" && (
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-3 pb-5 sm:px-6">
          <Suspense fallback={<div className="surface rounded-2xl p-6 text-slate-400">Loading…</div>}>
            <KuhnView key={store.active.key} token={store.active.token ?? null} link={store.link} />
          </Suspense>
        </main>
      )}
      {mode === "stats" && (
        <main className="mx-auto flex w-full max-w-[1440px] flex-1 flex-col px-3 pb-5 sm:px-6">
          <Suspense fallback={<div className="surface rounded-2xl p-6 text-slate-400">Loading…</div>}>
          <AnalyticsView
            token={store.active.token}
            handsVersion={store.handsVersion}
            pendingHands={store.pendingHands}
            onShowHand={(id) => showHand(id, null)}
          />
          </Suspense>
        </main>
      )}
      <main
        className={`mx-auto w-full max-w-[1440px] flex-1 flex-col gap-5 px-3 pb-5 sm:px-6 lg:flex-row lg:items-start ${
          mode === "play" ? "flex" : "hidden"
        }`}
      >
        <div className="flex min-w-0 flex-col items-center gap-4 lg:flex-1">
          {state ? (
            <>
              <Table
                state={state}
                lastEvent={game.lastEvent}
                thinkingSeat={game.thinkingSeat}
                humanTurn={humanTurn}
              />
              <div className="w-full max-w-[780px]">
                {mode !== "play" || showMenu ? null : state.legal && state.status === "in_hand" && !game.animating ? (
                  <ActionBar
                    legal={state.legal}
                    pot={state.pot}
                    currentBet={state.current_bet}
                    bigBlind={state.config.big_blind}
                    preflop={state.street === "preflop"}
                    disabled={busy}
                    onAction={(a, amt) => void game.act(a, amt)}
                  />
                ) : (
                  <StatusBar
                    waiting={state.status === "waiting" && !busy}
                    thinking={game.thinkingSeat === AI}
                    opponent={state.players[AI].name}
                    latest={state.log[state.log.length - 1] ?? ""}
                    autoDealAt={game.autoDealAt}
                    onDeal={() => void game.deal()}
                  />
                )}
              </div>
            </>
          ) : (
            <div className="grid min-h-[50vh] w-full place-items-center text-slate-400">
              {game.pending ? "Shuffling…" : ""}
            </div>
          )}
        </div>

        {state && (
          <aside className="w-full lg:sticky lg:top-4 lg:flex lg:max-h-[calc(100vh-6rem)] lg:w-80 lg:shrink-0 lg:flex-col">
            <EquityPanel
              state={state}
              revealDelayMs={canTravel(motionPrefs) ? revealLag(game.lastEvent) * durationScale(motionPrefs) * 1000 : 0}
            />
            <CoachPanel
              review={review}
              loading={reviewState.loading}
              error={reviewState.error}
              progress={progress}
              detailed={detailed}
              onToggleDetailed={toggleDetailed}
              onPractice={(d) => void practise(d)}
            />
            <SessionPanel session={session} />
            <TendenciesPanel state={state} />
            <HandLog lines={state.log} />
          </aside>
        )}
      </main>

      {/* Screen-reader announcement of the player's turn (always mounted so changes are read). */}
      <div className="sr-only" role="status" aria-live="polite" data-testid="turn-announcer">
        {humanTurn && state?.legal ? turnAnnouncement(state.legal) : ""}
      </div>

      {game.error && state && !showSetup && (
        <ErrorToast
          error={game.error}
          onDismiss={game.clearError}
          onRetry={() => void game.retry()}
          onNewGame={() => setShowSetup(true)}
          onContinue={interrupted ? resume : undefined}
        />
      )}

      <AnimatePresence>
        {showSetup && (
          <StartScreen
            key="setup"
            initial={config}
            busy={game.pending}
            error={state ? null : (game.error?.message ?? null)}
            onStart={(c) => void start(c)}
            // There is nothing to go back to once the server has lost the game.
            onCancel={showMenu || (state && game.error?.kind !== "expired") ? () => setShowSetup(false) : undefined}
            cancelLabel={showMenu ? "Back to the menu" : undefined}
          />
        )}
        {gameOver && !showSetup && !showMenu && state && mode === "play" && (
          <GameOverModal
            key="over"
            state={state}
            session={session}
            onPlayAgain={() => void start(config)}
            onChangeSettings={() => setShowSetup(true)}
            onMenu={() => setShowMenu(true)}
          />
        )}
      </AnimatePresence>
    </div>
    <AnimatePresence>
      {showMenu && (
        <MainMenu
          key="menu"
          config={config}
          busy={game.pending}
          error={state ? null : (game.error?.message ?? null)}
          session={session}
          playing={Boolean(state && state.status !== "game_over" && game.error?.kind !== "expired")}
          interrupted={interrupted}
          onContinue={resume}
          onPlay={() => void start(config)}
          onResume={() => {
            setMode("play");
            setShowMenu(false);
          }}
          onSetup={() => setShowSetup(true)}
          onGo={(to) => {
            setPractice(null);
            setStartPlan(null);
            setMode(to);
            setShowMenu(false);
          }}
        />
      )}
    </AnimatePresence>
    </MotionPrefsContext>
    </MotionConfig>
  );
}

function StatusBar({
  waiting,
  thinking,
  opponent,
  autoDealAt,
  onDeal,
  latest,
}: {
  waiting: boolean;
  thinking: boolean;
  opponent: string;
  latest: string;
  autoDealAt: number | null;
  onDeal: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!autoDealAt) return;
    const t = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(t);
  }, [autoDealAt]);

  // Keep keyboard focus on the table's main control as hands come and go.
  const dealRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (waiting) restoreFocus(dealRef.current);
  }, [waiting]);

  useEffect(() => {
    if (!waiting) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === " " || e.key.toLowerCase() === "n") {
        // Space on a focused button should press that button, not deal.
        if (shortcutBlocked(e) || e.target instanceof HTMLButtonElement) return;
        e.preventDefault();
        onDeal();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [waiting, onDeal]);

  const seconds = autoDealAt ? Math.max(0, Math.ceil((autoDealAt - now) / 1000)) : null;

  return (
    <div className="surface flex min-h-[3.5rem] items-center justify-center gap-3 rounded-2xl px-4 py-2.5 text-sm text-slate-300">
      {waiting ? (
        <>
          <span className="tabular-nums">{seconds !== null ? `Next hand in ${seconds}s` : "Hand complete"}</span>
          <button
            type="button"
            onClick={onDeal}
            ref={dealRef}
            className="btn-gold rounded-xl px-4 py-2 text-sm font-bold"
          >
            Deal next hand
          </button>
        </>
      ) : thinking ? (
        <span>{opponent} is thinking…</span>
      ) : (
        <span className="truncate text-slate-400">{latest || "Dealing…"}</span>
      )}
    </div>
  );
}

function ErrorToast({
  error,
  onDismiss,
  onRetry,
  onNewGame,
  onContinue,
}: {
  error: GameError;
  onDismiss: () => void;
  onRetry: () => void;
  onNewGame: () => void;
  /** Continue the match from its last finished hand, when it was saved. */
  onContinue?: () => void;
}) {
  const notice = error.kind === "resynced";
  const action =
    error.kind === "network"
      ? { label: "Retry", run: onRetry }
      : error.kind === "expired"
        ? onContinue
          ? { label: "Continue match", run: onContinue }
          : { label: "New game", run: onNewGame }
        : null;
  return (
    <div
      role={notice ? "status" : "alert"}
      className={`fixed bottom-4 left-1/2 z-40 flex w-[min(92vw,34rem)] -translate-x-1/2 items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-medium text-white shadow-2xl ${
        notice ? "bg-slate-700 ring-1 ring-white/10" : "bg-rose-600"
      }`}
    >
      <span className="min-w-0 flex-1">
        {error.message}
        {error.kind === "expired" &&
          (onContinue ? " You can continue from your last finished hand." : " Start a new game to keep playing.")}
      </span>
      {action && (
        <button type="button" onClick={action.run} className="min-h-9 shrink-0 rounded-lg bg-white px-3 py-1.5 text-xs font-bold text-rose-700">
          {action.label}
        </button>
      )}
      <button type="button" onClick={onDismiss} className="min-h-9 shrink-0 rounded-lg bg-black/20 px-3 py-1.5 text-xs">
        Dismiss
      </button>
    </div>
  );
}

function turnAnnouncement(legal: NonNullable<GameState["legal"]>): string {
  const passive = legal.can_check ? "check" : `call ${legal.call_amount.toLocaleString("en-US")}`;
  const options = [legal.can_fold && !legal.can_check ? "fold" : null, passive, legal.can_raise ? legal.raise_type : null]
    .filter(Boolean)
    .join(", ");
  return `Your turn: ${options}.`;
}
