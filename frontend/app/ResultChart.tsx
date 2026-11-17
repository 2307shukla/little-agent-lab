"use client";

import { useEffect, useRef, useState } from "react";

type Point = { label: string; value: number };
type Props = { columns?: string[]; data: unknown };

const MONTHS = /^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(\s+\d{2,4})?$/i;
const DATE_LIKE = /^(\d{4}(-\d{1,2}(-\d{1,2})?)?|\d{4}-q[1-4]|q[1-4][\s-]\d{4})(t[\d:.]+z?)?$/i;
const MIN_POINTS = 2;
const MAX_POINTS = 30;

/** A label column and one number column (e.g. revenue by region), else null: those get only the table. */
export function chartPoints(columns: string[] | undefined, data: unknown): Point[] | null {
  if (!Array.isArray(data) || (columns && columns.length !== 2)) return null;
  if (data.length < MIN_POINTS || data.length > MAX_POINTS) return null;
  const points: Point[] = [];
  for (const row of data) {
    if (!Array.isArray(row) || row.length !== 2 || typeof row[1] !== "number" || !Number.isFinite(row[1])) return null;
    points.push({ label: String(row[0] ?? ""), value: row[1] });
  }
  return points;
}

const isTimeline = (points: Point[]) =>
  points.every((p) => DATE_LIKE.test(p.label.trim()) || MONTHS.test(p.label.trim()));

const MONTH_NAMES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** Sortable number for a date-like label; pandas often returns month names in alphabetical order. */
function timeKey(label: string): number {
  const text = label.trim().toLowerCase();
  const year = Number(text.match(/\d{4}/)?.[0] ?? 0);
  const quarter = text.match(/q([1-4])/);
  if (quarter) return year * 10000 + Number(quarter[1]) * 300;
  const month = MONTH_NAMES.indexOf(text.slice(0, 3));
  if (month >= 0 && /^[a-z]/.test(text)) return year * 10000 + (month + 1) * 100;
  const [, m, d] = text.match(/^\d{4}-(\d{1,2})(?:-(\d{1,2}))?/) ?? [];
  return year * 10000 + Number(m ?? 0) * 100 + Number(d ?? 0);
}

const full = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const shortDate = (label: string) => label.replace(/T00:00:00(\.000)?Z?$/i, "");

function niceTicks(min: number, max: number, count = 4): number[] {
  if (min === max) { min = min === 0 ? 0 : min * 0.9; max = max === 0 ? 1 : max * 1.1; }
  const raw = (max - min) / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? raw;
  const ticks: number[] = [];
  for (let t = Math.floor(min / step) * step; t <= max + step * 0.001; t += step) ticks.push(Number(t.toPrecision(12)));
  if (ticks[ticks.length - 1] < max) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    setWidth(node.clientWidth);
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

export default function ResultChart({ columns, data }: Props) {
  const points = chartPoints(columns, data);
  const [ref, width] = useWidth();
  const [active, setActive] = useState<number | null>(null);
  if (!points) return null;
  const valueName = columns?.[1] ?? "value";
  const labelName = columns?.[0] ?? "";
  const timeline = isTimeline(points);
  const shown = timeline ? [...points].sort((a, b) => timeKey(a.label) - timeKey(b.label)) : points;
  const title = labelName && labelName !== "index" ? `${valueName} by ${labelName}` : valueName;

  return (
    <figure className="result-chart" aria-label={`Chart: ${title}`}>
      <figcaption>{title}</figcaption>
      <div ref={ref} className="result-chart-body" onPointerLeave={() => setActive(null)}>
        {width > 0 && (timeline
          ? <LineChart points={shown} width={width} active={active} setActive={setActive} valueName={valueName} />
          : <BarChart points={shown} width={width} active={active} setActive={setActive} valueName={valueName} />)}
        {active !== null && shown[active] && (
          <div className="chart-tip" role="status">
            <strong>{full.format(shown[active].value)}</strong> <span>{shortDate(shown[active].label)}</span>
          </div>
        )}
      </div>
    </figure>
  );
}

type ChartProps = { points: Point[]; width: number; active: number | null; setActive: (i: number | null) => void; valueName: string };

function BarChart({ points, width, active, setActive, valueName }: ChartProps) {
  const row = 30, bar = 18, top = 4;
  const labelWidth = Math.min(140, Math.max(60, width * 0.28));
  const valueRoom = 64;
  const plot = Math.max(40, width - labelWidth - valueRoom - 8);
  const min = Math.min(0, ...points.map((p) => p.value));
  const max = Math.max(0, ...points.map((p) => p.value));
  const span = max - min || 1;
  const x = (v: number) => labelWidth + 8 + ((v - min) / span) * plot;
  const zero = x(0);
  const height = top + points.length * row + 4;
  const chars = Math.floor(labelWidth / 7);

  return (
    <svg width={width} height={height} role="img" aria-label={`Bar chart of ${valueName}`}>
      <line x1={zero} x2={zero} y1={top - 2} y2={height - 2} className="chart-axis" />
      {points.map((p, i) => {
        const y = top + i * row + (row - bar) / 2;
        const end = x(p.value);
        const left = Math.min(zero, end), length = Math.abs(end - zero);
        const r = Math.min(4, length / 2);
        // Rounded at the data end only; square where the bar meets the baseline.
        const d = p.value >= 0
          ? `M${left},${y} h${length - r} a${r},${r} 0 0 1 ${r},${r} v${bar - 2 * r} a${r},${r} 0 0 1 ${-r},${r} h${-(length - r)} z`
          : `M${left + length},${y} h${-(length - r)} a${r},${r} 0 0 0 ${-r},${r} v${bar - 2 * r} a${r},${r} 0 0 0 ${r},${r} h${length - r} z`;
        const label = p.label.length > chars ? `${p.label.slice(0, chars - 1)}…` : p.label;
        return (
          <g key={i} className={`chart-row ${active === i ? "on" : ""}`} tabIndex={0}
            aria-label={`${p.label}: ${full.format(p.value)}`}
            onPointerEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}>
            <rect x={0} y={top + i * row} width={width} height={row} className="chart-hit" />
            <text x={labelWidth} y={y + bar / 2} dy="0.35em" textAnchor="end" className="chart-label">
              {label}{label !== p.label && <title>{p.label}</title>}
            </text>
            {length > 0 && <path d={d} className="chart-bar" />}
            <text x={p.value >= 0 ? end + 6 : end - 6} y={y + bar / 2} dy="0.35em" textAnchor={p.value >= 0 ? "start" : "end"} className="chart-value">
              {compactIfLong(p.value)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function LineChart({ points, width, active, setActive, valueName }: ChartProps) {
  const height = 200, left = 48, right = 56, top = 12, bottom = 26;
  const values = points.map((p) => p.value);
  const ticks = niceTicks(Math.min(...values), Math.max(...values));
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const plotW = Math.max(40, width - left - right), plotH = height - top - bottom;
  const x = (i: number) => left + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
  const y = (v: number) => top + plotH - ((v - lo) / (hi - lo || 1)) * plotH;
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
  const everyNth = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(plotW / 70))));
  const useCompact = Math.max(...ticks.map(Math.abs)) >= 10000;
  const last = points.length - 1;

  function pick(clientX: number, target: SVGSVGElement) {
    const box = target.getBoundingClientRect();
    const position = ((clientX - box.left - left) / plotW) * (points.length - 1);
    setActive(Math.max(0, Math.min(last, Math.round(position))));
  }

  return (
    <svg width={width} height={height} role="img" aria-label={`Line chart of ${valueName}`} tabIndex={0}
      onPointerMove={(event) => pick(event.clientX, event.currentTarget)}
      onKeyDown={(event) => {
        if (event.key === "ArrowRight") setActive(Math.min(last, (active ?? -1) + 1));
        if (event.key === "ArrowLeft") setActive(Math.max(0, (active ?? points.length) - 1));
      }}
      onFocus={() => setActive(active ?? last)} onBlur={() => setActive(null)}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={left} x2={left + plotW} y1={y(t)} y2={y(t)} className="chart-grid" />
          <text x={left - 6} y={y(t)} dy="0.35em" textAnchor="end" className="chart-tick">{useCompact ? compact.format(t) : full.format(t)}</text>
        </g>
      ))}
      {points.map((p, i) => (i % everyNth === 0 || i === last) && (
        <text key={i} x={x(i)} y={height - 8} textAnchor={i === 0 ? "start" : i === last ? "end" : "middle"} className="chart-tick">{shortDate(p.label)}</text>
      ))}
      {active !== null && <line x1={x(active)} x2={x(active)} y1={top} y2={top + plotH} className="chart-crosshair" />}
      <path d={path} className="chart-line" />
      <circle cx={x(last)} cy={y(points[last].value)} r={4} className="chart-dot" />
      <text x={x(last) + 8} y={y(points[last].value)} dy="0.35em" className="chart-value">{compactIfLong(points[last].value)}</text>
      {active !== null && active !== last && <circle cx={x(active)} cy={y(points[active].value)} r={4} className="chart-dot" />}
    </svg>
  );
}

function compactIfLong(value: number) {
  return Math.abs(value) >= 1_000_000 ? compact.format(value) : full.format(value);
}
