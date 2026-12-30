import { useState } from "react";
import { useData, type Rating } from "../data";
import { signed } from "../math";
import { Failed, Loading, Table } from "../ui";

type Key = "overall" | "offense" | "defense" | "pace";
export function Ratings() {
  const { data, error } = useData<Rating[]>("ratings");
  const [text, setText] = useState("");
  const [league, setLeague] = useState("");
  const [key, setKey] = useState<Key>("overall");
  const [all, setAll] = useState(false);
  if (error) return <Failed what="the ratings" />;
  if (!data) return <Loading />;
  const rows = data.filter((r) => (!league || r.conference === league) && r.team.toLowerCase().includes(text.trim().toLowerCase()))
    .sort((a, b) => b[key] - a[key]);
  const shown = all ? rows : rows.slice(0, 50);
  return (
    <>
      <h1>{data[0].team} ranks first of {data.length} teams</h1>
      <p className="lead">
        Points better than an average team per 100 possessions, adjusted for opponents. Higher is better everywhere,
        including defense. Pace is possessions per game above average. These are the model's own ratings.
      </p>
      <div className="tools">
        <input id="team" type="search" placeholder="Find a team" aria-label="Find a team" value={text} onChange={(e) => setText(e.target.value)} />
        <select id="league" aria-label="Conference" value={league} onChange={(e) => setLeague(e.target.value)}>
          <option value="">All conferences</option>
          {[...new Set(data.map((r) => r.conference))].sort().map((c) => <option key={c}>{c}</option>)}
        </select>
        <select id="sort" aria-label="Sort by" value={key} onChange={(e) => setKey(e.target.value as Key)}>
          <option value="overall">Best overall</option><option value="offense">Best offense</option>
          <option value="defense">Best defense</option><option value="pace">Fastest pace</option>
        </select>
      </div>
      {rows.length ? <Table head={["Team", "Overall", "Offense", "Defense", "Pace"]} rows={shown.map((r) => [
        <><span className="rank">{r.rank}</span>{r.team}<small>{r.conference}</small></>,
        signed(r.overall), signed(r.offense), signed(r.defense), signed(r.pace)])} /> : <p className="empty">No teams match.</p>}
      {!all && rows.length > 50 && <button type="button" onClick={() => setAll(true)}>Show all {rows.length} teams</button>}
    </>
  );
}
