"use client";
import { useState } from "react";
import { Play, Search } from "lucide-react";
import { api, asList } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import type { IngestBatch, StagedRow } from "@/lib/types";
import { INGEST_MODE_LABEL, dateTime, durationLabel, humanize, label, num, shortHash } from "@/lib/format";
import PageHeader, { Container } from "@/components/PageHeader";
import KpiTile from "@/components/KpiTile";
import Drawer from "@/components/Drawer";
import ResultView from "@/components/ResultView";
import { Chip } from "@/components/StatusChip";
import { EmptyState, ErrorState, LoadingBlock } from "@/components/States";

const INGEST_ROLES = ["admin", "returns_operations"];

function msLabel(ms: number) {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function BatchStatus({ status }: { status: string }) {
  const s = status.toLowerCase();
  const tone = s === "published" || s === "completed" || s === "done" ? "approved" : s === "failed" ? "review" : s === "running" || s === "staging" ? "info" : "auto";
  return <Chip tone={tone}>{humanize(status)}</Chip>;
}

/* ---------- Lineage diagram: sources → staging → enriched → case records and knowledge vectors ---------- */

function Node({
  x,
  y,
  w,
  h,
  eyebrow,
  title,
  sub,
  variant = "plain",
}: {
  x: number;
  y: number;
  w: number;
  h: number;
  eyebrow: string;
  title: string;
  sub?: string;
  variant?: "source" | "plain" | "enriched" | "output" | "reject";
}) {
  const style = {
    source: { fill: "#F4F3F9", stroke: "#B4B4B8", text: "#000", eb: "#5A5D63", dash: undefined },
    plain: { fill: "#FFFFFF", stroke: "#1E2222", text: "#000", eb: "#5A5D63", dash: undefined },
    enriched: { fill: "#E8EFF8", stroke: "#2469BC", text: "#000", eb: "#2469BC", dash: undefined },
    output: { fill: "#1E2222", stroke: "#1E2222", text: "#FFF", eb: "#9E9FA3", dash: undefined },
    reject: { fill: "#FCF1E3", stroke: "#93560A", text: "#93560A", eb: "#93560A", dash: "5 4" },
  }[variant];
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx={8} fill={style.fill} stroke={style.stroke} strokeDasharray={style.dash} />
      <text x={x + 14} y={y + 22} fontSize="11" letterSpacing=".04em" fill={style.eb}>
        {eyebrow.toUpperCase()}
      </text>
      <text x={x + 14} y={y + 42} fontSize="14.5" fontWeight={600} fill={style.text}>
        {title}
      </text>
      {sub ? (
        <text x={x + 14} y={y + 61} fontSize="12" fill={variant === "output" ? "#D6D7DA" : variant === "reject" ? "#93560A" : "#5A5D63"}>
          {sub}
        </text>
      ) : null}
    </g>
  );
}

function Edge({ d, dashed = false, color = "#1E2222" }: { d: string; dashed?: boolean; color?: string }) {
  return <path d={d} fill="none" stroke={color} strokeWidth={1.5} strokeDasharray={dashed ? "5 4" : undefined} markerEnd={`url(#arrow-${color === "#1E2222" ? "dark" : "amber"})`} />;
}

function LineageDiagram({ staged, published, rejected, batches }: { staged: number; published: number; rejected: number; batches: number }) {
  // Columns: sources (x 10) → staging (x 270) → enriched (x 530) → outputs (x 790)
  const W = 1040;
  const H = 330;
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[720px]" role="img" aria-label="Data lineage from sources through staging and enriched events to case records and knowledge vectors">
        <defs>
          <marker id="arrow-dark" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 10 5 0 10z" fill="#1E2222" />
          </marker>
          <marker id="arrow-amber" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 10 5 0 10z" fill="#93560A" />
          </marker>
        </defs>

        {/* column labels */}
        {[
          [10, "1  Sources"],
          [270, "2  Staging"],
          [530, "3  Enriched"],
          [790, "4  Consumers"],
        ].map(([x, t]) => (
          <text key={String(t)} x={Number(x)} y={16} fontSize="12" fontWeight={600} fill="#5A5D63">
            {t}
          </text>
        ))}

        <Node x={10} y={40} w={230} h={74} variant="source" eyebrow="Event feed" title="Store and online returns" sub="POS and order-system events" />
        <Node x={10} y={134} w={230} h={74} variant="source" eyebrow="Reference" title="SKU, store, reason masters" sub="Used to validate every row" />
        <Node x={10} y={228} w={230} h={74} variant="source" eyebrow="Documents" title="Knowledge assets" sub="Policies, contracts, voice inbox" />

        <Node x={270} y={70} w={230} h={74} eyebrow="staging_return_events" title={`${num(staged)} rows staged`} sub={`${num(batches)} batches · payload as received`} />
        <Node x={270} y={178} w={230} h={74} variant="reject" eyebrow="Validation rejects" title={`${num(rejected)} rows rejected`} sub="Unknown SKU/store, missing reason" />

        <Node x={530} y={70} w={230} h={74} variant="enriched" eyebrow="enriched_return_events" title={`${num(published)} rows published`} sub="Category, store, channel joined" />
        <Node x={530} y={228} w={230} h={74} variant="enriched" eyebrow="knowledge_chunks" title="Chunked and embedded" sub="vector(384) with batch_id" />

        <Node x={790} y={40} w={240} h={74} variant="output" eyebrow="Case records" title="Returns and aggregates" sub="returns, MCP tools, insights" />
        <Node x={790} y={228} w={240} h={74} variant="output" eyebrow="Knowledge vectors" title="Policy assistant and agents" sub="Cited retrieval over pgvector" />

        {/* edges */}
        <Edge d="M240 77 C 256 77, 252 100, 268 100" />
        <Edge d="M240 171 C 256 171, 252 120, 268 120" dashed />
        <Edge d="M385 144 L 385 176" color="#93560A" />
        <Edge d="M500 107 L 528 107" />
        <Edge d="M760 98 C 776 98, 772 77, 788 77" />
        <Edge d="M240 265 L 528 265" />
        <Edge d="M760 265 L 788 265" />
      </svg>
      <figcaption className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-secondary">
        <span>Every staged, enriched and embedded row carries its batch_id, so any case or answer can be traced back to the batch that loaded it.</span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0 w-5 border-t border-dashed border-charcoal" aria-hidden /> validation lookup
        </span>
      </figcaption>
    </figure>
  );
}

function RowsSample({ rows, rejected }: { rows: StagedRow[]; rejected?: boolean }) {
  if (!rows.length) return <p className="cap">None in this batch.</p>;
  return (
    <div className="overflow-x-auto rounded-[8px] border border-rule">
      <table className="data">
        <thead>
          <tr>
            <th>Row</th>
            <th>Payload</th>
            {rejected ? <th>Reason</th> : <th>Valid</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={String(r.id)}>
              <td className="whitespace-nowrap font-mono text-[12px]">{r.id}</td>
              <td className="font-mono text-[11.5px] leading-4 text-secondary">
                {Object.entries(r.payload ?? {})
                  .slice(0, 6)
                  .map(([k, v]) => `${k}: ${v === null || v === undefined || v === "" ? "∅" : String(v)}`)
                  .join(" · ")}
              </td>
              {rejected ? <td className="text-repair">{r.error || "–"}</td> : <td>{r.valid ? "Yes" : "No"}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function DataPlatformPage() {
  const { user } = useAuth();
  const canIngest = !!user && INGEST_ROLES.includes(user.role);
  const batches = useApi(() => api.batches(), []);
  const [openId, setOpenId] = useState<string | null>(null);
  const detail = useApi(() => (openId ? api.batch(openId) : Promise.resolve(null)), [openId]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [rid, setRid] = useState("");
  const [trace, setTrace] = useState<{ id: string; rows: IngestBatch[] } | null>(null);
  const [traceErr, setTraceErr] = useState<string | null>(null);

  const list = asList<IngestBatch>(batches.data, "batches");
  const tot = list.reduce(
    (a, b) => ({ staged: a.staged + (b.rows_staged ?? 0), published: a.published + (b.rows_published ?? 0), rejected: a.rejected + (b.rows_rejected ?? 0) }),
    { staged: 0, published: 0, rejected: 0 },
  );

  const runMicro = async () => {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const created = asList<IngestBatch>(await api.ingest("microbatch_nrt"), "batches");
      setMsg(`${created.length} micro-batch${created.length === 1 ? "" : "es"} loaded: ${num(created.reduce((s, b) => s + (b.rows_published ?? 0), 0))} rows published, ${num(created.reduce((s, b) => s + (b.rows_rejected ?? 0), 0))} rejected.`);
      batches.reload();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const traceReturn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rid.trim()) return;
    setTraceErr(null);
    try {
      setTrace({ id: rid.trim(), rows: asList<IngestBatch>(await api.lineage(rid.trim()), "batches") });
    } catch (e2) {
      setTraceErr(e2 instanceof Error ? e2.message : String(e2));
    }
  };

  const d = detail.data;

  return (
    <>
      <PageHeader
        eyebrow="Platform"
        title="Data platform"
        lede="Returns events load in batches through staging and validation into enriched tables. Each row keeps its batch_id from source to case record and knowledge vector."
        actions={
          canIngest ? (
            <button className="btn btn-primary" onClick={runMicro} disabled={busy}>
              <Play size={16} aria-hidden /> {busy ? "Loading micro-batch…" : "Run micro-batch"}
            </button>
          ) : null
        }
      >
        {batches.data ? (
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
            <KpiTile dark label="Ingest batches" value={num(list.length)} />
            <KpiTile dark label="Rows staged" value={num(tot.staged)} />
            <KpiTile dark label="Rows published" value={num(tot.published)} sub={tot.staged ? `${((tot.published / tot.staged) * 100).toFixed(1)}% of staged` : undefined} />
            <KpiTile dark label="Rows rejected" value={num(tot.rejected)} sub="Held in staging with a reason" />
          </div>
        ) : null}
      </PageHeader>
      <Container className="grid gap-6 py-8">
        {msg ? (
          <p role="status" className="rounded-[4px] border border-charcoal bg-white px-3 py-2 text-[14px]">
            {msg}
          </p>
        ) : null}
        {err ? <ErrorState error={err} /> : null}

        <section className="panel">
          <div className="panel-head">
            <h2>Lineage</h2>
            <span className="cap">Totals across all batches · {num(list.reduce((n, b) => n + (b.rows_published ?? 0), 0))} enriched rows feed case records</span>
          </div>
          <div className="panel-body overflow-x-auto" data-lenis-prevent>
            <LineageDiagram staged={tot.staged} published={tot.published} rejected={tot.rejected} batches={list.length} />
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Ingest batches</h2>
            <span className="cap">Newest first · select a batch for rows and rejects</span>
          </div>
          {batches.error ? (
            <div className="p-4">
              <ErrorState error={batches.error} onRetry={batches.reload} />
            </div>
          ) : !batches.data ? (
            <div className="p-5">
              <LoadingBlock rows={6} />
            </div>
          ) : !list.length ? (
            <div className="p-5">
              <EmptyState title="No batches loaded">The seed loads 12 months of history on first start.</EmptyState>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th>Batch</th>
                    <th>Mode</th>
                    <th>Status</th>
                    <th className="n">Staged</th>
                    <th className="n">Published</th>
                    <th className="n">Rejected</th>
                    <th className="n">Duration</th>
                    <th>Started</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((b) => (
                    <tr key={b.batch_id} className="cursor-pointer" onClick={() => setOpenId(b.batch_id)}>
                      <td>
                        <button type="button" className="font-mono text-[12.5px] text-tcs-blue hover:underline" onClick={() => setOpenId(b.batch_id)}>
                          {b.batch_id}
                        </button>
                      </td>
                      <td className="whitespace-nowrap">{label(INGEST_MODE_LABEL, b.mode)}</td>
                      <td>
                        <BatchStatus status={String(b.status ?? "–")} />
                      </td>
                      <td className="n">{num(b.rows_staged)}</td>
                      <td className="n">{num(b.rows_published)}</td>
                      <td className={`n ${b.rows_rejected ? "text-repair" : ""}`}>{num(b.rows_rejected)}</td>
                      <td className="n whitespace-nowrap">{typeof b.duration_ms === "number" ? msLabel(b.duration_ms) : durationLabel(b.started_at, b.finished_at)}</td>
                      <td className="whitespace-nowrap text-secondary">{dateTime(b.started_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Trace a return</h2>
            <span className="cap">Batches that touched a return</span>
          </div>
          <div className="panel-body grid gap-4">
            <form className="flex flex-wrap items-end gap-3" onSubmit={traceReturn}>
              <div className="field w-[280px]">
                <label htmlFor="rid">Return ID</label>
                <input id="rid" className="input font-mono" value={rid} onChange={(e) => setRid(e.target.value)} placeholder="RC-2026-000184" />
              </div>
              <button className="btn btn-secondary" disabled={!rid.trim()}>
                <Search size={16} aria-hidden /> Trace
              </button>
            </form>
            {traceErr ? <ErrorState error={traceErr} /> : null}
            {trace ? (
              trace.rows.length ? (
                <ul className="grid gap-2 text-[14px]">
                  {trace.rows.map((b) => (
                    <li key={b.batch_id} className="flex flex-wrap items-center gap-3 rounded-[4px] border border-rule px-3 py-2">
                      <button type="button" className="font-mono text-[12.5px] text-tcs-blue hover:underline" onClick={() => setOpenId(b.batch_id)}>
                        {b.batch_id}
                      </button>
                      <span className="text-secondary">{label(INGEST_MODE_LABEL, b.mode)}</span>
                      <span className="cap ml-auto">{dateTime(b.started_at)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[14px] text-secondary">No ingest batch touched {trace.id}. Returns registered in the app are created directly as case records.</p>
              )
            ) : null}
          </div>
        </section>
      </Container>

      <Drawer open={!!openId} onClose={() => setOpenId(null)} eyebrow="Ingest batch" title={<span className="font-mono text-[18px]">{openId}</span>}>
        {detail.error ? (
          <ErrorState error={detail.error} onRetry={detail.reload} />
        ) : !d ? (
          <LoadingBlock rows={8} />
        ) : (
          <div className="grid gap-6">
            <dl className="kv">
              <dt>Mode</dt>
              <dd>{label(INGEST_MODE_LABEL, d.mode)}</dd>
              <dt>Status</dt>
              <dd>
                <BatchStatus status={String(d.status ?? "–")} />
              </dd>
              <dt>Source</dt>
              <dd className="break-words">{d.source || "–"}</dd>
              <dt>Rows</dt>
              <dd>
                {num(d.rows_staged)} staged · {num(d.rows_published)} published · {num(d.rows_rejected)} rejected
              </dd>
              <dt>Duration</dt>
              <dd>
                {typeof d.duration_ms === "number" ? msLabel(d.duration_ms) : durationLabel(d.started_at, d.finished_at)} · {dateTime(d.started_at)}
              </dd>
              {d.window_start ? (
                <>
                  <dt>Window</dt>
                  <dd>
                    {dateTime(d.window_start)} to {dateTime(d.window_end)}
                  </dd>
                </>
              ) : null}
              {d.triggered_by ? (
                <>
                  <dt>Triggered by</dt>
                  <dd>{d.triggered_by}</dd>
                </>
              ) : null}
              <dt>SHA-1</dt>
              <dd className="font-mono text-[12.5px]" title={d.sha1}>
                {shortHash(d.sha1, 20)}
              </dd>
            </dl>
            {d.lineage ? (
              <div>
                <p className="field-label mb-2">Lineage counts</p>
                <ResultView value={d.lineage} depth={1} />
              </div>
            ) : null}
            <div>
              <p className="field-label mb-2">Rejected rows</p>
              <RowsSample rows={d.rejected_rows ?? d.rejected_sample ?? []} rejected />
            </div>
            <div>
              <p className="field-label mb-2">Staged sample</p>
              <RowsSample rows={d.staged_sample ?? []} />
            </div>
          </div>
        )}
      </Drawer>
    </>
  );
}
