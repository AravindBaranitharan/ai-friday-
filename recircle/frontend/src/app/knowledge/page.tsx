"use client";
import { useState } from "react";
import { RefreshCw, Search } from "lucide-react";
import { api, asList } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import type { KnowledgeAsset, KnowledgeHit } from "@/lib/types";
import { assetTypeLabel, dateTime, humanize, num } from "@/lib/format";
import PageHeader, { Container } from "@/components/PageHeader";
import KpiTile from "@/components/KpiTile";
import Drawer from "@/components/Drawer";
import { Chip } from "@/components/StatusChip";
import { EmptyState, ErrorState, LoadingBlock } from "@/components/States";

const STAGES = ["queued", "generated", "vectorised"] as const;

function assetLabel(a: Pick<KnowledgeAsset, "id" | "type">) {
  return a.id?.startsWith("KA-") ? assetTypeLabel(a.id) : assetTypeLabel(a.type);
}

/** queued → generated → vectorised, as three connected steps. */
function StatusPipeline({ status }: { status: string }) {
  const at = STAGES.indexOf(status as (typeof STAGES)[number]);
  return (
    <ol className="flex items-center gap-0" aria-label={`Status ${humanize(status)}`}>
      {STAGES.map((s, i) => {
        const done = at >= i;
        const current = at === i;
        return (
          <li key={s} className="flex items-center">
            {i > 0 ? <span className={`h-px w-4 ${done ? "bg-charcoal" : "bg-border-dark"}`} aria-hidden /> : null}
            <span
              className={`whitespace-nowrap rounded-full border px-2 py-px text-[11.5px] leading-[17px] ${
                current ? (s === "vectorised" ? "border-charcoal bg-charcoal text-white" : "border-tcs-blue bg-tcs-blue-tint text-tcs-blue") : done ? "border-charcoal text-charcoal" : "border-dashed border-border-dark text-secondary"
              }`}
            >
              {humanize(s)}
            </span>
          </li>
        );
      })}
      {at < 0 ? <Chip>{humanize(status)}</Chip> : null}
    </ol>
  );
}

export default function KnowledgePage() {
  const { user } = useAuth();
  const assets = useApi(() => api.knowledgeAssets(), []);
  const [openId, setOpenId] = useState<string | null>(null);
  const detail = useApi(() => (openId ? api.knowledgeAsset(openId) : Promise.resolve(null)), [openId]);
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [hits, setHits] = useState<{ q: string; rows: KnowledgeHit[] } | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchErr, setSearchErr] = useState<string | null>(null);
  const [vecBusy, setVecBusy] = useState(false);
  const [vecErr, setVecErr] = useState<string | null>(null);

  const list = assets.data ?? [];
  const types = [...new Map(list.map((a) => [a.type, a])).values()];
  const totalChunks = list.reduce((s, a) => s + (a.chunk_count ?? 0), 0);
  const vectorised = list.filter((a) => a.status === "vectorised").length;

  const search = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    setSearching(true);
    setSearchErr(null);
    try {
      const r = await api.knowledgeSearch(q.trim(), type || undefined);
      setHits({ q: q.trim(), rows: asList<KnowledgeHit>(r, "results", "hits", "chunks") });
    } catch (err) {
      setSearchErr(err instanceof Error ? err.message : String(err));
    } finally {
      setSearching(false);
    }
  };

  const revectorise = async (id: string) => {
    setVecBusy(true);
    setVecErr(null);
    try {
      await api.vectorise(id);
      assets.reload();
      detail.reload();
    } catch (err) {
      setVecErr(err instanceof Error ? err.message : String(err));
    } finally {
      setVecBusy(false);
    }
  };

  const d = detail.data;

  return (
    <>
      <PageHeader
        eyebrow="Platform"
        title="Knowledge base"
        lede="Six knowledge assets are generated, chunked and embedded into Postgres with pgvector. The policy assistant and agents search all of them; every answer cites the asset it came from."
      >
        {assets.data ? (
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
            <KpiTile dark label="Knowledge assets" value={num(list.length)} />
            <KpiTile dark label="Vectorised" value={`${num(vectorised)} of ${num(list.length)}`} />
            <KpiTile dark label="Chunks embedded" value={num(totalChunks)} sub={list.some((a) => a.embedding_space === "hashed") ? "384-dim, local hashed embedding" : "384-dimension vectors"} />
            <KpiTile dark label="Asset types" value={num(types.length)} />
          </div>
        ) : null}
      </PageHeader>
      <Container className="grid gap-6 py-8">
        <section className="panel">
          <div className="panel-head">
            <h2>Assets</h2>
            <span className="cap">Select an asset to read its chunks</span>
          </div>
          {assets.error ? (
            <div className="p-4">
              <ErrorState error={assets.error} onRetry={assets.reload} />
            </div>
          ) : !assets.data ? (
            <div className="p-5">
              <LoadingBlock rows={6} />
            </div>
          ) : !list.length ? (
            <div className="p-5">
              <EmptyState title="No knowledge assets yet">Assets appear here once they are queued for generation.</EmptyState>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th>Asset</th>
                    <th>Type</th>
                    <th>Version</th>
                    <th>Status</th>
                    <th className="n">Chunks</th>
                    <th>Source</th>
                    <th>Vectorised</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((a) => (
                    <tr key={a.id} className="cursor-pointer" onClick={() => setOpenId(a.id)}>
                      <td>
                        <button type="button" className="text-left font-semibold text-tcs-blue hover:underline" onClick={() => setOpenId(a.id)}>
                          {a.title || assetLabel(a)}
                        </button>
                        <span className="cap block font-mono">{a.id}</span>
                      </td>
                      <td>{humanize(a.type)}</td>
                      <td>
                        <Chip>{a.version}</Chip>
                      </td>
                      <td>
                        <StatusPipeline status={String(a.status)} />
                      </td>
                      <td className="n">{num(a.chunk_count)}</td>
                      <td className="max-w-[220px] truncate text-secondary" title={a.source}>
                        {a.source || "–"}
                      </td>
                      <td className="whitespace-nowrap text-secondary">{dateTime(a.vectorised_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Semantic search</h2>
            <span className="cap">Top 8 chunks by cosine similarity</span>
          </div>
          <div className="panel-body grid gap-4">
            <form className="flex flex-wrap items-end gap-3" onSubmit={search}>
              <div className="field min-w-[260px] flex-1">
                <label htmlFor="kq">Query</label>
                <input id="kq" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Who pays if a parcel is damaged in transit?" />
              </div>
              <div className="field w-[240px]">
                <label htmlFor="kt">Asset type</label>
                <select id="kt" className="select" value={type} onChange={(e) => setType(e.target.value)}>
                  <option value="">All assets</option>
                  {types.map((a) => (
                    <option key={a.type} value={a.type}>
                      {assetLabel(a)}
                    </option>
                  ))}
                </select>
              </div>
              <button className="btn btn-primary" disabled={searching || !q.trim()}>
                <Search size={16} aria-hidden /> {searching ? "Searching…" : "Search"}
              </button>
            </form>
            {searchErr ? <ErrorState error={searchErr} /> : null}
            {searching ? (
              <LoadingBlock rows={4} />
            ) : hits ? (
              hits.rows.length ? (
                <ul className="grid gap-3 md:grid-cols-2">
                  {hits.rows.map((h, i) => (
                    <li key={h.chunk_id ?? `${h.asset_id}-${h.seq ?? i}`} className="rounded-[8px] border border-rule border-l-[3px] border-l-tcs-blue p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        {h.id ? <span className="font-semibold">{h.id}</span> : null}
                        <Chip tone="info" title={h.asset_id}>
                          {assetTypeLabel(h.asset_id)}
                        </Chip>
                        {h.seq !== undefined ? <span className="cap">chunk {h.seq}</span> : null}
                        <span className="cap ml-auto">Similarity {Number(h.score ?? 0).toFixed(2)}</span>
                      </div>
                      {h.title ? <p className="mt-1 font-head text-[15px] text-black">{h.title}</p> : null}
                      <p className="mt-1 line-clamp-5 text-[13px] leading-5 text-secondary">{h.text}</p>
                      <div className="mt-2 h-1 rounded bg-track">
                        <i className="block h-full rounded bg-tcs-blue" style={{ width: `${Math.max(0, Math.min(1, Number(h.score ?? 0))) * 100}%` }} />
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState title="No matching chunks">Try a broader query or search all assets.</EmptyState>
              )
            ) : null}
          </div>
        </section>
      </Container>

      <Drawer
        open={!!openId}
        onClose={() => setOpenId(null)}
        eyebrow={openId ?? undefined}
        title={d?.title || (openId ? assetTypeLabel(openId) : "")}
        actions={
          user?.role === "admin" && openId ? (
            <button className="btn btn-dark btn-sm" onClick={() => revectorise(openId)} disabled={vecBusy}>
              <RefreshCw size={14} aria-hidden className={vecBusy ? "animate-spin" : ""} /> {vecBusy ? "Embedding…" : "Re-vectorise"}
            </button>
          ) : null
        }
      >
        {detail.error ? (
          <ErrorState error={detail.error} onRetry={detail.reload} />
        ) : !d ? (
          <LoadingBlock rows={8} />
        ) : (
          <div className="grid gap-5">
            {vecErr ? <ErrorState error={vecErr} /> : null}
            {d.description ? <p className="text-[14px] text-secondary">{d.description}</p> : null}
            <dl className="kv">
              <dt>Type</dt>
              <dd>{humanize(d.type)}</dd>
              <dt>Version</dt>
              <dd>{d.version}</dd>
              <dt>Status</dt>
              <dd>
                <StatusPipeline status={String(d.status)} />
              </dd>
              <dt>Source</dt>
              <dd className="break-words">{d.source || "–"}</dd>
              <dt>Created</dt>
              <dd>{dateTime(d.created_at)}</dd>
              <dt>Vectorised</dt>
              <dd>
                {dateTime(d.vectorised_at)}
                {d.vectorised_chunks !== undefined ? ` · ${num(d.vectorised_chunks)} of ${num(d.chunk_count)} chunks` : ""}
              </dd>
              {d.embedding_space ? (
                <>
                  <dt>Embedding</dt>
                  <dd>{d.embedding_space === "hashed" ? "Local 384-dim hashed embedding (fallback)" : d.embedding_space}</dd>
                </>
              ) : null}
            </dl>
            <div>
              <p className="field-label mb-2">
                Chunks <span className="cap font-normal">({num(d.chunks?.length ?? d.chunk_count)})</span>
              </p>
              <ol className="grid gap-2">
                {(d.chunks ?? []).map((c, i) => (
                  <li key={c.id ?? `${c.seq}-${i}`} className="rounded-[4px] border border-rule p-3 text-[13.5px] leading-5">
                    <span className="cap mb-1 block">
                      Chunk {c.seq}
                      {c.ref ? ` · ${c.ref}` : ""}
                      {c.category ? ` · ${humanize(c.category)}` : ""}
                      {c.batch_id ? ` · batch ${c.batch_id}` : ""}
                      {c.vectorised === false ? " · not vectorised" : ""}
                    </span>
                    {c.title ? <span className="mb-1 block font-semibold text-black">{c.title}</span> : null}
                    <span className="whitespace-pre-line">{c.text}</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        )}
      </Drawer>
    </>
  );
}
