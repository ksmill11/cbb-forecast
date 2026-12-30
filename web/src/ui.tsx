import type { ReactNode } from "react";
import { confidence, pct } from "./math";

export const Loading = () => <p className="empty" role="status">Loading…</p>;
export const Failed = ({ what }: { what: string }) => (
  <p className="empty" role="alert">Could not load {what}. Check your connection and refresh the page.</p>
);

/** Runs from 50% (a coin flip) to 100%, because the favorite can never be below 50%. */
export function Meter({ chance, name }: { chance: number; name: string }) {
  return (
    <div className="meter">
      <div className="track" role="meter" aria-valuemin={50} aria-valuemax={100}
        aria-valuenow={Math.round(chance * 100)} aria-label={`Confidence that ${name} wins`}>
        <i style={{ width: `${Math.max(2, (chance - 0.5) * 200)}%` }} />
      </div>
      <span><b>{pct(chance)}</b> {name} wins · {confidence(chance)}</span>
    </div>
  );
}

export function Choice<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: [T, string][]; onChange: (v: T) => void;
}) {
  return (
    <div className="choice" role="group" aria-label={label}>
      {options.map(([key, name]) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}>{name}</button>
      ))}
    </div>
  );
}

export function Table({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="scroll">
      <table>
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i}>{r.map((c, j) => (j ? <td key={j}>{c}</td> : <th key={j} scope="row">{c}</th>))}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}
