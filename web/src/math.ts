import type { Game } from "./data";

/** Each bet risks 1 unit at the usual price of -110: a win pays 100/110, a loss costs 1. */
export const WIN = 100 / 110;
export const BREAK_EVEN = 110 / 210;
/** The slider shows 52.4, but the suggestion rule uses the exact break-even point. */
export const threshold = (percent: number) => (Math.abs(percent - 52.4) < 0.01 ? BREAK_EVEN : percent / 100);

export interface Settled { day: number; chance: number; won: 0 | 1 | null }
export interface Point { day: number; units: number }
export interface Record_ {
  won: number; lost: number; tied: number; bets: number; units: number; rate: number; ret: number;
  error: number; path: Point[];
}

/** Profit from betting 1 unit on every row whose chance to cover is at least `least`. */
export function profit(rows: Settled[], least = 0): Record_ {
  let won = 0, lost = 0, tied = 0, units = 0;
  const path: Point[] = [];
  for (const r of [...rows].sort((a, b) => a.day - b.day)) {
    if (r.chance < least) continue;
    if (r.won === null) { tied++; continue; }
    if (r.won) { won++; units += WIN; } else { lost++; units -= 1; }
    const last = path[path.length - 1];
    if (last?.day === r.day) last.units = units; else path.push({ day: r.day, units });
  }
  const bets = won + lost;
  return { won, lost, tied, bets, units, path, rate: bets ? won / bets : 0,
    ret: bets ? units / bets : 0, error: bets ? 1.96 * Math.sqrt(0.25 / bets) : 0 };
}

export const signed = (n: number, digits = 1) => {
  const text = Math.abs(n).toFixed(digits);
  return Number(text) === 0 ? text : (n < 0 ? "−" : "+") + text;
};
/** Spreads can land on quarter points when two sportsbooks differ. */
export const spread = (n: number) => (n === 0 ? "even" : (n < 0 ? "−" : "+") + String(Math.abs(n)));
export const pct = (n: number, digits = 0) => `${(100 * n).toFixed(digits)}%`;

export function confidence(chance: number): string {
  if (chance < 0.55) return "Toss-up";
  if (chance < 0.65) return "Lean";
  if (chance < 0.8) return "Likely";
  return chance < 0.92 ? "Strong" : "Very strong";
}

export const favourite = (g: Game) => {
  const home = g.home_win >= 0.5;
  return { home, name: home ? g.home : g.away, chance: home ? g.home_win : 1 - g.home_win };
};

/** Dates are calendar days in the US East, so never convert them between time zones. */
export const dayName = (date: string, long = false) =>
  new Date(`${date}T12:00:00Z`).toLocaleDateString("en-US", {
    timeZone: "UTC", weekday: long ? "long" : "short", month: "short", day: "numeric" });
export const addDays = (date: string, days: number) =>
  new Date(Date.parse(`${date}T12:00:00Z`) + days * 864e5).toISOString().slice(0, 10);
export const daysBetween = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);
export const easternToday = (now = new Date()) =>
  now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
export const seasonName = (end: number | string) => `${Number(end) - 1}–${String(end).slice(2)}`;
export const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
export const stamp = (iso: string) =>
  new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
