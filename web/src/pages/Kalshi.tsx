import { useState } from "react";
import type { Game } from "../data";
import { kalshi, pct } from "../math";

function Verdict({ name, bet }: { name: string; bet: { chance: number; needed: number; gain: number } }) {
  return (
    <p className={bet.gain > 0 ? "pick" : "note"}>
      <b>{name}: {bet.gain > 0 ? "worth more than its price" : "costs too much"}</b>{" "}
      <span>{pct(bet.chance, 1)} chance, needs {pct(bet.needed, 1)} to break even. {bet.gain > 0 ? "Expected gain" : "Expected loss"} {Math.abs(bet.gain).toFixed(1)}¢ per contract.</span>
    </p>
  );
}

/** Compares a Kalshi price the reader types in with the model. Nothing typed leaves the page. */
export function KalshiCheck({ g }: { g: Game }) {
  const start = Math.abs(g.suggestion?.spread ?? g.line?.margin ?? 0);
  const [home, setHome] = useState((g.line?.margin ?? 0) >= 0);
  const [points, setPoints] = useState(String(Math.floor(start) + 0.5));
  const [yes, setYes] = useState("");
  const [no, setNo] = useState("");
  if (!g.odds || g.final) return null;
  const need = Number(points), ok = points !== "" && need >= 0 && need < 80;
  const answer = kalshi(g.odds, home, need);
  const price = (text: string) => { const n = Number(text); return text !== "" && n > 0 && n < 100 ? n : null; };
  const [y, n] = [price(yes), price(no)];
  return (
    <>
      <h2>Check a Kalshi price</h2>
      <p>Type in the spread market you see on Kalshi.</p>
      <div className="tools kalshi">
        <label>Team<select id="k-team" value={home ? "h" : "a"} onChange={(e) => setHome(e.target.value === "h")}>
          <option value="a">{g.away}</option><option value="h">{g.home}</option></select></label>
        <label>Wins by over<input id="k-points" type="number" inputMode="decimal" min="0" step="1" value={points} onChange={(e) => setPoints(e.target.value)} /></label>
        <label>Yes price (¢)<input id="k-yes" type="number" inputMode="decimal" min="1" max="99" value={yes} onChange={(e) => setYes(e.target.value)} /></label>
        <label>No price (¢)<input id="k-no" type="number" inputMode="decimal" min="1" max="99" value={no} onChange={(e) => setNo(e.target.value)} /></label>
      </div>
      <div aria-live="polite">
        {ok ? <p>{home ? g.home : g.away} by more than {need}: <b>{pct(answer.yes, 1)}</b> chance.</p> : <p>Enter the number of points.</p>}
        {ok && y !== null && <Verdict name="Yes" bet={answer.buyYes(y)} />}
        {ok && n !== null && <Verdict name="No" bet={answer.buyNo(n)} />}
      </div>
      <p className="note">
        Includes Kalshi's general fee of 0.07 × price × (1 − price). Some markets may charge differently, so check the fee on your order.
        The chance blends the model with the sportsbook line, because past results show that is more accurate than the model alone.
        What you type stays on your device.
      </p>
    </>
  );
}
