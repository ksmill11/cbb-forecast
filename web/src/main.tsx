import "@fontsource/barlow/400.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { useData, type Meta } from "./data";
import { dayName, stamp } from "./math";
import { GamePage, Games } from "./pages/Games";
import { How } from "./pages/How";
import { Players } from "./pages/Players";
import { Profit } from "./pages/Profit";
import { Ratings } from "./pages/Ratings";
import { Report } from "./pages/Report";
import "./style.css";

const TABS = [["", "Games"], ["profit", "Profit"], ["players", "Players"], ["ratings", "Ratings"], ["report", "Report card"], ["how", "How it works"]];
const route = () => location.hash.replace(/^#\/?/, "").split("/");

function App() {
  const [path, setPath] = useState(route);
  const { data: meta } = useData<Meta>("meta");
  useEffect(() => {
    const go = () => { setPath(route()); scrollTo(0, 0); };
    addEventListener("hashchange", go);
    return () => removeEventListener("hashchange", go);
  }, []);
  const [page, id] = path;
  const tab = page === "game" ? "" : page;
  useEffect(() => {
    document.title = `${TABS.find(([key]) => key === tab)?.[1] ?? "Games"} · CBB Forecast`;
  }, [tab]);
  const hours = meta ? (Date.now() - Date.parse(meta.updated)) / 36e5 : 0;
  const oldPicks = meta?.last_prediction ? (Date.now() - Date.parse(meta.last_prediction)) / 36e5 : 0;
  const soon = meta?.next_game && Date.parse(meta.next_game) - Date.now() < 7 * 864e5;
  return (
    <>
      <header>
        <div className="wrap">
          <a className="brand" href="#/">CBB Forecast</a>
          <nav aria-label="Pages">
            {TABS.map(([key, name]) => (
              <a key={key} href={`#/${key}`} aria-current={key === tab ? "page" : undefined}>{name}</a>
            ))}
          </nav>
        </div>
      </header>
      <main className="wrap">
        {meta && soon && hours > 26 && (
          <p className="notice" role="status">
            <b>Out of date.</b> The last update was {stamp(meta.updated)}. An automatic run probably failed,
            so games and lines may have changed.
          </p>
        )}
        {meta?.last_prediction && soon && hours <= 26 && oldPicks > 14 && (
          <p className="notice" role="status">
            <b>Predictions are from {stamp(meta.last_prediction)}.</b> Newer ones have not been made, so they may miss recent results and injuries.
          </p>
        )}
        {page === "game" ? <GamePage id={Number(id)} />
          : page === "profit" ? <Profit />
          : page === "players" ? <Players />
          : page === "ratings" ? <Ratings />
          : page === "report" ? <Report />
          : page === "how" ? <How /> : <Games />}
      </main>
      <footer className="wrap">
        <p>{meta ? `Last updated ${stamp(meta.updated)}. Results through ${dayName(meta.results_through)}.` : "Last updated: unknown."}</p>
        <p>
          Forecasts are estimates, and no profit is promised. If betting stops being fun, call or text
          1-800-GAMBLER in the US. Data: SportsDataverse, CollegeBasketballData, Bart Torvik, GeoNames.
        </p>
      </footer>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
