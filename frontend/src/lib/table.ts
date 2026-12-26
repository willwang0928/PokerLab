import type { Difficulty, GameConfig } from "../types";

/** The table settings last played with, kept on this device for the next launch. */
export const TABLE_KEY = "pokerlab.table.v1";

export const STACKS = [500, 1000, 2000, 5000];
export const BLINDS: [number, number][] = [
  [5, 10],
  [10, 20],
  [25, 50],
];
const DIFFICULTIES: Difficulty[] = ["beginner", "intermediate", "advanced", "expert"];

export const DEFAULT_CONFIG: GameConfig = {
  player_name: "You",
  starting_stack: 1000,
  small_blind: 5,
  big_blind: 10,
  difficulty: "intermediate",
  adaptive: true,
};

/** Valid settings from whatever was stored: anything missing or unknown gets its default. */
export function sanitizeConfig(raw: unknown): GameConfig {
  const r = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const d = DEFAULT_CONFIG;
  const blinds = BLINDS.find(([sb, bb]) => sb === r.small_blind && bb === r.big_blind);
  const name = typeof r.player_name === "string" ? r.player_name.trim().slice(0, 24) : "";
  return {
    player_name: name || d.player_name,
    starting_stack: STACKS.includes(r.starting_stack as number) ? (r.starting_stack as number) : d.starting_stack,
    small_blind: blinds ? blinds[0] : d.small_blind,
    big_blind: blinds ? blinds[1] : d.big_blind,
    difficulty: DIFFICULTIES.includes(r.difficulty as Difficulty) ? (r.difficulty as Difficulty) : d.difficulty,
    adaptive: typeof r.adaptive === "boolean" ? r.adaptive : d.adaptive,
  };
}

export function loadConfig(): GameConfig {
  try {
    return sanitizeConfig(JSON.parse(localStorage.getItem(TABLE_KEY) ?? "null"));
  } catch {
    return DEFAULT_CONFIG;
  }
}

export function saveConfig(c: GameConfig): void {
  try {
    localStorage.setItem(TABLE_KEY, JSON.stringify(c));
  } catch {
    /* a convenience only */
  }
}
