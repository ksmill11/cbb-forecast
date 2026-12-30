import { useData, type LiveRow, type Report as Saved } from "../data";
import { pct } from "../math";
import { Failed, Loading, Table } from "../ui";

export function Report() {
  const { data, error } = useData<Saved>("report");
  const live = useData<LiveRow[]>("live").data;
  if (error) return <Failed what="the report card" />;
  if (!data) return <Loading />;
  const model = data.games_with_a_line["The model"], line = data.games_with_a_line["Closing line"];
  const right = live?.filter((r) => r.home_win > 0.5 === r.home_won).length ?? 0;
  const show = (n: number | null, d: number) => (n === null ? "–" : n.toFixed(d));
  return (
    <>
      <h1>The model misses the final margin by {model.margin_error!.toFixed(1)} points on average</h1>
      <p className="lead">
        The last betting line missed by {line.margin_error!.toFixed(1)} on the same {model.games!.toLocaleString("en-US")} games.
        This was a one-time test on 2025–⁠26, a season kept locked until every choice was final.
      </p>
      <h2>Live predictions</h2>
      {live?.length ? (
        <div className="stats">
          <div><b>{live.length}</b>finished games</div>
          <div><b>{pct(right / live.length, 1)}</b>winners picked</div>
          <div><b>{(live.reduce((t, r) => t + r.miss, 0) / live.length).toFixed(1)}</b>points missed on the margin</div>
        </div>
      ) : <p>No live prediction has finished yet. Everything below is a test on a past season.</p>}
      <h2>Compared with simpler methods, 2025–⁠26</h2>
      <Table head={["Method", "Margin miss", "Total miss", "Winners"]} rows={Object.entries(data.games_with_a_line).map(([name, s]) => [
        name === "Closing line" ? "Last recorded betting line" : name, show(s.margin_error, 2), show(s.total_error, 2), `${show(s["picked_winner_%"], 1)}%`])} />
      <p className="note">
        Smaller misses are better. On totals the line is clearly better than the model, so totals are never suggested. Past rosters and
        Torvik ratings were downloaded later and may carry some hindsight.
      </p>
      <h2>Can you trust the confidence meter?</h2>
      <p>When the model gave a team this chance in 2025–⁠26, this is how often it won.</p>
      <ul className="trust">
        {Object.entries(data.calibration).map(([name, c]) => (
          <li key={name}>
            <span>Said {pct(c.said)}</span>
            <i><s style={{ width: pct(c.happened, 1) }} /><u style={{ left: pct(c.said, 1) }} /></i>
            <b>Won {pct(c.happened)}</b><small>{c.games.toLocaleString("en-US")} games</small>
          </li>
        ))}
      </ul>
      <p className="note">The bar is what happened. The upright mark is what the model said.</p>
    </>
  );
}
