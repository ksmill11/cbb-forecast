import { useMemo, useState } from "react";
import { ProfitChart } from "../charts";
import { useData, type Openers, type Backtest, type LiveRow, type Meta } from "../data";
import { addDays, dayName, daysBetween, pct, profit, seasonName, signed, spread, threshold, type Record_, type Settled } from "../math";
import { Choice, Failed, Loading, Table } from "../ui";

function Half({ title, sub, r, range, days, color }: {
  title: string; sub: string; r: Record_; range: [number, number]; days: (n: number) => string; color: string;
}) {
  return (
    <section className="half">
      <h2>{title}</h2>
      <p>{sub}</p>
      <p className="hero">{signed(r.units)} <small>units</small></p>
      {r.bets ? <>
        <p className="facts">
          <b>{r.won}–{r.lost}</b>{r.tied > 0 && ` (${r.tied} tied)`} · won <b>{pct(r.rate, 1)}</b>, give or take {(100 * r.error).toFixed(1)}
          {" "}· return <b>{signed(100 * r.ret)}%</b>
        </p>
        <ProfitChart path={r.path} days={days} range={range} label={title} color={color} />
      </> : <p className="empty">No finished bets here yet.</p>}
    </section>
  );
}

type Source = "live" | "opening" | "last";
export function Profit() {
  const live = useData<LiveRow[]>("live");
  const test = useData<Backtest>("backtest");
  const { data: meta } = useData<Meta>("meta");
  const [picked, setSource] = useState<Source>();
  const [wanted, setSeason] = useState<string>();
  const [least, setLeast] = useState(52.4);
  const liveRows = live.data?.filter((r) => r.chance !== null);
  // Until live games have finished, open on the past-season test so there is something to see.
  const source = picked ?? (liveRows?.length ? "live" : "opening");
  const seasons = Object.keys((source !== "live" && test.data?.[source]) || {}).sort().reverse();
  const season = wanted && seasons.includes(wanted) ? wanted : seasons[0];
  const { rows, start } = useMemo((): { rows: Settled[]; start: string } => {
    if (source === "live") {
      const first = liveRows?.[0]?.date ?? "";
      return { start: first, rows: (liveRows ?? []).map((r) => ({ day: daysBetween(first, r.date), chance: r.chance!, won: r.won })) };
    }
    const s = test.data?.[source][season];
    return { start: s?.start ?? "", rows: (s?.bets ?? []).map(([day, chance, won]) => ({ day, chance: chance / 1e8, won })) };
  }, [source, season, live.data, test.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const all = useMemo(() => profit(rows), [rows]);
  const sure = useMemo(() => profit(rows, threshold(least)), [rows, least]);
  if (test.error || live.error) return <Failed what="the profit records" />;
  if (!test.data || !live.data) return <Loading />;
  const values = [0, ...all.path.map((p) => p.units), ...sure.path.map((p) => p.units)];
  const range: [number, number] = [Math.min(...values), Math.max(...values)];
  const days = (n: number) => dayName(addDays(start, n)).replace(/^\w+, /, "");
  const picks = live.data.filter((r) => r.pick).reverse();
  return (
    <>
      <h1>What 1 unit on each spread would have made</h1>
      <p className="lead">At −110, a win pays 0.91 units and a loss costs 1. You need to win 52.4% to break even.</p>
      <div className="tools">
        <Choice label="Which record" value={source} onChange={setSource}
          options={[["live", "Live"], ["opening", "Past, opening line"], ["last", "Past, last line"]]} />
        {source !== "live" && <Choice label="Season" value={season} options={seasons.map((s) => [s, seasonName(s)])} onChange={setSeason} />}
      </div>
      <p className="notice">{source === "live"
        ? <><b>Live record.</b> Only predictions saved before tip-off, at the line saved with them. Suggestions count at the line they were suggested at.</>
        : <><b>A past-season test, not live results.</b> The model only used what was known before each game, but {source === "opening"
          ? "opening lines move fast, so you may not have got these prices."
          : "these are the last lines recorded, which are the hardest to beat."}{" "}
          Older seasons may include some hindsight from data downloaded later. Neutral-site games are left out of 2025–26, because some of their spreads were saved backwards.</>}</p>
      <label className="slider" htmlFor="least">
        <span>Confident picks: at least <b>{least.toFixed(1)}%</b> likely to cover</span>
        <input id="least" type="range" min={50} max={60} step={0.2} value={least} onChange={(e) => setLeast(Number(e.target.value))} />
        <span className="ends"><span>50%: every game</span><span>60%: only the surest</span></span>
      </label>
      <p className="note">Moving the slider until a past season looks best will mislead you. Suggestions always use 52.4%.</p>
      <div className="halves">
        <Half title="Every game" sub="The model's side of every spread" r={all} range={range} days={days} color="var(--two)" />
        <Half title="Confident picks" sub={`Only sides ${least.toFixed(1)}% or more likely to cover`} r={sure} range={range} days={days} color="var(--one)" />
      </div>
      {source !== "live" && (
        <details>
          <summary>All seasons as a table</summary>
          <Table head={["Season", "Every game", "Return", "Confident", "Return", "Bets"].map((h, i) => (i === 4 ? "Return " : h))}
            rows={seasons.map((s) => {
              const r = test.data![source][s].bets.map(([day, c, won]) => ({ day, chance: c / 1e8, won }));
              const a = profit(r), b = profit(r, threshold(least));
              return [seasonName(s), signed(a.units), `${signed(100 * a.ret)}%`, signed(b.units), `${signed(100 * b.ret)}%`, b.bets];
            })} />
        </details>
      )}
      <OpeningTest />
      <h2>Every live suggestion</h2>
      {picks.length ? (
        <Table head={["Suggestion", "Game", "Date", "Chance", "Result"]} rows={picks.map((r) => [
          `${r.pick!.side} ${spread(r.pick!.spread)}`, `${r.away} at ${r.home}`, dayName(r.date), pct(r.pick!.chance, 1),
          r.won === null ? "Tied" : r.won ? "✓ Won" : "✗ Lost"])} />
      ) : <p>None has finished yet. The live record began {meta?.last_prediction ? "on December 30, 2026" : "with the first prediction"}.</p>}
    </>
  );
}

/** The paper test of betting when lines open. Its rules were fixed before the first game that counts. */
function OpeningTest() {
  const { data } = useData<Openers>("openers");
  if (!data) return null;
  const line = (b: Openers["first_price"]) => b && b.won + b.lost > 0
    ? `${b.won}–${b.lost}, ${signed(b.units)} units, ${pct(b.win_rate!, 1)} right (give or take ${(100 * b.error!).toFixed(0)})` : "None finished yet";
  return (
    <>
      <h2>Paper test: betting when lines open</h2>
      <p><b>{data.verdict}</b></p>
      <p>
        Past tests only made money at opening lines, which move fast. From {dayName(data.start)} this records a pick the first time a spread appears,
        then checks whether that price was still there. No real money, and no conclusion before {data.enough} finished picks.
      </p>
      {data.picks > 0 && (
        <dl>
          <div><dt>At the first spread seen</dt><dd>{line(data.first_price)}</dd></div>
          <div><dt>At the spread one check later</dt><dd>{line(data.one_look_later)}</dd></div>
          {data.still_there != null && <div><dt>Spread still as good one check later</dt><dd>{pct(data.still_there)}</dd></div>}
          {data.points_gained != null && <div><dt>First spread against the last one seen</dt><dd>{signed(data.points_gained)} points</dd></div>}
        </dl>
      )}
      {data.waiting.length > 0 && (
        <Table head={["Paper pick", "Game", "Opened", "Seen", "Now"]} rows={data.waiting.map((w) => [
          w.side, `${w.away} at ${w.home}, ${dayName(w.date)}`, w.opener === null ? "–" : spread(w.opener), spread(w.spread),
          w.last_spread === null ? "–" : spread(w.last_spread)])} />
      )}
    </>
  );
}
