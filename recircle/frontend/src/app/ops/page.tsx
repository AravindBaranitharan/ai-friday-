"use client";
import Link from "next/link";
import { Fragment, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleDashed, Download, FileText, Stethoscope, XCircle } from "lucide-react";
import { api, asList, downloadWithAuth } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import type { BlockedCall, BudgetEnvelope, DoctorReport, LedgerRow, PromptEntry } from "@/lib/types";
import { AGENT_LABEL, dateTime, humanize, num, shortHash, usd } from "@/lib/format";
import PageHeader, { Container } from "@/components/PageHeader";
import KpiTile from "@/components/KpiTile";
import { ModeBadge } from "@/components/PathBadge";
import { Chip } from "@/components/StatusChip";
import { EmptyState, ErrorState, LoadingBlock } from "@/components/States";

const MODES = ["live", "fallback", "deterministic", "budget_blocked"];

function agentName(a: string | null | undefined) {
  if (!a) return "–";
  return (AGENT_LABEL as Record<string, string>)[a] ?? humanize(a);
}

/* ---------- Budget ---------- */

function EnvelopeBar({ e }: { e: BudgetEnvelope }) {
  const used = Math.max(0, Math.min(1, e.limit_usd ? e.spent_usd / e.limit_usd : 0));
  return (
    <li className="grid gap-1.5">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="font-head text-[15.5px] text-black">{humanize(e.name)}</span>
        {e.spendable === false ? <Chip tone="review">Reserve · not spendable</Chip> : null}
        <span className="ml-auto text-[13px] text-secondary">
          {usd(e.spent_usd)} of {usd(e.limit_usd, 0)} · {usd(e.remaining_usd)} left
        </span>
      </div>
      <div
        className="h-3 overflow-hidden rounded bg-track"
        style={
          e.spendable === false
            ? { backgroundImage: "repeating-linear-gradient(135deg, #ECECF1 0 6px, #D9D9DE 6px 12px)" }
            : undefined
        }
        role="meter"
        aria-label={`${humanize(e.name)} envelope`}
        aria-valuemin={0}
        aria-valuemax={e.limit_usd}
        aria-valuenow={e.spent_usd}
      >
        <i className="block h-full rounded transition-[width] duration-700" style={{ width: `${used * 100}%`, background: used > 0.9 ? "var(--color-repair)" : "var(--color-tcs-blue)" }} />
      </div>
    </li>
  );
}

function BudgetPanel() {
  const b = useApi(() => api.opsBudget(), []);
  const blockedList: BlockedCall[] = Array.isArray(b.data?.blocked_calls) ? (b.data?.blocked_calls as BlockedCall[]) : (b.data?.recent_blocked ?? []);
  const blockedCount = Array.isArray(b.data?.blocked_calls) ? blockedList.length : Number(b.data?.blocked_calls ?? 0);
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Budget envelopes</h2>
        {b.data ? (
          <span className="cap">
            {usd(b.data.spent_usd ?? b.data.envelopes?.reduce((s, e) => s + (e.spent_usd ?? 0), 0))} of {usd(b.data.limit_usd, 0)} · pre-flight estimate × {b.data.safety_factor ?? 1.3}
          </span>
        ) : null}
      </div>
      <div className="panel-body grid gap-5">
        {b.error ? (
          <ErrorState error={b.error} onRetry={b.reload} />
        ) : !b.data ? (
          <LoadingBlock rows={5} />
        ) : (
          <>
            <ul className="grid gap-4">
              {(b.data.envelopes ?? []).map((e) => (
                <EnvelopeBar key={e.name} e={e} />
              ))}
            </ul>
            <div className="rounded-[8px] border border-rule bg-mist p-4">
              <div className="flex flex-wrap items-center gap-2">
                <p className="field-label">Blocked calls</p>
                <Chip tone={blockedCount ? "review" : "auto"}>{num(blockedCount)}</Chip>
              </div>
              <p className="mt-1 text-[13px] text-secondary">
                A call whose estimate would exceed its envelope is not sent. The agent uses its deterministic fallback and records mode budget_blocked.
              </p>
              {blockedList.length ? (
                <ul className="mt-3 grid gap-1.5 text-[13px]">
                  {blockedList.slice(0, 8).map((c, i) => (
                    <li key={i} className="flex flex-wrap gap-x-3">
                      <span className="font-semibold">{agentName(c.agent)}</span>
                      {c.envelope ? <span className="text-secondary">{humanize(c.envelope)}</span> : null}
                      {c.estimate_usd !== undefined ? <span className="text-secondary">est. {usd(c.estimate_usd, 4)}</span> : null}
                      <span className="text-secondary">{c.reason ?? c.blocked_reason}</span>
                      {c.ts ? <span className="cap ml-auto">{dateTime(c.ts)}</span> : null}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

/* ---------- Gateway doctor ---------- */

function DoctorIcon({ status }: { status: string }) {
  if (status === "pass") return <CheckCircle2 size={16} className="text-resale" aria-label="Pass" />;
  if (status === "warn") return <AlertTriangle size={16} className="text-repair" aria-label="Warning" />;
  if (status === "fail") return <XCircle size={16} className="text-repair" aria-label="Fail" />;
  return <CircleDashed size={16} className="text-secondary" aria-label="Skipped" />;
}

function DoctorPanel() {
  const initial = useApi(() => api.doctor(false), []);
  const [probe, setProbe] = useState<DoctorReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const r = probe ?? initial.data;
  const runProbe = async () => {
    setBusy(true);
    setErr(null);
    try {
      setProbe(await api.doctor(true));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Gateway doctor</h2>
        <button className="btn btn-secondary btn-sm" onClick={runProbe} disabled={busy}>
          <Stethoscope size={14} aria-hidden /> {busy ? "Probing…" : "Run probe"}
        </button>
      </div>
      <div className="panel-body grid gap-4">
        {err ? <ErrorState error={err} /> : null}
        {initial.error && !r ? (
          <ErrorState error={initial.error} onRetry={initial.reload} />
        ) : !r ? (
          <LoadingBlock rows={6} />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-[13px]">
              <ModeBadge mode={r.mode} />
              <Chip tone={r.key_set ? "approved" : "auto"}>API key {r.key_set ? "set" : "not set"}</Chip>
              <Chip tone={r.base_url_set ? "approved" : "auto"}>Base URL {r.base_url_set ? "set" : "not set"}</Chip>
              {probe ? <span className="cap ml-auto">Probe included a 1-token call</span> : <span className="cap ml-auto">Probe not run</span>}
            </div>
            {r.models ? (
              <dl className="grid grid-cols-1 gap-x-4 gap-y-1 rounded-[8px] border border-rule bg-mist p-3 text-[13px] sm:grid-cols-2">
                {Object.entries(r.models).map(([k, v]) => (
                  <div key={k} className="flex min-w-0 gap-2">
                    <dt className="font-mono text-[12px] text-secondary">{k}</dt>
                    <dd className="truncate font-semibold">{v || "–"}</dd>
                  </div>
                ))}
              </dl>
            ) : null}
            <ul className="grid text-[14px]">
              {(r.checks ?? []).map((c) => (
                <li key={c.id} className="flex items-start gap-3 border-b border-rule py-2.5 last:border-0">
                  <span className="mt-0.5 flex-none">
                    <DoctorIcon status={String(c.status)} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="text-ink">{c.label}</p>
                    {c.detail ? <p className="break-words text-[13px] text-secondary">{c.detail}</p> : null}
                  </div>
                  <span className="text-[12px] uppercase tracking-[.04em] text-secondary">{c.status}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}

/* ---------- Prompt ledger ---------- */

function LedgerPanel() {
  const [agent, setAgent] = useState("");
  const [mode, setMode] = useState("");
  const [limit, setLimit] = useState(200);
  const ledger = useApi(() => api.ledger({ agent: agent || undefined, mode: mode || undefined, limit }), [agent, mode, limit]);
  const [dlErr, setDlErr] = useState<string | null>(null);
  const [dlBusy, setDlBusy] = useState<string | null>(null);
  const rows = asList<LedgerRow>(ledger.data, "rows");
  const agents = [...new Set([...Object.keys(AGENT_LABEL), ...rows.map((r) => r.agent)])].filter((a) => !["router", "safety_gate", "refund_policy"].includes(a));

  const download = async (fmt: "jsonl" | "csv") => {
    setDlErr(null);
    setDlBusy(fmt);
    try {
      await downloadWithAuth(`/api/ops/ledger/export?format=${fmt}`, `prompt-ledger.${fmt}`);
    } catch (e) {
      setDlErr(e instanceof Error ? e.message : String(e));
    } finally {
      setDlBusy(null);
    }
  };

  const totals = rows.reduce(
    (a, r) => ({ cost: a.cost + (r.cost_usd ?? 0), retries: a.retries + (r.retries ?? 0), bad: a.bad + (r.schema_ok === false ? 1 : 0) }),
    { cost: 0, retries: 0, bad: 0 },
  );

  return (
    <section className="panel">
      <div className="panel-head flex-wrap">
        <h2>Prompt ledger</h2>
        <span className="flex flex-wrap items-center gap-2">
          <button className="btn btn-secondary btn-sm" onClick={() => download("jsonl")} disabled={!!dlBusy}>
            <Download size={14} aria-hidden /> {dlBusy === "jsonl" ? "Exporting…" : "Export JSONL"}
          </button>
          <button className="btn btn-secondary btn-sm" onClick={() => download("csv")} disabled={!!dlBusy}>
            <Download size={14} aria-hidden /> {dlBusy === "csv" ? "Exporting…" : "Export CSV"}
          </button>
        </span>
      </div>
      <div className="flex flex-wrap items-end gap-3 border-b border-rule px-5 py-3">
        <div className="field w-[220px]">
          <label htmlFor="lg-agent">Agent</label>
          <select id="lg-agent" className="select" value={agent} onChange={(e) => setAgent(e.target.value)}>
            <option value="">All agents</option>
            {agents.map((a) => (
              <option key={a} value={a}>
                {agentName(a)}
              </option>
            ))}
          </select>
        </div>
        <div className="field w-[180px]">
          <label htmlFor="lg-mode">Mode</label>
          <select id="lg-mode" className="select" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="">All modes</option>
            {MODES.map((m) => (
              <option key={m} value={m}>
                {humanize(m)}
              </option>
            ))}
          </select>
        </div>
        <div className="field w-[120px]">
          <label htmlFor="lg-limit">Rows</label>
          <select id="lg-limit" className="select" value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
            {[50, 200, 500].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </div>
        <span className="cap ml-auto pb-2">
          {num(rows.length)} calls · {usd(totals.cost, 4)} · {num(totals.retries)} retries · {num(totals.bad)} schema failures
        </span>
      </div>
      {dlErr ? (
        <div className="px-5 pt-4">
          <ErrorState error={dlErr} />
        </div>
      ) : null}
      {ledger.error ? (
        <div className="p-4">
          <ErrorState error={ledger.error} onRetry={ledger.reload} />
        </div>
      ) : !ledger.data ? (
        <div className="p-5">
          <LoadingBlock rows={6} />
        </div>
      ) : !rows.length ? (
        <div className="p-5">
          <EmptyState title="No calls recorded">Every agent call (live, fallback or budget blocked) writes one row here.</EmptyState>
        </div>
      ) : (
        <div className="max-h-[560px] overflow-auto" data-lenis-prevent>
          <table className="data">
            <thead className="sticky top-0 z-10">
              <tr>
                <th>Time</th>
                <th>Case</th>
                <th>Agent</th>
                <th>Prompt</th>
                <th>Model</th>
                <th>Mode</th>
                <th className="n">Tokens in / out</th>
                <th className="n">Cost</th>
                <th className="n">Latency</th>
                <th className="n">Retries</th>
                <th>Schema</th>
                <th>Envelope</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={String(r.id)}>
                  <td className="whitespace-nowrap text-secondary">{dateTime(r.ts)}</td>
                  <td className="whitespace-nowrap font-mono text-[12px]">
                    {r.return_id ? (
                      <Link className="text-tcs-blue hover:underline" href={`/returns/${encodeURIComponent(r.return_id)}`}>
                        {r.return_id}
                      </Link>
                    ) : (
                      "–"
                    )}
                  </td>
                  <td className="whitespace-nowrap">{agentName(r.agent)}</td>
                  <td className="whitespace-nowrap">
                    <span className="font-mono text-[12px]">{r.prompt_id ?? "–"}</span>
                    {r.prompt_version ? <span className="cap"> v{String(r.prompt_version).replace(/^v/, "")}</span> : null}
                    {r.template_sha256 ? (
                      <span className="cap block font-mono" title={`SHA-256 ${r.template_sha256}${r.git_commit ? ` · commit ${r.git_commit}` : ""}`}>
                        {shortHash(r.template_sha256, 10)}
                        {r.git_commit ? ` · ${shortHash(r.git_commit, 7).replace("…", "")}` : ""}
                      </span>
                    ) : null}
                  </td>
                  <td className="whitespace-nowrap">
                    {r.model ?? "–"}
                    {r.model_family ? <span className="cap block">{r.model_family}</span> : null}
                  </td>
                  <td>
                    <ModeBadge mode={r.mode} />
                  </td>
                  <td className="n whitespace-nowrap">
                    {num(r.tokens_in)} / {num(r.tokens_out)}
                  </td>
                  <td className="n">{usd(r.cost_usd, 4)}</td>
                  <td className="n whitespace-nowrap">{num(r.latency_ms)} ms</td>
                  <td className="n">{num(r.retries)}</td>
                  <td className="whitespace-nowrap">
                    {r.schema_ok === false ? <Chip tone="review">Invalid</Chip> : r.schema_ok ? <Chip>Valid</Chip> : <span className="cap">–</span>}
                    {r.repaired ? <span className="cap ml-1">repaired</span> : null}
                  </td>
                  <td className="whitespace-nowrap">
                    {r.envelope ? humanize(r.envelope) : "–"}
                    {r.blocked_reason || r.error ? (
                      <span className="cap block max-w-[220px] truncate" title={r.blocked_reason ?? r.error ?? undefined}>
                        {r.blocked_reason ?? r.error}
                      </span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/* ---------- Prompt catalogue ---------- */

function PromptsPanel() {
  const prompts = useApi(() => api.prompts(), []);
  const [open, setOpen] = useState<string | null>(null);
  const list = asList<PromptEntry>(prompts.data, "prompts");
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Prompt catalogue</h2>
        <span className="cap">Versioned templates; the ledger records the SHA-256 used on each call</span>
      </div>
      {prompts.error ? (
        <div className="p-4">
          <ErrorState error={prompts.error} onRetry={prompts.reload} />
        </div>
      ) : !prompts.data ? (
        <div className="p-5">
          <LoadingBlock rows={5} />
        </div>
      ) : !list.length ? (
        <div className="p-5">
          <EmptyState title="No prompts registered" />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th>Prompt</th>
                <th>Version</th>
                <th>Agent</th>
                <th>SHA-256</th>
                <th>Path</th>
                <th>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.map((p) => (
                <Fragment key={p.id}>
                  <tr>
                    <td className="font-mono text-[12.5px] font-semibold">{p.id}</td>
                    <td>
                      <Chip>{p.version}</Chip>
                    </td>
                    <td className="whitespace-nowrap">{agentName(p.agent)}</td>
                    <td className="font-mono text-[12px]" title={p.sha256}>
                      {shortHash(p.sha256, 16)}
                    </td>
                    <td className="font-mono text-[12px] text-secondary">{p.path}</td>
                    <td className="text-right">
                      <button className="btn btn-quiet btn-sm" onClick={() => setOpen(open === p.id ? null : p.id)} aria-expanded={open === p.id}>
                        <FileText size={14} aria-hidden /> {open === p.id ? "Hide text" : "View text"}
                      </button>
                    </td>
                  </tr>
                  {open === p.id ? (
                    <tr>
                      <td colSpan={6} className="bg-mist">
                        <p className="cap mb-2 break-all font-mono">SHA-256 {p.sha256}</p>
                        <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-[4px] border border-rule bg-white p-4 font-mono text-[12.5px] leading-5" data-lenis-prevent>
                          {p.text}
                        </pre>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function OpsPage() {
  const meta = useApi(() => api.meta(), []);
  const m = meta.data;
  return (
    <>
      <PageHeader
        eyebrow="Platform"
        title="Model operations"
        lede="Every model call is pre-flighted against a budget envelope, retried and schema-checked, and written to the prompt ledger with its prompt version and template hash."
      >
        {m ? (
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
            <KpiTile dark label="Mode" value={m.mode === "live" ? "Live AI" : "Fallback"} sub={m.models?.text} />
            <KpiTile dark label="Spend" value={usd(m.budget?.spent_usd)} sub={`of ${usd(m.budget?.limit_usd, 0)} across envelopes`} />
            <KpiTile dark label="Vision model" value={<span className="text-[20px]">{m.models?.vision ?? "–"}</span>} />
            <KpiTile dark label="Embedding model" value={<span className="text-[20px]">{m.models?.embed ?? "–"}</span>} />
          </div>
        ) : null}
      </PageHeader>
      <Container className="grid gap-6 py-8">
        <div className="grid gap-6 lg:grid-cols-2">
          <BudgetPanel />
          <DoctorPanel />
        </div>
        <LedgerPanel />
        <PromptsPanel />
      </Container>
    </>
  );
}
