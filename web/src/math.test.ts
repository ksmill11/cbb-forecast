import { expect, test } from "vitest";
import { addDays, confidence, easternToday, profit, signed, spread, threshold, kalshi, kalshiFee } from "./math";

const rows = [
  { day: 2, chance: 0.56, won: 1 as const }, { day: 1, chance: 0.51, won: 0 as const },
  { day: 2, chance: 0.53, won: null }, { day: 3, chance: 0.53, won: 0 as const },
];

test("profit pays 100/110 for a win, costs 1 for a loss and returns ties", () => {
  const all = profit(rows);
  expect([all.won, all.lost, all.tied, all.bets]).toEqual([1, 2, 1, 3]);
  expect(all.units).toBeCloseTo(100 / 110 - 2);
  expect(all.path.map((p) => p.day)).toEqual([1, 2, 3]);
  expect(all.path[2].units).toBeCloseTo(all.units);
});

test("the threshold keeps only picks at least that confident", () => {
  expect(profit(rows, 0.53)).toMatchObject({ won: 1, lost: 1, tied: 1 });
  expect(profit(rows, 0.9)).toMatchObject({ bets: 0, units: 0, rate: 0, ret: 0 });
});

test("the default threshold is the exact break-even point", () => {
  expect(threshold(52.4)).toBeCloseTo(110 / 210, 10);
  expect(threshold(54)).toBe(0.54);
});

test("numbers and dates read correctly", () => {
  expect([signed(-2.04), signed(3), signed(-0.01)]).toEqual(["−2.0", "+3.0", "0.0"]);
  expect([spread(-2.75), spread(3), spread(0)]).toEqual(["−2.75", "+3", "even"]);
  expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  expect(easternToday(new Date("2027-01-01T03:00:00Z"))).toBe("2026-12-31");
  expect([confidence(0.5), confidence(0.7), confidence(0.95)]).toEqual(["Toss-up", "Likely", "Very strong"]);
});

test("Kalshi contracts are judged after the fee, from either side", () => {
  const odds = { middle: 4, width: 6 };
  expect(kalshi(odds, true, 4).yes).toBeCloseTo(0.5);
  expect(kalshi(odds, true, 9.5).yes).toBeLessThan(0.3);
  expect(kalshi(odds, false, 4.5).yes + kalshi(odds, true, -4.5).yes).toBeCloseTo(1);
  expect(kalshiFee(0.5)).toBeCloseTo(0.0175);
  expect(kalshi(odds, true, 4).buyYes(50).gain).toBeCloseTo(-1.75);
  expect(kalshi(odds, true, 4).buyNo(45).gain).toBeCloseTo(50 - 45 - 1.7325);
});
