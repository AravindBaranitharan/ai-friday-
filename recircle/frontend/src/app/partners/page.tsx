"use client";
import { useState } from "react";
import { Lock, Play } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { AUDIENCES, type PartnerCallResult, type PartnerTool, type ToolSchemaProp } from "@/lib/types";
import { AUDIENCE_LABEL, humanize } from "@/lib/format";
import PageHeader, { Container } from "@/components/PageHeader";
import { Chip } from "@/components/StatusChip";
import ResultView from "@/components/ResultView";
import { ErrorState, LoadingBlock } from "@/components/States";

/** Plan fallback when a tool ships without an inputSchema. */
const FALLBACK_PROPS: Record<string, Record<string, ToolSchemaProp>> = {
  return_rate_by_dimension: { dimension: { type: "string", enum: ["category", "store", "channel", "reason"], default: "category" } },
};

function toolProps(t: PartnerTool | undefined): Record<string, ToolSchemaProp> {
  if (!t) return {};
  return t.inputSchema?.properties ?? FALLBACK_PROPS[t.name] ?? {};
}

/** Only send arguments the user changed; integers are coerced. */
function buildArgs(props: Record<string, ToolSchemaProp>, values: Record<string, string>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, p] of Object.entries(props)) {
    const v = values[k];
    if (v === undefined || v === "") continue;
    out[k] = p.type === "integer" || p.type === "number" ? Number(v) : v;
  }
  return out;
}

function ArgFields({ props, values, onChange }: { props: Record<string, ToolSchemaProp>; values: Record<string, string>; onChange: (k: string, v: string) => void }) {
  const entries = Object.entries(props);
  if (!entries.length) return null;
  return (
    <div className="flex flex-wrap items-end gap-3 border-b border-rule px-5 py-3">
      {entries.map(([k, p]) => (
        <div key={k} className="field w-[170px]">
          <label htmlFor={`arg-${k}`}>{humanize(k)}</label>
          {p.enum ? (
            <select id={`arg-${k}`} className="select" value={values[k] ?? ""} onChange={(e) => onChange(k, e.target.value)}>
              <option value="">{p.default !== undefined ? `Default (${humanize(String(p.default))})` : "All"}</option>
              {p.enum.map((o) => (
                <option key={o} value={o}>
                  {humanize(o)}
                </option>
              ))}
            </select>
          ) : (
            <input
              id={`arg-${k}`}
              className="input"
              type={p.type === "integer" || p.type === "number" ? "number" : "text"}
              min={p.minimum}
              max={p.maximum}
              placeholder={p.default !== undefined ? `Default ${p.default}` : undefined}
              value={values[k] ?? ""}
              onChange={(e) => onChange(k, e.target.value)}
            />
          )}
        </div>
      ))}
      <span className="cap pb-2">Arguments from the MCP tool schema</span>
    </div>
  );
}

type CallState = { tool: string; data?: PartnerCallResult; refusal?: string; error?: string };

export default function PartnersPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [audience, setAudience] = useState<string>("");
  const tools = useApi(() => api.partnerTools(audience || undefined), [audience]);
  const [selected, setSelected] = useState<string | null>(null);
  const [argValues, setArgValues] = useState<Record<string, Record<string, string>>>({});
  const [call, setCall] = useState<CallState | null>(null);
  const [busy, setBusy] = useState(false);

  const list = tools.data?.tools ?? [];
  const active = selected ?? list.find((t) => t.available)?.name ?? null;
  const activeTool = list.find((t) => t.name === active);
  const aud = String(tools.data?.audience ?? "");

  const run = async (name: string) => {
    setSelected(name);
    setBusy(true);
    setCall({ tool: name });
    try {
      const args = buildArgs(toolProps(list.find((t) => t.name === name)), argValues[name] ?? {});
      const data = await api.partnerCall(name, args, audience || undefined);
      setCall({ tool: name, data });
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setCall({ tool: name, refusal: e.message });
      else setCall({ tool: name, error: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  const shown = call && call.tool === active ? call : null;

  return (
    <>
      <PageHeader
        eyebrow="Partner insights"
        title="Returns intelligence for partners"
        lede="Aggregate returns data scoped to each partner audience. Aggregates only: no customer names, contacts, payment details or free text. Also available to partner systems over MCP at POST /mcp."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            {aud ? (
              <span className="inline-flex items-center gap-2 rounded-full border border-graphite px-3 py-1 text-[13px] text-white">
                <span className="text-grey">Audience</span> {AUDIENCE_LABEL[aud] ?? humanize(aud)}
              </span>
            ) : null}
            {isAdmin ? (
              <label className="flex items-center gap-2 text-[13px] text-grey">
                Preview as
                <select
                  className="select w-auto border-graphite bg-charcoal text-white"
                  value={audience}
                  onChange={(e) => {
                    setAudience(e.target.value);
                    setSelected(null);
                    setCall(null);
                  }}
                >
                  <option value="">My audience</option>
                  {AUDIENCES.map((a) => (
                    <option key={a} value={a}>
                      {AUDIENCE_LABEL[a]}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </div>
        }
      />
      <Container className="grid gap-6 py-8 lg:grid-cols-[340px_minmax(0,1fr)]">
        <aside className="panel self-start">
          <div className="panel-head">
            <h2>Tools</h2>
            <span className="cap">
              {list.filter((t) => t.available).length} of {list.length} available
            </span>
          </div>
          {tools.error ? (
            <div className="p-4">
              <ErrorState error={tools.error} onRetry={tools.reload} />
            </div>
          ) : !tools.data ? (
            <div className="p-4">
              <LoadingBlock rows={7} />
            </div>
          ) : (
            <ul>
              {list.map((t) => {
                const on = t.name === active;
                return (
                  <li key={t.name}>
                    <button
                      type="button"
                      onClick={() => run(t.name)}
                      aria-current={on ? "true" : undefined}
                      className={`block w-full border-b border-l-[3px] border-b-rule px-5 py-3 text-left last:border-b-0 hover:bg-mist ${on ? "border-l-tcs-blue bg-tcs-blue-tint/40" : "border-l-transparent"}`}
                    >
                      <span className="flex items-center gap-2">
                        <span className={`font-mono text-[13px] ${t.available ? "text-black" : "text-secondary"}`}>{t.name}</span>
                        <span className="ml-auto">
                          {t.available ? (
                            <Chip>Available</Chip>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[12px] text-secondary">
                              <Lock size={12} aria-hidden /> Refused
                            </span>
                          )}
                        </span>
                      </span>
                      <span className="mt-0.5 block text-[13px] leading-5 text-secondary">{t.description}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        <section className="panel min-w-0 self-start">
          <div className="panel-head">
            <div className="min-w-0">
              <p className="eyebrow">Result</p>
              <h2 className="font-mono !text-[16px]">{active ?? "Select a tool"}</h2>
            </div>
            {active ? (
              <span className="flex flex-wrap items-center gap-2">

                <button className="btn btn-primary btn-sm" onClick={() => run(active)} disabled={busy}>
                  <Play size={14} aria-hidden /> {busy ? "Running…" : activeTool && !activeTool.available ? "Try call" : "Run tool"}
                </button>
              </span>
            ) : null}
          </div>
          {active ? (
            <ArgFields
              props={toolProps(activeTool)}
              values={argValues[active] ?? {}}
              onChange={(k, v) => setArgValues((prev) => ({ ...prev, [active]: { ...(prev[active] ?? {}), [k]: v } }))}
            />
          ) : null}
          <div className="panel-body">
            {!active ? (
              <p className="text-[14px] text-secondary">No tools are available to this audience.</p>
            ) : busy ? (
              <LoadingBlock rows={6} />
            ) : shown?.refusal ? (
              <div role="alert" className="grid gap-3">
                <div className="rounded-[8px] border border-blocked bg-blocked-tint p-4 text-[14px]">
                  <p className="font-semibold text-blocked">Refused for this audience</p>
                  <p className="mt-1 text-ink">{shown.refusal}</p>
                </div>
                <pre className="overflow-x-auto rounded-[4px] bg-charcoal p-4 font-mono text-[12.5px] leading-5 text-[#D6D7DA]">
                  {JSON.stringify({ jsonrpc: "2.0", id: 1, error: { code: -32003, message: shown.refusal } }, null, 2)}
                </pre>
                <p className="cap">The MCP server refuses rather than hides tools: tools/list returns every tool with available: false for this audience.</p>
              </div>
            ) : shown?.error ? (
              <ErrorState error={shown.error} onRetry={() => run(active)} />
            ) : shown?.data ? (
              <div className="grid gap-4">
                <p className="cap">
                  Called as {AUDIENCE_LABEL[String(shown.data.audience)] ?? humanize(String(shown.data.audience))}. Aggregates only.
                </p>
                <ResultView value={shown.data.result} />
              </div>
            ) : activeTool ? (
              <div className="grid gap-3 text-[14px]">
                <p>{activeTool.description}</p>
                <p className="text-secondary">{activeTool.available ? "Run the tool to see the current aggregates." : "This tool is outside your audience. Running it shows the refusal returned to partner systems."}</p>
              </div>
            ) : null}
          </div>
        </section>
      </Container>
    </>
  );
}
