import { useEffect, useState } from "react";

export interface Suggestion { side: string; home_side: boolean; spread: number; gap: number; chance: number }
export interface Game {
  game_id: number; date: string; tip_utc: string | null; home: string; away: string; neutral: boolean;
  home_score: number; away_score: number; margin: number; total: number; home_win: number;
  margin_range: [number, number]; total_range: [number, number]; sd_margin: number;
  reasons: { group: string; points: number }[];
  line: { margin: number; total: number | null; open_margin: number | null; books: number; seen_at: string } | null;
  margin_gap: number | null; cover_chance: number | null; logged_at: string; model: string;
  odds: { middle: number; width: number } | null;
  status: string; final: [number, number] | null; suggestion: Suggestion | null; still_suggested: boolean;
}
export interface LiveRow {
  game_id: number; date: string; home: string; away: string; chance: number | null; won: 0 | 1 | null;
  pick: Suggestion | null; home_win: number; home_won: boolean; miss: number;
}
export interface Meta {
  updated: string; season: number; results_through: string; last_prediction: string | null;
  model: string | null; break_even: number; next_game: string | null;
}
export interface Rating {
  rank: number; team_id: number; team: string; conference: string; games: number;
  overall: number; offense: number; defense: number; pace: number;
}
export type Stat = "min" | "pts" | "reb" | "ast" | "fg3m";
export interface PlayerLine {
  player_id: number; name: string; game_id: number; date: string; home_side: boolean; team: string;
  opponent: string; play: number; stats: Record<Stat, [number, number, number]>;
  average: Partial<Record<Stat, [number, number]>>; real: Record<Stat, number> | null;
}
type PlayerScores = Record<string, Record<string, number>>;
export interface PlayerReport {
  test: { players: number; stats: PlayerScores } | null; live: { players: number; stats: PlayerScores };
}
interface Paper { won: number; lost: number; tied: number; win_rate: number | null; units: number; error: number | null }
export interface Openers {
  start: string; enough: number; picks: number; finished: number; verdict: string;
  first_price?: Paper; one_look_later?: Paper; still_there?: number | null; points_gained?: number | null;
  waiting: { game_id: number; date: string; home: string; away: string; side: string; spread: number;
    opener: number | null; next_spread: number | null; last_spread: number | null; seen_at: string }[];
}
type Bet = [number, number, 0 | 1 | null];
export type Backtest = Record<"opening" | "last", Record<string, { start: string; end: string; bets: Bet[] }>>;
type Scores = Record<string, Record<string, number | null>>;
export interface Report {
  opened: string; all_games: Scores; games_with_a_line: Scores; games_with_a_checked_line?: Scores;
  calibration: Record<string, { games: number; said: number; happened: number }>;
}

const cache = new Map<string, Promise<unknown>>();
export type Loaded<T> = { data?: T; error?: boolean };

export function useData<T>(name: string): Loaded<T> {
  const [state, set] = useState<Loaded<T>>({});
  useEffect(() => {
    let on = true;
    if (!cache.has(name)) {
      cache.set(name, fetch(`${import.meta.env.BASE_URL}data/${name}.json`, { cache: "no-cache" })
        .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); }));
    }
    cache.get(name)!.then((d) => on && set({ data: d as T }),
      () => { cache.delete(name); if (on) set({ error: true }); });
    return () => { on = false; };
  }, [name]);
  return state;
}
