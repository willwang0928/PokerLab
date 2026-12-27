export type ActionType = "fold" | "check" | "call" | "bet" | "raise" | "all_in";
export type Street = "preflop" | "flop" | "turn" | "river" | "showdown" | "complete";
export type SessionStatus = "waiting" | "in_hand" | "game_over";

export interface PlayerView {
  seat: number;
  name: string;
  is_human: boolean;
  stack: number;
  bet: number;
  folded: boolean;
  all_in: boolean;
  last_action: string | null;
  hole: string[] | null;
  hand_description: string | null;
  has_cards: boolean;
}

export interface LegalView {
  can_fold: boolean;
  can_check: boolean;
  can_call: boolean;
  call_amount: number;
  can_raise: boolean;
  raise_type: "bet" | "raise";
  min_raise_to: number;
  max_raise_to: number;
  raise_is_all_in: boolean;
}

export interface PotResult {
  amount: number;
  winners: number[];
  hand: string | null;
  /** Cards making the winning hand(s); empty when the pot was uncontested. */
  cards?: string[];
}

/** All-in equity of the shown-down hands at one street (keys are seat numbers). */
export interface StreetEquity {
  street: "preflop" | "flop" | "turn";
  method: "exact" | "monte_carlo";
  equity: Record<string, number>;
  std_error: Record<string, number>;
}

export interface HandResult {
  winnings: Record<string, number>;
  uncontested: boolean;
  pots: PotResult[];
  showdown: Record<
    string,
    { cards: string[]; category: string; description: string; best?: string[] }
  > | null;
  /** Present only when the hand reached a showdown. */
  equity?: StreetEquity[] | null;
  /** Decisions this hand that adaptation changed, with the tendency behind each. */
  adaptation_notes?: string[];
}

export interface GameState {
  session_id: string;
  status: SessionStatus;
  hand_number: number;
  street: Street | null;
  board: string[];
  pot: number;
  collected_pot: number;
  current_bet: number;
  button: number;
  to_act: number | null;
  players: PlayerView[];
  legal: LegalView | null;
  result: HandResult | null;
  log: string[];
  /** During an all-in with every hand face up: equity at each street reached so far. */
  live_equity?: StreetEquity[] | null;
  opponent_model?: OpponentModelView | null;
  winner: number | null;
  config: {
    starting_stack: number;
    small_blind: number;
    big_blind: number;
    difficulty?: Difficulty;
    adaptive?: boolean;
  };
}

export interface GameEvent {
  type: string;
  [key: string]: unknown;
}

export interface Step {
  event: GameEvent;
  state: GameState;
}

export interface PlayResponse {
  state: GameState;
  steps: Step[];
}

export type Difficulty = "beginner" | "intermediate" | "advanced" | "expert";

export interface GameConfig {
  starting_stack: number;
  small_blind: number;
  big_blind: number;
  player_name: string;
  difficulty: Difficulty;
  /** Let the opponent adapt to your observed tendencies (Intermediate and Advanced). */
  adaptive: boolean;
}

export interface TrackedStat {
  key: string;
  label: string;
  hint: string;
  /** Observed frequency (null before the first opportunity). Older hands count less. */
  rate: number | null;
  count: number;
  opportunities: number;
  /** Shrunk estimate the opponent actually uses. */
  estimate: number;
  baseline: number;
  reliable: boolean;
}

export interface OpponentModelView {
  adapts: boolean;
  weight: number;
  policy: string;
  hands: number;
  /** Saved hands from earlier matches behind the starting picture, at half weight. */
  remembered?: number;
  min_opportunities: number;
  stats: TrackedStat[];
  adjustments: string[];
}

// ------------------------------------------------------------------ coaching (v0.3.5)

export type Grade = "good" | "close" | "questionable" | "mistake" | "ungraded";
export type Concept =
  | "pot_odds"
  | "draws"
  | "value_betting"
  | "bluffing"
  | "bet_sizing"
  | "preflop"
  | "reads";
export type TrainingDifficulty = "beginner" | "intermediate" | "advanced";

export interface CoachOption {
  key: string;
  action: string;
  amount: number | null;
  label: string;
  /** Estimated chips from the moment of the decision (fold = 0); null when not modelled. */
  ev: number | null;
  basis: "pot odds" | "fold model" | "guideline" | "not modelled";
  equity_when_called: number | null;
  fold_rate: number | null;
  detail: string;
}

export interface RangeCheck {
  name: "tighter" | "looser";
  label: string;
  description: string;
  range_size: number;
  equity: number;
  /** Estimated EV of each modelled option (chips) against this range. */
  evs: Record<string, number>;
}

export type LessonKind = "exact" | "estimate" | "assumption" | "model" | "guideline";

/** The decision as five steps (v0.4.2): what you did, knew, estimated, the alternative, the principle. */
export interface Lesson {
  did: string;
  known: string[];
  estimated: string[];
  math: { text: string; kind: LessonKind }[];
  alternative: string;
  principle: string;
  also: string[];
}

export interface TendencyEvidence {
  key: string;
  phrase: string;
  estimate: number;
  low: number;
  high: number;
  reference: number;
  seen: number;
  reliable: boolean;
  used: boolean;
  clear: boolean;
}

export interface OpponentInfo {
  evidence: TendencyEvidence[];
  used: string[];
  style: string[];
  note: string;
}

export interface DecisionReview {
  street: string;
  hole: string[];
  board: string[];
  hand: string;
  position: string;
  pot: number;
  to_call: number;
  stack: number;
  big_blind: number;
  history: string[];
  spot: "facing_bet" | "unbet" | "unopened";
  concept: Concept;
  equity: number | null;
  equity_se: number | null;
  equity_method: string | null;
  required_equity: number | null;
  range_size: number | null;
  range_steps: string[];
  reads: string[];
  options: CoachOption[];
  best: string[];
  chosen: string | null;
  grade: Grade;
  grade_label: string;
  confidence: "low" | "medium" | "high";
  ev_loss: number;
  tags: string[];
  headline: string;
  explanation: string;
  details: string[];
  caveats: string[];
  /** The same comparison against a tighter and a looser opponent range (v0.4.1+). */
  range_check?: RangeCheck[];
  /** Whether the verdict holds against every range in ``range_check``. */
  robust?: boolean | null;
  /** v0.4.2: no more betting can follow, so equity is realised in full. */
  betting_closed?: boolean;
  /** v0.4.2: share of its equity a call must realise to break even (before the river). */
  realization_needed?: number | null;
  /** v0.4.2: what the coach knows about the opponent, with sample sizes. */
  opponent?: OpponentInfo | null;
  /** v0.4.2: the explanation as steps (absent on reviews saved by older versions). */
  lesson?: Lesson | Record<string, never>;
  /** The decision point as public data, for "practise this spot". */
  spot_data?: Record<string, unknown>;
}

export interface HandReview {
  hand_number: number;
  decisions: DecisionReview[];
  counts: Record<Grade, number>;
  net: number;
  net_bb: number;
  ev_loss_bb: number;
  quality: "sound" | "mixed" | "costly" | "none";
  verdict: string;
  hindsight: string | null;
  tags: string[];
}

// ------------------------------------------------------------------ training (v0.3.6)

export interface TrainingScenario {
  id: string;
  difficulty: TrainingDifficulty;
  concept: Concept;
  concept_label: string;
  concept_blurb: string;
  hero: string[];
  board: string[];
  street: string;
  position: string;
  pot: number;
  to_call: number;
  stack: number;
  opponent_stack: number;
  big_blind: number;
  history: string[];
  hand: string;
  choices: { key: string; label: string }[];
  opponent: {
    name: string;
    stats: { key: string; label: string; rate: number | null; opportunities: number; baseline: number }[];
  } | null;
  hints: string[];
  /** Set when the situation was fixed to practise a leak (v0.4.4). */
  focus?: Focus | null;
  focus_label?: string | null;
}

export interface TrainingAlternative {
  key: string;
  label: string;
  ev: number | null;
  ev_bb: number | null;
  basis: CoachOption["basis"];
  grade: Grade;
  grade_label: string;
  explanation: string;
  fold_rate: number | null;
  equity_when_called: number | null;
  detail: string;
}

export interface TrainingAnswer {
  id: string;
  concept: Concept;
  choice: string;
  correct: boolean;
  acceptable: boolean;
  analysis: DecisionReview;
  alternatives: TrainingAlternative[];
}

// ------------------------------------------------------------------ hand history (v0.4.3)

/** A completed hand as public data (see backend ``pokerlab/history.py``). */
export interface HandRecord {
  v: 1;
  id: string;
  t: number;
  session: string;
  hand_number: number;
  mode: "play";
  difficulty: string | null;
  adaptive: boolean | null;
  hero: number;
  names: string[];
  hero_cards: string[];
  /** Opponent cards by seat, only when they were shown (null otherwise). */
  opponent_cards: Record<string, string[] | null>;
  board: string[];
  events: ({ type: string; decision?: number } & Record<string, unknown>)[];
  decisions_linked: boolean;
  coaching: HandReview | null;
}

/** The table after one event, rebuilt by the server from the recorded events. */
export interface HandFrame {
  index: number;
  type: string;
  text: string | null;
  street: string;
  board: string[];
  pot: number;
  bets: number[];
  stacks: number[];
  folded: boolean[];
  actor: number | null;
  /** Index into ``coaching.decisions`` for the player's own actions. */
  decision: number | null;
  to_call: number | null;
  /** Opponent cards shown so far (by seat). */
  visible: Record<string, string[]>;
  awarded: Record<string, number> | null;
}

export interface HandSummaryDecision {
  i: number;
  street: string;
  spot: string;
  action: string | null;
  grade: Grade;
  confidence: "low" | "medium" | "high";
  /** Whether the verdict held for the tighter and looser range (v0.4.4 summaries). */
  robust?: boolean | null;
  tags: string[];
  concept: Concept;
  pot: number;
  to_call: number;
  stack: number;
  equity: number | null;
  required: number | null;
  ev_loss: number;
}

export interface HandSummary {
  id: string;
  t: number;
  hand_number: number;
  session: string;
  difficulty: string | null;
  position: string;
  big_blind: number;
  hero_cards: string[];
  opponent_cards: string[] | null;
  board: string[];
  hand_class: string;
  hand_percentile: number;
  final_hand: string | null;
  final_category: string | null;
  net: number;
  net_bb: number;
  pot: number;
  pot_bb: number;
  result: "won" | "lost" | "split" | "even";
  showdown: boolean;
  last_street: string;
  flagged: number;
  quality: HandReview["quality"] | null;
  ev_loss_bb: number | null;
  tags: string[];
  decisions: HandSummaryDecision[];
  // v0.4.8 (summary version 3)
  adaptive?: boolean | null;
  stack_bb?: number;
  vpip?: boolean;
  pfr?: boolean;
  won_showdown?: boolean;
  allin?: { street: string; equity: number; pot: number; adjusted: number; adjusted_bb: number; variance: number } | null;
  ev_net_bb?: number;
}

// ------------------------------------------------------------------ leaks (v0.4.4)

/** A focus fixes a generated scenario's situation (never its answer). */
export type Focus = "large_bets" | "river";

export type LeakStatus = "leak" | "uncertain" | "possible" | "strength" | "ok" | "insufficient";

/** A decision that supports (or weakens) a finding: decision-time facts only. */
export interface LeakHand {
  id: string;
  hand_number: number;
  t: number;
  decision: number | null;
  street: string;
  action: string | null;
  grade: Grade;
  confidence: "low" | "medium" | "high";
  equity: number | null;
  required: number | null;
  pot: number;
  to_call: number;
  big_blind: number;
  hero_cards: string[];
  /** "flagged" (counts as evidence) or "uncertain" (depended on an assumption). */
  kind: "flagged" | "uncertain";
}

export interface RateComparison {
  before: { flagged: number; opportunities: number; rate: number | null };
  after: { flagged: number; opportunities: number; rate: number | null };
  change: "improving" | "worsening" | "no_clear_change" | "insufficient";
}

export interface LeakItem {
  key: string;
  title: string;
  description: string;
  concept: Concept;
  status: LeakStatus;
  opportunities: number;
  flagged: number;
  uncertain: number;
  /** Opportunities the coach graded with medium or high confidence. */
  judged: number;
  rate: number | null;
  /** 90% confidence interval for the flagged rate (v0.4.5: exact, on the effective sample). */
  low: number;
  high: number;
  /** v0.4.5: how the evidence is described (see backend coach/leaks.py). */
  evidence?: LeakEvidence;
  /** Variance inflation from decisions in the same hand (1 = none). */
  design_effect?: number;
  effective_opportunities?: number;
  p_value?: number | null;
  q_value?: number | null;
  hands: LeakHand[];
  missing?: string[];
  split?: { calls: number; folds: number };
  conditions?: {
    key: string;
    label: string;
    flagged: number;
    opportunities: number;
    rate: number;
    rate_elsewhere: number;
    opportunities_elsewhere: number;
    p_value?: number;
    tested?: number;
    focus: Focus | null;
  }[];
  trend?: RateComparison;
  practice?: {
    answers: number;
    score: number | null;
    recent_score: number | null;
    first_at: number | null;
    last_at: number | null;
    since: RateComparison | null;
    /** v0.4.5: first-time scenarios versus repeated ones and your own hands. */
    new_answers?: number;
    new_score?: number | null;
    seen_answers?: number;
    seen_score?: number | null;
  };
  recommendation?: { concept: Concept; focus: Focus | null; focus_label: string | null; text: string; hands: LeakHand[] };
}

export type LeakEvidence =
  | "supported_weakness"
  | "uncertain"
  | "possible"
  | "supported_strength"
  | "no_clear_weakness"
  | "insufficient";

export interface AnswerRate {
  answers: number;
  correct: number;
  rate: number | null;
}

/** v0.4.5: does practice show up on new situations? (backend coach/evaluation.py) */
export interface TrainingEvaluation {
  status: "evaluating" | "improving" | "no_clear_change" | "declining";
  answers: number;
  new_answers: number;
  seen_answers: number;
  needed: number;
  held_out: {
    early: AnswerRate;
    late: AnswerRate;
    compared: number;
    difference: number | null;
    p_value: number;
    strata: number;
    change: "improving" | "declining" | "no_clear_change" | "insufficient";
  };
  familiar: { early: AnswerRate; late: AnswerRate; answers: number; change: RateComparison["change"] };
  table: RateComparison | null;
}

export interface LeakReport {
  hands: number;
  decisions: number;
  confident_decisions: number;
  status: "ready" | "insufficient";
  needed: number;
  leaks: LeakItem[];
  strengths: LeakItem[];
  watch: LeakItem[];
  other: LeakItem[];
  window: number;
  /** Weaknesses tested at once (the multiple-testing family), v0.4.5. */
  tested?: number;
  training?: TrainingEvaluation;
  rules: {
    min_opportunities: number;
    min_flagged: number;
    min_rate: number;
    strength_min_opportunities: number;
    strength_max_rate: number;
    trend_min: number;
    interval: string;
    min_graded: number;
  };
}

// ------------------------------------------------------------------ analytics (v0.4.8)

export type Verdict = "insufficient" | "winning" | "losing" | "unclear";

export interface WinRate {
  hands: number;
  bb_per_100: number | null;
  total_bb: number;
  sd_bb: number | null;
  se: number | null;
  low: number | null;
  high: number | null;
  level: number;
  method: "t" | "clustered" | null;
  verdict: Verdict;
  p_value: number | null;
  hands_for_precision: number | null;
  hands_to_confirm: number | null;
}

export interface Segment {
  hands: number;
  sessions: number;
  win_rate: WinRate;
  allin_adjusted: WinRate;
  vpip: number | null;
  pfr: number | null;
  saw_flop: number | null;
  wtsd: number | null;
  wsd: number | null;
}

export interface BankrollPoint {
  n: number;
  t: number;
  id: string;
  net: number;
  cum: number;
  ev: number;
}

export interface HandCell {
  hand: string;
  dealt: number;
  expected: number;
  net_bb: number;
  bb_per_hand: number | null;
  shrunk: number;
  weight: number;
  vpip: number | null;
  pfr: number | null;
  low: number | null;
  high: number | null;
}

export interface Comparison {
  diff: number;
  low: number;
  high: number;
  p_value: number;
  significant: boolean;
}

export type TrendReport =
  | { status: "insufficient"; needed: number; hands: number }
  | {
      status: "ok";
      split_at: number;
      early_hands: number;
      late_hands: number;
      early: WinRate;
      late: WinRate;
      results: Comparison;
      adjusted: Comparison;
      quality: {
        early_loss_per_100: number;
        late_loss_per_100: number;
        diff_per_100: number;
        low: number;
        high: number;
        significant: boolean;
        p_value: number;
        early_flag_rate: number | null;
        late_flag_rate: number | null;
      } | null;
      verdict: "decisions_improved" | "decisions_worse" | "results_improved" | "results_worse" | "variance";
    };

export interface AnalyticsReport {
  hands: number;
  filters: { difficulty: string | null; last: number | null };
  available_difficulties: string[];
  first_t: number | null;
  last_t: number | null;
  overall: Segment;
  bankroll: {
    points: BankrollPoint[];
    thinned: boolean;
    session_starts: number[];
    sd_bb: number | null;
    max_drawdown_bb: number;
    peak_bb: number;
  };
  starting_hands: {
    cells: HandCell[];
    overall_bb_per_hand: number | null;
    classes_dealt: number;
    prior_sd: number;
    shrink_hands: number;
  };
  positions: (Segment & { position: string })[];
  opponents: (Segment & { difficulty: string; adaptive_share: number | null })[];
  luck: {
    spots: number;
    luck_bb: number;
    sd_bb: number;
    z: number | null;
    p_value: number | null;
    verdict: "none" | "normal" | "lucky" | "unlucky";
    mean_equity?: number;
  };
  trend: TrendReport;
  settings: {
    level: number;
    min_hands: number;
    prior_sd_bb: number;
    prior_weight: number;
    min_clusters: number;
    hand_prior_sd: number;
    precision_target: number;
  };
  window: number;
  truncated: boolean;
}

// ------------------------------------------------------------------ simulation lab (v0.5.0)

export type LabMode = "duplicate" | "standard";

export interface LabStrategy {
  id: string;
  label: string;
  family: "opponent" | "reference" | "style";
  description: string;
  adaptive: boolean;
  cost_ms: number;
  cost_deep_ms: number;
}

export interface LabConfig {
  strategies: string[];
  hands: number;
  mode: LabMode;
  seed: number;
  stack_bb: number;
  session_hands: number;
}

export interface LabInfo {
  strategies: LabStrategy[];
  workers: number;
  limits: {
    min_hands: number;
    max_hands: number;
    max_total_hands: number;
    min_strategies: number;
    max_strategies: number;
    stacks_bb: number[];
    session_range: [number, number];
    max_seed: number;
    /** Largest estimated run time this server accepts, in seconds (null: no limit). */
    max_seconds?: number | null;
    /** Actual run time after which a running experiment is stopped (null: no limit). */
    max_runtime_seconds?: number | null;
  };
  defaults: LabConfig;
  version: string;
}

export interface LabEstimate {
  config: LabConfig;
  matchups: number;
  total_hands: number;
  estimate_seconds: number;
  max_seconds?: number | null;
  workers: number;
}

export interface LabEstimateStats {
  units: number;
  hands: number;
  bb_per_100: number | null;
  sd_unit_bb: number | null;
  se: number | null;
  se_iid: number | null;
  low: number | null;
  high: number | null;
  df: number | null;
  level: number;
  method: "t" | "clustered" | null;
  clusters: number | null;
  p_value: number | null;
  /** "provisional": the run was stopped early, so no verdict is drawn from it. */
  verdict: "insufficient" | "a_better" | "b_better" | "unclear" | "provisional";
  dependence_warning: boolean;
  hands_for_precision: number | null;
}

export interface LabTrajectory {
  x_label: "deals" | "hands";
  x: number[];
  total: number[];
  table1: number[] | null;
  table2: number[] | null;
  thinned: boolean;
}

export interface LabConvergencePoint {
  hands: number;
  bb_per_100: number;
  low: number;
  high: number;
}

export interface LabStyle {
  hands: number;
  vpip: number | null;
  pfr: number | null;
  aggression: number | null;
  saw_flop: number | null;
  wtsd: number | null;
  wsd: number | null;
}

export interface MatchupReport {
  a: string;
  b: string;
  a_label: string;
  b_label: string;
  adaptive: boolean;
  mode: LabMode;
  sessions: number;
  deals: number;
  hands: number;
  planned_hands: number;
  complete: boolean;
  estimate: LabEstimateStats;
  variance: {
    unpaired_se: number;
    paired_se: number;
    reduction: number | null;
    equivalent_hands: number | null;
    table_correlation: number | null;
  } | null;
  trajectory: LabTrajectory;
  band_sd: number | null;
  convergence: { paired: LabConvergencePoint[]; unpaired: LabConvergencePoint[] | null };
  styles: { a: LabStyle; b: LabStyle };
  table: { avg_pot_bb: number | null; flop: number | null; showdown: number | null; allin: number | null };
}

export interface RoundRobinCell {
  row: string;
  col: string;
  bb_per_100: number;
  low: number;
  high: number;
  p_value: number | null;
  /** Holm-adjusted over the planned matchups; null when this one was stopped early. */
  p_holm: number | null;
  significant: boolean;
  /** False when the matchup was stopped early: it has no verdict. */
  complete?: boolean;
}

export interface RoundRobinReport {
  league: { strategy: string; label: string; rank: number; bb_per_100: number; se: number; low: number; high: number; df: number | null }[];
  cells: RoundRobinCell[];
  comparisons: number;
}

export interface LabReport {
  version: string;
  protocol: number;
  config: LabConfig;
  matchups: MatchupReport[];
  round_robin: RoundRobinReport | null;
  /** Every planned matchup ran every planned hand (absent in reports before v0.5.0). */
  complete?: boolean;
  stopped_by?: "user" | "time_limit" | null;
  settings: { level: number; min_clusters: number; precision_target: number; hands_per_unit: number };
}

/** "interrupted": cut off by a restart; it can be resumed or discarded. */
export type LabStatus = "queued" | "running" | "done" | "cancelled" | "failed" | "interrupted" | "discarded";

export interface LabProgress {
  hands_done: number;
  total_hands: number;
  fraction: number;
  elapsed: number;
  hands_per_second: number | null;
  eta_seconds: number;
  cpu_seconds: number;
}

export interface LabJobSummary {
  id: string;
  status: LabStatus;
  config: LabConfig;
  labels: string[];
  created: number;
  finished: number | null;
  progress: LabProgress;
}

export interface LabJobMatchup {
  a: string;
  b: string;
  a_label: string;
  b_label: string;
  hands_done: number;
  planned_hands: number;
  cached: boolean;
  status: "pending" | "running" | "done";
  estimate?: LabEstimateStats;
  live?: { provisional_bb_per_100: number | null; trajectory: LabTrajectory | null };
}

export interface LabJob extends LabJobSummary {
  workers: number;
  estimate_seconds: number;
  max_runtime_seconds?: number | null;
  /** Why a cancelled experiment stopped: the user, or the server's time limit. */
  stopped_by?: "user" | "time_limit" | null;
  /** Interrupted, and this version of PokerLab may continue it. */
  resumable?: boolean;
  error: string | null;
  matchups: LabJobMatchup[];
  report: LabReport | null;
}

// ------------------------------------------------------------------ Kuhn poker

export interface KuhnAgent {
  ref: string;
  label: string;
  note: string;
  bet: Record<string, number>;
  exploitability: number;
  value: number;
  distance: number;
}

export interface KuhnInfo {
  agents: KuhnAgent[];
  algorithms: { id: string; about: string; max_iterations: number; random: boolean }[];
  equilibrium: Record<string, [number, number]>;
  max_match_hands: number;
}

export interface KuhnCheckpoint {
  iterations: number;
  nodes: number;
  seconds: number;
  exploitability: number;
  value: number;
  bet: Record<string, number>;
}

export interface KuhnRun {
  id: string;
  algorithm: string;
  iterations: number;
  seed: number;
  status: "queued" | "running" | "done" | "stopped" | "failed" | "interrupted" | "discarded";
  resumable?: boolean;
  checkpoints: KuhnCheckpoint[];
}

export interface KuhnStrategy {
  id: string;
  t: number;
  algorithm: string;
  iterations: number;
  seed: number;
  checkpoints: KuhnCheckpoint[];
}

export interface KuhnReview {
  infoset: string;
  betting: string[];
  legal: string[];
  action: string;
  estimates: {
    values: { p: number; b: number };
    recommended: string[];
    ev_loss: number;
    equilibrium_bet_range: [number, number];
  };
}

export interface KuhnGame {
  id: string;
  opponent: { ref: string; label: string; note: string };
  hand_number: number;
  position: "first" | "second";
  card: string | null;
  betting: string[];
  pot: number;
  legal: { action: "p" | "b"; label: string }[];
  result: { net: number; showdown: boolean; opponent_card: string | null } | null;
  review: KuhnReview[] | null;
  net: number;
  saved?: boolean;
}

export interface KuhnSummary {
  decisions: number;
  hands: number;
  net: number;
  ev_loss_per_hand: number | null;
  infosets: {
    infoset: string;
    decisions: number;
    bet_rate: number;
    low: number;
    high: number;
    equilibrium: [number, number];
    ev_loss: number;
  }[];
  opponents: { label: string; hands: number; net: number }[];
}

export interface KuhnComparison {
  agents: KuhnAgent[];
  matrix: number[][];
  equilibrium: Record<string, [number, number]>;
}

export interface KuhnMatch {
  hands: number;
  seed: number;
  mean: number;
  low: number | null;
  high: number | null;
  exact: number;
  series: [number, number][];
}
