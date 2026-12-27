import type {
  ActionType,
  Concept,
  GameConfig,
  GameState,
  HandFrame,
  HandRecord,
  HandReview,
  HandSummary,
  KuhnComparison,
  KuhnGame,
  KuhnInfo,
  KuhnMatch,
  KuhnRun,
  KuhnStrategy,
  KuhnSummary,
  AnalyticsReport,
  LabConfig,
  LabEstimate,
  LabInfo,
  LabJob,
  LabJobSummary,
  LeakReport,
  Focus,
  PlayResponse,
  TrainingAnswer,
  TrainingDifficulty,
  TrainingScenario,
} from "../types";
import { CLIENT_HEADER, clientKey } from "./client";
import type { SavedMatch } from "./match";

const BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

/** Every request carries this browser's client key (see ``./client``), merged with any
 * headers the caller sets (the profile key, for example). */
function withHeaders(init?: RequestInit): RequestInit {
  return {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers as Record<string, string>), [CLIENT_HEADER]: clientKey() },
  };
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`${BASE}${path}`, withHeaders(init));
  } catch {
    throw new ApiError("Cannot reach the PokerLab server. Is the backend running?", 0);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await send(path, init);
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d: { msg?: string }) => d.msg).join("; ")
      : typeof detail === "string"
        ? detail
        : `Request failed (${res.status})`;
    throw new ApiError(message, res.status);
  }
  return body as T;
}

let playToken: string | null = null;

/** The profile whose decision log receives the moves made at the table (``null``: none yet;
 * those decisions are filled in when the finished hand is saved). */
export function setPlayProfile(token: string | null | undefined): void {
  playToken = token ?? null;
}

export const api = {
  /** ``match``: an interrupted match to continue. With a profile, the opponent also starts
   * from what earlier saved hands showed about the player. */
  createSession: (config: GameConfig, match?: SavedMatch | null) =>
    request<PlayResponse>("/api/sessions", {
      method: "POST",
      ...(playToken ? { headers: { Authorization: `Bearer ${playToken}` } } : {}),
      body: JSON.stringify(
        match
          ? { ...config, resume: { stacks: match.stacks, button: match.button, hand_number: match.hand_number } }
          : config,
      ),
    }),
  getSession: (sessionId: string) => request<GameState>(`/api/sessions/${sessionId}`),
  /** End a game on the server (its slot is freed for this browser's next one). */
  deleteSession: (sessionId: string) => request<null>(`/api/sessions/${sessionId}`, { method: "DELETE" }),
  startHand: (sessionId: string) =>
    request<PlayResponse>(`/api/sessions/${sessionId}/hands`, { method: "POST" }),
  act: (sessionId: string, action: ActionType, amount?: number) =>
    request<PlayResponse>(`/api/sessions/${sessionId}/actions`, {
      method: "POST",
      ...(playToken ? { headers: { Authorization: `Bearer ${playToken}` } } : {}),
      body: JSON.stringify(amount === undefined ? { action } : { action, amount }),
    }),
};

export const coachApi = {
  review: (sessionId: string, hand: number) =>
    request<HandReview>(`/api/sessions/${sessionId}/hands/${hand}/review`),
  /** The finished hand as a history record (public information only), for saving. */
  record: (sessionId: string, hand: number) => request<HandRecord>(`/api/sessions/${sessionId}/hands/${hand}/record`),
  scenario: (difficulty: TrainingDifficulty, concept: Concept, seed?: number, focus?: Focus | null) =>
    request<TrainingScenario>(
      `/api/training/scenario?difficulty=${difficulty}&concept=${concept}` +
        (seed === undefined ? "" : `&seed=${seed}`) +
        (focus ? `&focus=${focus}` : ""),
    ),
  practice: (spot: Record<string, unknown>, difficulty: TrainingDifficulty, chosen?: string | null) =>
    request<TrainingScenario>("/api/training/practice", {
      method: "POST",
      body: JSON.stringify({ spot, difficulty, chosen: chosen ?? null }),
    }),
  answer: (id: string, choice: string) =>
    request<TrainingAnswer>("/api/training/answer", { method: "POST", body: JSON.stringify({ id, choice }) }),
};

// ------------------------------------------------------------------ progress storage (v0.4)

export interface ServerProfile {
  profile_id: string;
  name: string;
  created_at: number;
  updated_at: number;
  counts?: { answers: number; decisions: number; hands?: number };
}

export interface DecisionLog {
  decisions: number;
  /** Kuhn poker decisions, counted apart from Hold'em. */
  kuhn_decisions?: number;
  hands: number;
  unfinished_hands: number;
  training: number;
  evaluation: number;
  bytes: number;
  limit: number;
  full: boolean;
}

export interface UploadResult {
  added: { answers: number; decisions: number };
  accepted: { answers: number; decisions: number };
  rejected: { kind: "answers" | "decisions"; id: string | null; error: string }[];
}

function authed(token: string, init: RequestInit = {}): RequestInit {
  return { ...init, headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` } };
}

export const profileApi = {
  create: (name: string) =>
    request<{ key: string; profile: ServerProfile }>("/api/profiles", { method: "POST", body: JSON.stringify({ name }) }),
  get: (token: string) => request<ServerProfile>("/api/profile", authed(token)),
  rename: (token: string, name: string) =>
    request<ServerProfile>("/api/profile", authed(token, { method: "PATCH", body: JSON.stringify({ name }) })),
  remove: (token: string) => request<null>("/api/profile", authed(token, { method: "DELETE" })),
  records: (token: string) =>
    request<{ answers: unknown[]; decisions: unknown[]; truncated: boolean }>("/api/profile/records", authed(token)),
  upload: (token: string, answers: unknown[], decisions: unknown[]) =>
    request<UploadResult>("/api/profile/records", authed(token, { method: "POST", body: JSON.stringify({ answers, decisions }) })),
  // Hand histories (v0.4.3)
  uploadHands: (token: string, hands: HandRecord[]) =>
    request<{ added: number; accepted: number; rejected: { id: string | null; error: string }[] }>(
      "/api/profile/hands",
      authed(token, { method: "POST", body: JSON.stringify({ hands }) }),
    ),
  hands: (token: string, limit = 500) =>
    request<{ hands: HandSummary[]; total: number }>(`/api/profile/hands?limit=${limit}`, authed(token)),
  /** Recurring weaknesses with their evidence, strengths, trends and practice (v0.4.4). */
  leaks: (token: string) => request<LeakReport>("/api/profile/leaks", authed(token)),
  /** Performance analytics over saved hands (v0.4.8). */
  analytics: (token: string, filters: { difficulty?: string | null; last?: number | null } = {}) => {
    const q = new URLSearchParams();
    if (filters.difficulty) q.set("difficulty", filters.difficulty);
    if (filters.last) q.set("last", String(filters.last));
    const qs = q.toString();
    return request<AnalyticsReport>(`/api/profile/analytics${qs ? `?${qs}` : ""}`, authed(token));
  },
  /** What the decision log holds. */
  decisionLog: (token: string) => request<DecisionLog>("/api/profile/decisions", authed(token)),
  /** All decision data as a zip file. */
  exportDecisions: async (token: string): Promise<Blob> => {
    const res = await send("/api/profile/decisions/export", authed(token));
    if (!res.ok) throw new ApiError(`Request failed (${res.status})`, res.status);
    return res.blob();
  },
  hand: (token: string, id: string) =>
    request<{ record: HandRecord; frames: HandFrame[] }>(`/api/profile/hands/${encodeURIComponent(id)}`, authed(token)),
};

/** The Simulation Lab (v0.5.0): strategy-versus-strategy experiments run on the server. */
export const labApi = {
  info: () => request<LabInfo>("/api/lab/strategies"),
  estimate: (config: LabConfig) =>
    request<LabEstimate>("/api/lab/estimate", { method: "POST", body: JSON.stringify(config) }),
  submit: (config: LabConfig) =>
    request<LabJob>("/api/lab/experiments", { method: "POST", body: JSON.stringify(config) }),
  get: (id: string) => request<LabJob>(`/api/lab/experiments/${encodeURIComponent(id)}`),
  list: () => request<{ experiments: LabJobSummary[] }>("/api/lab/experiments"),
  cancel: (id: string) => request<LabJob>(`/api/lab/experiments/${encodeURIComponent(id)}`, { method: "DELETE" }),
  resume: (id: string) => request<LabJob>(`/api/lab/experiments/${encodeURIComponent(id)}/resume`, { method: "POST" }),
  /** Per-deal results as CSV. Fetched rather than linked: a plain link could not carry
   * the client key, and the key must never go in a URL. */
  deals: async (id: string): Promise<Blob> => {
    const res = await send(`/api/lab/experiments/${encodeURIComponent(id)}/deals.csv`);
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new ApiError(typeof body?.detail === "string" ? body.detail : `Request failed (${res.status})`, res.status);
    }
    return res.blob();
  },
};


/** Kuhn poker. The profile key goes along so that decisions and strategies can be saved. */
const kuhnInit = (method?: string, body?: unknown): RequestInit => ({
  ...(method ? { method } : {}),
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  ...(playToken ? { headers: { Authorization: `Bearer ${playToken}` } } : {}),
});
const seg = encodeURIComponent;

export const kuhnApi = {
  info: () => request<KuhnInfo>("/api/kuhn/info"),
  train: (algorithm: string, iterations: number, seed: number) =>
    request<KuhnRun>("/api/kuhn/runs", kuhnInit("POST", { algorithm, iterations, seed })),
  run: (id: string) => request<KuhnRun>(`/api/kuhn/runs/${seg(id)}`),
  stop: (id: string) => request<KuhnRun>(`/api/kuhn/runs/${seg(id)}`, { method: "DELETE" }),
  resume: (id: string) => request<KuhnRun>(`/api/kuhn/runs/${seg(id)}/resume`, { method: "POST" }),
  strategies: () => request<{ strategies: KuhnStrategy[] }>("/api/kuhn/strategies", kuhnInit()),
  save: (run: string) => request<{ strategy: KuhnStrategy; new: boolean }>("/api/kuhn/strategies", kuhnInit("POST", { run })),
  remove: async (id: string): Promise<void> => {
    const res = await send(`/api/kuhn/strategies/${seg(id)}`, kuhnInit("DELETE"));
    if (!res.ok && res.status !== 404) throw new ApiError(`Request failed (${res.status})`, res.status);
  },
  compare: (agents: string[]) => request<KuhnComparison>("/api/kuhn/compare", kuhnInit("POST", { agents })),
  match: (a: string, b: string, hands: number, seed: number) =>
    request<KuhnMatch>("/api/kuhn/match", kuhnInit("POST", { a, b, hands, seed })),
  newGame: (opponent: string) => request<KuhnGame>("/api/kuhn/games", kuhnInit("POST", { opponent })),
  game: (id: string) => request<KuhnGame>(`/api/kuhn/games/${seg(id)}`),
  deal: (id: string) => request<KuhnGame>(`/api/kuhn/games/${seg(id)}/hands`, kuhnInit("POST")),
  act: (id: string, action: "p" | "b") => request<KuhnGame>(`/api/kuhn/games/${seg(id)}/actions`, kuhnInit("POST", { action })),
  summary: () => request<KuhnSummary>("/api/kuhn/summary", kuhnInit()),
};
