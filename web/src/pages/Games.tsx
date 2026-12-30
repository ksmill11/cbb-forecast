import { useState } from "react";
import { MarginCurve } from "../charts";
import { useData, type Game, type Meta } from "../data";
import { addDays, clock, dayName, easternToday, favourite, pct, signed, spread, stamp } from "../math";
import { Choice, Failed, Loading, Meter } from "../ui";
import { KalshiCheck } from "./Kalshi";
import { GamePlayers } from "./Players";

const REASONS: Record<string, string> = {
  ratings: "Overall team strength", torvik: "Torvik's ratings", four_factors: "Shooting, turnovers, rebounds, free throws",
  form: "Recent form", luck: "Recent shooting luck evening out", schedule: "Travel and rest", home_court: "Home court for this team",
  absences: "Missing players",
};
const lineText = (g: Game) => {
  if (!g.line) return "No line yet";
  if (g.line.margin === 0) return "Line: even";
  const home = g.line.margin > 0;
  return `Line: ${home ? g.home : g.away} ${spread(-Math.abs(g.line.margin))}`;
};

/** How the suggested side did at the spread it was suggested at. */
function outcome(g: Game) {
  if (!g.final || !g.suggestion) return "";
  const lead = (g.final[0] - g.final[1]) * (g.suggestion.home_side ? 1 : -1) + g.suggestion.spread;
  return lead > 0 ? " ✓ Won" : lead < 0 ? " ✗ Lost" : " Tied";
}

/** An unfinished game's suggestion that the newest numbers no longer support. It still counts in the live record. */
const withdrawn = (g: Game) => g.suggestion !== null && !g.final && !g.still_suggested;

/** What to show: the newest line and chance before the game, the recorded ones once it is over. */
function shownPick(g: Game) {
  const s = g.suggestion!;
  if (g.final || !g.still_suggested || !g.line || g.cover_chance === null) return s;
  return { ...s, spread: s.home_side ? -g.line.margin : g.line.margin, chance: g.cover_chance };
}

function Card({ g }: { g: Game }) {
  const best = favourite(g);
  const started = g.status !== "scheduled" || (g.tip_utc !== null && Date.parse(g.tip_utc) < Date.now());
  const side = (name: string, score: number, final: number | undefined, ahead: boolean) => (
    <div className={ahead ? "team ahead" : "team"}>
      <span>{name}</span><b>{score.toFixed(0)}</b>{g.final && <em>{final}</em>}
    </div>
  );
  return (
    <a className="card" href={`#/game/${g.game_id}`}>
      <div className="when">
        <span>{g.final ? "Final" : started ? "Started" : g.tip_utc ? clock(g.tip_utc) : "Time not set"}{g.neutral && " · Neutral site"}</span>
        <span>{g.final ? "Predicted / Final" : "Predicted score"}</span>
      </div>
      {side(g.away, g.away_score, g.final?.[1], !best.home)}
      {side(g.home, g.home_score, g.final?.[0], best.home)}
      <Meter chance={best.chance} name={best.name} />
      <div className="when">
        <span>{lineText(g)}</span>
        {g.margin_gap !== null && <span>Model differs by {Math.abs(g.margin_gap).toFixed(1)}</span>}
      </div>
      {g.suggestion && (
        <p className={withdrawn(g) ? "pick gone" : "pick"}><b>{g.suggestion.side} {spread(shownPick(g).spread)}</b>
          <span>{withdrawn(g) ? "Withdrawn" : <>{pct(shownPick(g).chance, 1)} to cover{outcome(g)}</>}</span></p>
      )}
    </a>
  );
}

type Sort = "time" | "confidence" | "cover";
export function Games() {
  const { data: games, error } = useData<Game[]>("games");
  const { data: meta } = useData<Meta>("meta");
  const today = easternToday();
  const [chosen, setDay] = useState<string>();
  const [sort, setSort] = useState<Sort>("time");
  const [only, setOnly] = useState(false);
  const [text, setText] = useState("");
  if (error) return <Failed what="the games" />;
  if (!games) return <Loading />;
  const dates = [...new Set(games.map((g) => g.date))].sort();
  if (!dates.length) {
    return (
      <>
        <h1>No games to predict right now</h1>
        <p className="lead">{meta?.next_game
          ? `The next scheduled game is ${dayName(meta.next_game, true)}. Predictions appear the day before.`
          : "It is the off-season. Predictions return in November."}</p>
      </>
    );
  }
  const day = chosen && dates.includes(chosen) ? chosen : dates.find((d) => d >= today) ?? dates[dates.length - 1];
  const name = (d: string) => d === today ? "Today" : d === addDays(today, 1) ? "Tomorrow" : d === addDays(today, -1) ? "Yesterday" : dayName(d);
  const that = games.filter((g) => g.date === day);
  const picks = that.filter((g) => g.suggestion && !withdrawn(g)).sort((a, b) => shownPick(b).chance - shownPick(a).chance);
  const find = text.trim().toLowerCase();
  const shown = that.filter((g) => (!only || (g.suggestion && !withdrawn(g))) && `${g.home} ${g.away}`.toLowerCase().includes(find));
  if (sort === "confidence") shown.sort((a, b) => favourite(b).chance - favourite(a).chance);
  if (sort === "cover") shown.sort((a, b) => (b.cover_chance ?? 0) - (a.cover_chance ?? 0));
  const gone = that.filter(withdrawn).length;
  const lines = that.filter((g) => g.line).length;
  return (
    <>
      <div className="title">
        <h1>{name(day)}: {that.length} {that.length === 1 ? "game" : "games"}, {picks.length} spread {picks.length === 1 ? "suggestion" : "suggestions"}</h1>
        <Choice label="Day" value={day} options={dates.map((d) => [d, name(d)])} onChange={setDay} />
      </div>
      {picks.length > 0 ? (
        <section className="picks">
          <h2>Suggested spreads</h2>
          <ol>
            {picks.map((g) => {
              const s = shownPick(g);
              const m = g.margin * (s.home_side ? 1 : -1);
              return (
                <li key={g.game_id}><a href={`#/game/${g.game_id}`}>
                  <b>{s.side} {spread(s.spread)}</b>
                  <span>{s.home_side ? g.away : g.home} · model has them {m >= 0 ? "winning" : "losing"} by {Math.abs(m).toFixed(1)}{outcome(g)}</span>
                  <strong>{pct(s.chance, 1)}</strong>
                </a></li>
              );
            })}
          </ol>
          <p className="note">
            The percentage is the estimated chance to cover. Break-even at −110 is 52.4%. This is not a proven
            edge: see <a href="#/profit">the profit page</a>. Check injury news first, and compare the spread you can get.
          </p>
        </section>
      ) : (
        <p className="note">{lines < that.length / 2
          ? `Only ${lines} of these ${that.length} games have a betting line so far. Suggestions appear as lines are posted.`
          : "No spread is far enough from the model to suggest."}</p>
      )}
      {gone > 0 && <p className="notice"><b>{gone} earlier {gone === 1 ? "suggestion was" : "suggestions were"} withdrawn.</b> On the newest numbers they no longer
        look worth betting. They still count in the live record.</p>}
      <div className="tools">
        <input id="find" type="search" placeholder="Find a team" aria-label="Find a team" value={text} onChange={(e) => setText(e.target.value)} />
        <Choice label="Sort games" value={sort} onChange={setSort}
          options={[["time", "By time"], ["confidence", "Surest winner"], ["cover", "Best chance to cover"]]} />
        <label className="check"><input id="only" type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Suggestions only</label>
      </div>
      {shown.length ? <div className="cards">{shown.map((g) => <Card key={g.game_id} g={g} />)}</div>
        : <p className="empty">No games match.</p>}
    </>
  );
}

export function GamePage({ id }: { id: number }) {
  const { data: games, error } = useData<Game[]>("games");
  if (error) return <Failed what="this game" />;
  if (!games) return <Loading />;
  const g = games.find((x) => x.game_id === id);
  if (!g) return <><h1>Game not found</h1><p className="lead">Only upcoming and recent games are kept here. <a href="#/">See the games</a>.</p></>;
  const best = favourite(g);
  const s = g.suggestion && shownPick(g);
  const reasons = g.reasons.filter((r) => Math.abs(r.points) >= 0.05);
  const most = Math.max(...reasons.map((r) => Math.abs(r.points)), 1);
  return (
    <>
      <a className="back" href="#/">← All games</a>
      <h1>{g.away} {g.neutral ? "vs" : "at"} {g.home}</h1>
      <p className="lead">{dayName(g.date, true)}{g.tip_utc && `, ${clock(g.tip_utc)}`}{g.neutral && ", neutral site"}</p>
      <div className="score">
        <div><span>{g.away}</span><b>{g.away_score.toFixed(0)}</b></div>
        <div><span>{g.home}</span><b>{g.home_score.toFixed(0)}</b></div>
        {g.final && <p>Final score: {g.away} {g.final[1]}, {g.home} {g.final[0]}</p>}
      </div>
      <Meter chance={best.chance} name={best.name} />
      {s && (withdrawn(g)
        ? <p className="notice"><b>Withdrawn: {s.side} {spread(s.spread)}.</b> It was suggested earlier, but no longer looks worth betting on the newest numbers.</p>
        : <p className="pick big"><b>{s.side} {spread(s.spread)}</b><span>Suggested: {pct(s.chance, 1)} chance to cover{outcome(g)}</span></p>)}
      <h2>Where the final margin could land</h2>
      <MarginCurve margin={g.margin} sd={g.sd_margin} line={g.line?.margin ?? null} home={g.home} away={g.away} />
      <p>
        Eight times in ten, the margin should land between {side(g, g.margin_range[0])} and {side(g, g.margin_range[1])},
        and the total between {g.total_range[0]} and {g.total_range[1]} points.
      </p>
      <h2>Against the betting line</h2>
      {g.line ? (
        <dl>
          <div><dt>Spread, home side</dt><dd>{spread(-g.line.margin)}</dd></div>
          <div><dt>Model's margin, home side</dt><dd>{signed(g.margin)}</dd></div>
          <div><dt>Opening spread</dt><dd>{g.line.open_margin === null ? "Unknown" : spread(-g.line.open_margin)}</dd></div>
          <div><dt>Total: line / model</dt><dd>{g.line.total ?? "None"} / {g.total.toFixed(1)}</dd></div>
        </dl>
      ) : <p>No line had been posted when this was saved.</p>}
      <p className="note">Predicted {stamp(g.logged_at)}{g.line && `, with the line as of ${stamp(g.line.seen_at)}, from ${g.line.books} sportsbook${g.line.books > 1 ? "s" : ""}`}. The line never changes the predicted score.</p>
      <KalshiCheck g={g} />
      <GamePlayers id={g.game_id} />
      <h2>What moves the prediction</h2>
      <p>Points each part adds toward one team, compared with an average matchup.</p>
      <ul className="reasons">
        {reasons.map((r) => (
          <li key={r.group}>
            <span>{REASONS[r.group] ?? r.group}</span>
            <i><s className={r.points > 0 ? "home" : "away"} style={{ width: `${(50 * Math.abs(r.points)) / most}%` }} /></i>
            <b>{r.points > 0 ? g.home : g.away} {signed(Math.abs(r.points))}</b>
          </li>
        ))}
      </ul>
    </>
  );
}
const side = (g: Game, m: number) => (m === 0 ? "a tie" : `${m > 0 ? g.home : g.away} by ${Math.abs(m)}`);
