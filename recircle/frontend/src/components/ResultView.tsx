"use client";
import { BarLineChart, HBar } from "./Charts";
import RouteMarker from "./RouteMarker";
import type { Route } from "@/lib/types";
import { ROUTES } from "@/lib/types";
import { CATEGORY_LABEL, humanize, inr, num, pct } from "@/lib/format";

/* Generic renderer for aggregate tool results (partner MCP tools). Keeps working when fields are added or missing. */

type Row = Record<string, unknown>;

const MONEY = /(value|gross|net|cost|claimable|recovery|amount|inr|price|credit|exposure)/i;
const RATE = /(rate|share|pct|ratio|accuracy)/i;
const LABEL_COLS = /^(key|category|channel|reason|stage|claim_type|store|route|dimension)$/i;
const BAR_PRIORITY = [/rate$/i, /net_recovery/i, /recommended/i, /estimated_claimable/i, /^returns$/i, /^items$/i, /^cases$/i, /^claims$/i];

export function fmtCell(key: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return "–";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number") {
    if (RATE.test(key) && Math.abs(v) <= 1) return pct(v, 1);
    const d = Number.isInteger(v) ? 0 : /carbon|kg|days|hours/i.test(key) ? 1 : 2;
    if (/carbon|kg/i.test(key)) return `${num(v, d)} kg`;
    if (MONEY.test(key)) return inr(v);
    return num(v, d);
  }
  if (typeof v === "string") {
    if (LABEL_COLS.test(key) || /category/i.test(key)) return (CATEGORY_LABEL as Record<string, string>)[v] ?? (/^[a-z0-9_]+$/.test(v) ? humanize(v) : v);
    return v;
  }
  if (Array.isArray(v)) return v.map((x) => (typeof x === "object" ? JSON.stringify(x) : String(x))).join(", ");
  return JSON.stringify(v);
}

function isRowArray(v: unknown): v is Row[] {
  return Array.isArray(v) && v.length > 0 && v.every((x) => x && typeof x === "object" && !Array.isArray(x));
}

function isObjOfObjs(v: unknown): v is Record<string, Row> {
  if (!v || typeof v !== "object" || Array.isArray(v)) return false;
  const vals = Object.values(v as Row);
  return vals.length > 0 && vals.every((x) => x && typeof x === "object" && !Array.isArray(x) && Object.values(x as Row).every((y) => typeof y !== "object" || y === null));
}

function Cell({ col, v }: { col: string; v: unknown }) {
  if (col === "route" && typeof v === "string" && (ROUTES as string[]).includes(v)) return <RouteMarker route={v as Route} size="sm" />;
  return <>{fmtCell(col, v)}</>;
}

export function RowsTable({ rows, caption }: { rows: Row[]; caption?: string }) {
  const cols = [...new Set(rows.flatMap((r) => Object.keys(r)))];
  const numeric = cols.filter((c) => rows.every((r) => r[c] === null || r[c] === undefined || typeof r[c] === "number"));
  const candidates = numeric.filter((c) => !/(^id$|_id$|year|week)/i.test(c));
  const barCol = BAR_PRIORITY.map((re) => candidates.find((c) => re.test(c))).find(Boolean) ?? candidates[0];
  const max = barCol ? Math.max(RATE.test(barCol) ? 0.0001 : 1, ...rows.map((r) => Math.abs(Number(r[barCol] ?? 0)))) : 1;
  return (
    <div className="overflow-x-auto rounded-[8px] border border-rule">
      <table className="data">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c} className={numeric.includes(c) ? "n" : ""}>
                {humanize(c)}
              </th>
            ))}
            {barCol && rows.length > 1 ? (
              <th className="w-[140px]">
                <span className="sr-only">{humanize(barCol)} bar</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((c) => (
                <td key={c} className={numeric.includes(c) ? "n whitespace-nowrap" : ""}>
                  <Cell col={c} v={r[c]} />
                </td>
              ))}
              {barCol && rows.length > 1 ? (
                <td title={`${humanize(barCol)} ${fmtCell(barCol, r[barCol])}`}>
                  <HBar value={Math.abs(Number(r[barCol] ?? 0))} max={max} />
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Weekly series (rows with `week` and one numeric column) render as a small bar chart. */
function weekSeries(rows: Row[]): { label: string; bar: number }[] | null {
  if (rows.length < 4 || !rows.every((r) => typeof r.week === "string")) return null;
  const numKey = Object.keys(rows[0]).find((k) => k !== "week" && typeof rows[0][k] === "number");
  if (!numKey) return null;
  return rows.map((r) => ({ label: String(r.week).slice(5), bar: Number(r[numKey] ?? 0) }));
}

function Block({ k, v, depth }: { k: string; v: unknown; depth: number }) {
  const title = <h3 className={`text-black ${depth ? "text-[14px]" : "text-[15.5px]"}`}>{humanize(k)}</h3>;
  if (isRowArray(v)) {
    const series = weekSeries(v);
    return (
      <section className="grid gap-2">
        {title}
        {series ? (
          <div className="rounded-[8px] border border-rule bg-white p-3">
            <BarLineChart data={series} barLabel={humanize(Object.keys(v[0]).find((x) => x !== "week") ?? "value")} formatBar={(n) => num(n)} height={180} />
          </div>
        ) : (
          <RowsTable rows={v} caption={humanize(k)} />
        )}
      </section>
    );
  }
  if (isObjOfObjs(v)) {
    return (
      <section className="grid gap-2">
        {title}
        <RowsTable rows={Object.entries(v).map(([key, o]) => ({ key, ...o }))} caption={humanize(k)} />
      </section>
    );
  }
  if (v && typeof v === "object" && !Array.isArray(v) && Object.values(v as Row).every((x) => typeof x === "number")) {
    return (
      <section className="grid gap-2">
        {title}
        <Tiles entries={Object.entries(v as Row)} />
      </section>
    );
  }
  return (
    <section className="grid gap-2">
      {title}
      {depth < 2 ? <ResultView value={v} depth={depth + 1} /> : <pre className="overflow-x-auto rounded-[4px] bg-mist p-3 text-[12px]">{JSON.stringify(v, null, 2)}</pre>}
    </section>
  );
}

function Tiles({ entries }: { entries: [string, unknown][] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {entries.map(([k, v]) => (
        <div key={k} className={`rounded-[8px] border p-3 ${k === "unsafe_resale" ? "border-charcoal bg-white" : "border-rule bg-white"}`}>
          <dt className="text-[12px] text-secondary">{humanize(k)}</dt>
          <dd className="font-head text-[20px] leading-7 text-black">{fmtCell(k, v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function ResultView({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value === null || value === undefined) return <p className="cap">No data returned.</p>;
  if (isRowArray(value)) return <RowsTable rows={value} />;
  if (Array.isArray(value)) return <p className="text-[14px]">{value.length ? value.map(String).join(", ") : "None"}</p>;
  if (typeof value !== "object") return <p className="text-[14px]">{String(value)}</p>;

  const entries = Object.entries(value as Row);
  const isNote = (v: unknown) => typeof v === "string" && v.length > 40;
  const tiles = entries.filter(([, v]) => (v === null || typeof v !== "object") && !isNote(v));
  const notes = entries.filter(([, v]) => isNote(v));
  const nested = entries.filter(([, v]) => v !== null && typeof v === "object");
  return (
    <div className="grid gap-5">
      {tiles.length ? <Tiles entries={tiles} /> : null}
      {nested.map(([k, v]) => (
        <Block key={k} k={k} v={v} depth={depth} />
      ))}
      {notes.length ? (
        <dl className="grid gap-2 border-t border-rule pt-4 text-[13px]">
          {notes.map(([k, v]) => (
            <div key={k}>
              <dt className="field-label">{humanize(k)}</dt>
              <dd className="text-secondary">{String(v)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  );
}
