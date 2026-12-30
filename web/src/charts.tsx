import { useEffect, useRef, useState } from "react";
import { signed, type Point } from "./math";

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, set] = useState(0);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => set(e.contentRect.width));
    if (ref.current) watch.observe(ref.current);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}

function ticks(low: number, high: number) {
  const rough = (high - low) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough)!;
  const out = [];
  for (let t = Math.ceil(low / step) * step; t <= high + 1e-9; t += step) out.push(Math.round(t * 100) / 100);
  return out;
}

/** Running profit. `range` is shared so that charts side by side can be compared. */
export function ProfitChart({ path, days, range, label, color }: {
  path: Point[]; days: (n: number) => string; range: [number, number]; label: string; color: string;
}) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const H = 220, L = 44, R = 12, T = 12, B = 26;
  const last = path[path.length - 1];
  const pad = Math.max(2, (range[1] - range[0]) * 0.08);
  const low = range[0] - pad, high = range[1] + pad;
  const end = Math.max(1, last?.day ?? 1);
  const x = (d: number) => L + ((width - L - R) * d) / end;
  const y = (u: number) => T + ((H - T - B) * (high - u)) / (high - low);
  const point = at === null ? null : path[at];
  const move = (clientX: number, box: DOMRect) => {
    const day = ((clientX - box.left - L) / (width - L - R)) * end;
    let best = 0;
    path.forEach((p, i) => { if (Math.abs(p.day - day) < Math.abs(path[best].day - day)) best = i; });
    setAt(best);
  };
  return (
    <div className="chart" ref={ref}>
      {width > 0 && last && (
        <svg width={width} height={H} role="img" tabIndex={0}
          aria-label={`${label}: ends at ${signed(last.units)} units`}
          onPointerMove={(e) => move(e.clientX, e.currentTarget.getBoundingClientRect())}
          onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
          onKeyDown={(e) => {
            const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
            if (step) { e.preventDefault(); setAt((i) => Math.max(0, Math.min(path.length - 1, (i ?? path.length - 1) + step))); }
          }}>
          {ticks(low, high).map((t) => (
            <g key={t}>
              <line x1={L} x2={width - R} y1={y(t)} y2={y(t)} className={t === 0 ? "zero" : "grid"} />
              <text x={L - 8} y={y(t) + 4} textAnchor="end">{signed(t, 0)}</text>
            </g>
          ))}
          <text x={L} y={H - 6}>{days(0)}</text>
          <text x={width - R} y={H - 6} textAnchor="end">{days(end)}</text>
          <path d={`M${x(0)},${y(0)}` + path.map((p) => `L${x(p.day)},${y(p.units)}`).join("")}
            fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />
          {point && <line x1={x(point.day)} x2={x(point.day)} y1={T} y2={H - B} className="cross" />}
          <circle cx={x((point ?? last).day)} cy={y((point ?? last).units)} r={5} fill={color} className="dot" />
        </svg>
      )}
      {point && (
        <div className="tip" style={{ left: Math.min(Math.max(x(point.day), 70), width - 70) }}>
          <b>{signed(point.units)} units</b> {days(point.day)}
        </div>
      )}
    </div>
  );
}

/** The forecast spread of final margins, from the away side winning big to the home side. */
export function MarginCurve({ margin, sd, line, home, away }: {
  margin: number; sd: number; line: number | null; home: string; away: string;
}) {
  const [ref, width] = useWidth();
  const H = 190, T = 40, B = 44;
  const reach = Math.max(28, Math.abs(margin) + 2.2 * sd);
  const x = (m: number) => ((m + reach) / (2 * reach)) * width;
  const y = (m: number) => H - B - (H - B - T) * Math.exp(-0.5 * ((m - margin) / sd) ** 2);
  const area = (from: number, to: number) => {
    const steps = Array.from({ length: 61 }, (_, i) => from + ((to - from) * i) / 60);
    return `M${x(from)},${H - B}` + steps.map((m) => `L${x(m)},${y(m)}`).join("") + `L${x(to)},${H - B}Z`;
  };
  const side = (m: number) => (Math.abs(m) < 0.05 ? "Even" : `${m > 0 ? home : away} by ${Math.abs(m).toFixed(1)}`);
  const anchor = (m: number) => (x(m) > width * 0.7 ? "end" : x(m) < width * 0.3 ? "start" : "middle");
  return (
    <div className="chart" ref={ref}>
      {width > 0 && (
        <svg width={width} height={H} role="img"
          aria-label={`Model: ${side(margin)}.${line === null ? "" : ` Betting line: ${side(line)}.`}`}>
          <path d={area(-reach, 0)} fill="var(--two)" opacity={0.85} />
          <path d={area(0, reach)} fill="var(--one)" opacity={0.85} />
          <line x1={x(0)} x2={x(0)} y1={T} y2={H - B} className="zero" />
          <line x1={x(margin)} x2={x(margin)} y1={T - 18} y2={H - B} className="mark" />
          <text x={x(margin)} y={T - 24} textAnchor={anchor(margin)} className="strong">Model: {side(margin)}</text>
          {line !== null && <>
            <line x1={x(line)} x2={x(line)} y1={T} y2={H - B + 8} className="mark dashed" />
            <text x={x(line)} y={H - B + 22} textAnchor={anchor(line)}>Line: {side(line)}</text>
          </>}
          <text x={0} y={H - 4}>← {away} wins</text>
          <text x={width} y={H - 4} textAnchor="end">{home} wins →</text>
        </svg>
      )}
    </div>
  );
}
