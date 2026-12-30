import { useState } from "react";
import { useData, type PlayerLine, type Stat } from "../data";
import { dayName, easternToday } from "../math";
import { Failed, Loading, Table } from "../ui";

const STATS: [Stat, string, string][] = [["min", "Minutes", "Min"], ["pts", "Points", "Pts"], ["reb", "Rebounds", "Reb"],
  ["ast", "Assists", "Ast"], ["fg3m", "Threes made", "3s"]];

/** The projection, the 80% range below it, and the real result once the game is over. */
function Cell({ p, stat }: { p: PlayerLine; stat: Stat }) {
  const [mean, low, high] = p.stats[stat];
  return (
    <span className="line"><b>{mean.toFixed(1)}</b><small>{low}–{high}</small>
      {p.real && <em>Had {p.real[stat]}</em>}</span>
  );
}

const Name = ({ p, game }: { p: PlayerLine; game: boolean }) => (
  <>{p.name}{game && <small><a href={`#/game/${p.game_id}`}>{p.team} vs {p.opponent}</a></small>}
    {p.play < 0.5 && !p.real && <small className="doubt">May not play</small>}</>
);
const head = (first: string) => [first, ...STATS.map(([, , short]) => short)];
const row = (p: PlayerLine, game: boolean) => [<Name p={p} game={game} />, ...STATS.map(([s]) => <Cell key={s} p={p} stat={s} />)];

/** Both teams' stat lines, for the game page. */
export function GamePlayers({ id }: { id: number }) {
  const { data } = useData<PlayerLine[]>("players");
  const here = data?.filter((p) => p.game_id === id) ?? [];
  if (!here.length) return <><h2>Player stat lines</h2><p>These are posted on the day of the game.</p></>;
  return (
    <>
      <h2>Player stat lines</h2>
      <p className="note">What to expect if the player plays. The small numbers are the range that should hold about 8 times in 10.</p>
      {[false, true].map((home) => {
        const side = here.filter((p) => p.home_side === home);
        return side.length > 0 && <div className="lines" key={String(home)}><Table head={head(side[0].team)} rows={side.map((p) => row(p, false))} /></div>;
      })}
    </>
  );
}

export function Players() {
  const { data, error } = useData<PlayerLine[]>("players");
  const [text, setText] = useState("");
  const [sort, setSort] = useState<Stat>("pts");
  const [most, setMost] = useState(40);
  if (error) return <Failed what="the players" />;
  if (!data) return <Loading />;
  const dates = [...new Set(data.map((p) => p.date))].sort();
  if (!dates.length) return <><h1>No player stat lines yet</h1><p className="lead">They are posted on game days, once each player has appeared this season.</p></>;
  const day = dates.find((d) => d >= easternToday()) ?? dates[dates.length - 1];
  const find = text.trim().toLowerCase();
  const rows = data.filter((p) => p.date === day && (find ? `${p.name} ${p.team}`.toLowerCase().includes(find) : p.play >= 0.5))
    .sort((a, b) => b.stats[sort][0] - a.stats[sort][0]);
  const alone = find && rows.length > 0 && rows.length <= 3 ? rows : [];
  const label = STATS.find(([s]) => s === sort)![1].toLowerCase();
  return (
    <>
      <h1>Player stat lines, {dayName(day, true)}</h1>
      <p className="lead">What to expect if the player plays, with the range that should hold about 8 times in 10.</p>
      <div className="tools">
        <input id="player" type="search" placeholder="Player or team" aria-label="Find a player or team" value={text} onChange={(e) => setText(e.target.value)} />
        <select id="stat" aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value as Stat)}>
          {STATS.map(([s, name]) => <option key={s} value={s}>Most {name.toLowerCase()}</option>)}
        </select>
      </div>
      {rows.length ? <div className="lines"><Table head={head(`Most ${label}`)} rows={rows.slice(0, most).map((p) => row(p, true))} /></div>
        : <p className="empty">No players match.</p>}
      {rows.length > most && <button type="button" onClick={() => setMost(most + 100)}>Show more</button>}
      {alone.map((p) => (
        <section key={p.player_id}>
          <h2>{p.name}: projection and averages</h2>
          <Table head={["Stat", "Projected", "Season", "Last 5"]} rows={STATS.map(([s, name]) => [
            name, p.stats[s][0].toFixed(1), p.average[s]?.[0].toFixed(1) ?? "–", p.average[s]?.[1].toFixed(1) ?? "–"])} />
        </section>
      ))}
      <p className="note">
        The model reads injury reports from only three conferences. A player marked “may not play” has missed recent games. Check the news before relying on any line.
      </p>
    </>
  );
}
