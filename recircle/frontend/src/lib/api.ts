import type {
  Category,
  ChecklistItem,
  CreateReturnBody,
  Customer,
  CustomerProfile,
  Dashboard,
  DecisionBody,
  DoctorReport,
  IngestBatch,
  IngestBatchDetail,
  IngestMode,
  KnowledgeAsset,
  KnowledgeAssetDetail,
  KnowledgeHit,
  LedgerRow,
  OpsBudget,
  PartnerCallResult,
  PartnerTools,
  PromptEntry,
  Evidence,
  Health,
  HumanTask,
  Meta,
  Order,
  Policy,
  PolicyAnswer,
  Product,
  ProductDetail,
  Reason,
  ReturnCase,
  ReturnCaseSummary,
  Scenario,
  Store,
  ValidationResult,
} from "./types";
import type { DemoUser, Session, User } from "./auth";
import { readSession, writeSession } from "./auth";

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8010").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function mediaUrl(path: string | null | undefined): string {
  if (!path) return "";
  if (/^(https?:|data:|blob:)/.test(path)) return path;
  return `${API_BASE}${path.startsWith("/") ? "" : "/"}${path}`;
}

function qs(params: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

function authHeader(): Record<string, string> {
  const s = readSession();
  return s ? { Authorization: `Bearer ${s.token}` } : {};
}

function onUnauthorised() {
  if (typeof window === "undefined") return;
  writeSession(null);
  const here = window.location.pathname + window.location.search;
  if (window.location.pathname !== "/login" && !window.location.pathname.startsWith("/track/")) {
    // Full navigation: this runs outside React, so the router is not available here.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign(`/login?next=${encodeURIComponent(here)}`);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers:
        init?.body instanceof FormData
          ? { ...authHeader(), ...(init?.headers as Record<string, string> | undefined) }
          : { "Content-Type": "application/json", ...authHeader(), ...(init?.headers as Record<string, string> | undefined) },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, `Backend not reachable at ${API_BASE}. Start it with backend/run.sh.`);
  }
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* ignore */
    }
    if (res.status === 401 && !path.startsWith("/api/auth/")) onUnauthorised();
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  login: (username: string, password: string) => post<Session>("/api/auth/login", { username, password }),
  me: () => request<User>("/api/auth/me"),
  demoUsers: () => request<DemoUser[]>("/api/auth/demo-users"),
  health: () => request<Health>("/api/health"),
  meta: () => request<Meta>("/api/meta"),
  stores: () => request<Store[]>("/api/stores"),
  customers: (q = "", limit = 50) => request<Customer[]>(`/api/customers${qs({ q, limit })}`),
  customer: (id: string) => request<CustomerProfile>(`/api/customers/${encodeURIComponent(id)}`),
  orders: (p: { customer_id?: string; q?: string; limit?: number }) => request<Order[]>(`/api/orders${qs(p)}`),
  order: (id: string) => request<Order & { customer: Customer }>(`/api/orders/${encodeURIComponent(id)}`),
  products: (p: { category?: Category | ""; q?: string; limit?: number }) => request<Product[]>(`/api/products${qs(p)}`),
  product: (sku: string) => request<ProductDetail>(`/api/products/${encodeURIComponent(sku)}`),
  reasons: () => request<Reason[]>("/api/reasons"),
  checklist: (category: Category) => request<ChecklistItem[]>(`/api/checklists/${category}`),
  scenarios: () => request<Scenario[]>("/api/scenarios"),
  createReturn: (body: CreateReturnBody) => post<ReturnCase>("/api/returns", body),
  uploadPhoto: (id: string, file: File, label: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("label", label);
    return request<Evidence>(`/api/returns/${encodeURIComponent(id)}/photos`, { method: "POST", body: fd });
  },
  runUrl: (id: string) => `${API_BASE}/api/returns/${encodeURIComponent(id)}/run`,
  assess: (id: string) => post<ReturnCase>(`/api/returns/${encodeURIComponent(id)}/assess`),
  returns: (p: { status?: string; path?: string; category?: string; q?: string; limit?: number }) =>
    request<ReturnCaseSummary[]>(`/api/returns${qs(p)}`),
  returnCase: (id: string) => request<ReturnCase>(`/api/returns/${encodeURIComponent(id)}`),
  addEvidence: (id: string, body: { kind: string; label: string; data: Record<string, unknown>; url?: string }) =>
    post<ReturnCase>(`/api/returns/${encodeURIComponent(id)}/evidence`, body),
  dispute: (id: string, reason: string) => post<ReturnCase>(`/api/returns/${encodeURIComponent(id)}/dispute`, { reason }),
  tasks: (p: { status?: string; role?: string }) => request<HumanTask[]>(`/api/tasks${qs(p)}`),
  decide: (taskId: string, body: DecisionBody) => post<ReturnCase>(`/api/tasks/${encodeURIComponent(taskId)}/decision`, body),
  ask: (question: string, category?: string, assetTypes?: string[]) =>
    post<PolicyAnswer>("/api/policy/ask", { question, category: category || undefined, asset_types: assetTypes?.length ? assetTypes : undefined }),
  policies: (category?: string) => request<Policy[]>(`/api/policies${qs({ category })}`),
  dashboard: () => request<Dashboard>("/api/dashboard"),
  validate: () => post<ValidationResult>("/api/validation/run"),
  reset: () => post<{ ok: boolean }>("/api/demo/reset"),

  // v1.2 gap closure
  partnerTools: (audience?: string) => request<PartnerTools>(`/api/partners/tools${qs({ audience })}`),
  partnerCall: (tool: string, args: Record<string, unknown> = {}, audience?: string) =>
    post<PartnerCallResult>(`/api/partners/call${qs({ audience })}`, { tool, arguments: args }),
  knowledgeAssets: () => request<KnowledgeAsset[]>("/api/knowledge/assets"),
  knowledgeAsset: (id: string) => request<KnowledgeAssetDetail>(`/api/knowledge/assets/${encodeURIComponent(id)}`),
  vectorise: (id: string) => post<KnowledgeAsset>(`/api/knowledge/assets/${encodeURIComponent(id)}/vectorise`),
  knowledgeSearch: (q: string, type?: string) => request<KnowledgeHit[] | { results: KnowledgeHit[] }>(`/api/knowledge/search${qs({ q, type })}`),
  batches: () => request<IngestBatch[]>("/api/data/batches"),
  batch: (id: string) => request<IngestBatchDetail>(`/api/data/batches/${encodeURIComponent(id)}`),
  ingest: (mode: IngestMode) => post<IngestBatch[] | { batches: IngestBatch[] }>("/api/data/ingest", { mode }),
  lineage: (returnId: string) => request<IngestBatch[] | { batches: IngestBatch[] }>(`/api/data/lineage${qs({ return_id: returnId })}`),
  opsBudget: () => request<OpsBudget>("/api/ops/budget"),
  ledger: (p: { agent?: string; mode?: string; limit?: number }) => request<LedgerRow[] | { rows: LedgerRow[] }>(`/api/ops/ledger${qs(p)}`),
  prompts: () => request<PromptEntry[]>("/api/ops/prompts"),
  doctor: (probe = false) => request<DoctorReport>(`/api/ops/doctor${probe ? "?probe=1" : ""}`),
};

/** Download an authenticated file (bearer token in the header) through a blob URL. */
export async function downloadWithAuth(path: string, filename: string): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { headers: authHeader(), cache: "no-store" });
  } catch {
    throw new ApiError(0, `Backend not reachable at ${API_BASE}. Start it with backend/run.sh.`);
  }
  if (!res.ok) {
    if (res.status === 401) onUnauthorised();
    throw new ApiError(res.status, `${res.status} ${res.statusText}`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Accept either a bare array or an `{ <key>: [...] }` envelope. */
export function asList<T>(v: T[] | Record<string, unknown> | null | undefined, ...keys: string[]): T[] {
  if (!v) return [];
  if (Array.isArray(v)) return v;
  for (const k of [...keys, "items", "results", "rows", "data"]) {
    const x = (v as Record<string, unknown>)[k];
    if (Array.isArray(x)) return x as T[];
  }
  return [];
}
