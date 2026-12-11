// Types mirror recircle/docs/API_CONTRACT.md (v1). Do not rename fields.
export type Money = number;
export type Category = "apparel" | "small_electronics" | "homeware" | "personal_care";
export type Channel = "store" | "ecommerce";
export type Path = "standard" | "agentic" | "specialist";
export type Route = "resale" | "repair" | "supplier_return" | "recycle";
export type Grade = "A" | "B" | "C" | "D";
export type CaseStatus =
  | "registered"
  | "evaluating"
  | "awaiting_evidence"
  | "awaiting_approval"
  | "on_hold"
  | "approved"
  | "executing"
  | "completed";
export type RefundStatus = "pending_policy_check" | "eligible" | "issued" | "referred_to_customer_service";
export type AgentId =
  | "orchestrator"
  | "customer_order"
  | "product_inspection"
  | "safety_compliance"
  | "recovery_value"
  | "recovery_routing"
  | "customer_experience"
  | "router"
  | "safety_gate"
  | "refund_policy"
  | "decision_assurance";
export type Checkpoint = "HC-CONDITION" | "HC-SAFETY" | "HC-DISPOSITION" | "HC-DISPUTE";
export type Role = "returns_assessor" | "product_safety" | "merchandising" | "returns_operations" | "customer_service";
export type Mode = "live" | "fallback" | "deterministic" | "budget_blocked";

export const ROUTES: Route[] = ["resale", "repair", "supplier_return", "recycle"];
export const CATEGORIES: Category[] = ["apparel", "small_electronics", "homeware", "personal_care"];
export const PATHS: Path[] = ["standard", "agentic", "specialist"];
export const ROLES: Role[] = ["returns_assessor", "product_safety", "merchandising", "returns_operations", "customer_service"];
export const STATUSES: CaseStatus[] = [
  "registered",
  "evaluating",
  "awaiting_evidence",
  "awaiting_approval",
  "on_hold",
  "approved",
  "executing",
  "completed",
];

export interface Store {
  id: string;
  name: string;
  city: string;
  region: string;
  type: "store" | "returns_centre" | "ecommerce";
}

export interface Customer {
  id: string;
  name: string;
  email: string;
  phone: string;
  city: string;
  loyalty_tier: "Blue" | "Silver" | "Gold" | "Platinum";
  joined_at: string;
  orders_count: number;
  returns_count: number;
  return_rate: number;
  lifetime_value: Money;
}

export interface Product {
  sku: string;
  name: string;
  category: Category;
  subcategory: string;
  brand: string;
  price: Money;
  unit_cost: Money;
  supplier_id: string;
  supplier_name: string;
  is_premium: boolean;
  hygiene_sensitive: boolean;
  requires_functional_test: boolean;
  has_battery: boolean;
  warranty_months: number;
  image: string;
  description: string;
}

export interface ProductDetail extends Product {
  return_stats: {
    returns: number;
    top_reasons: { reason: string; count: number }[];
    route_mix: Partial<Record<Route, number>>;
  };
}

export interface OrderLine {
  id: string;
  sku: string;
  product_name: string;
  category: Category;
  qty: number;
  unit_price: Money;
  returnable: boolean;
  return_id: string | null;
}

export interface Order {
  id: string;
  customer_id: string;
  store_id: string;
  store_name: string;
  channel: Channel;
  order_date: string;
  total: Money;
  payment_method: "UPI" | "Card" | "Cash" | "Wallet";
  status: "completed" | "partially_returned" | "returned";
  lines: OrderLine[];
}

export interface Evidence {
  id: string;
  kind: "photo" | "checklist" | "note" | "test_result" | "declaration";
  label: string;
  url?: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: Record<string, any>;
  version: number;
  created_by: string;
  created_at: string;
}

export interface AgentRun {
  id: string;
  agent: AgentId;
  step: number;
  title: string;
  summary: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  output: Record<string, any>;
  mode: Mode;
  model: string | null;
  tokens_in: number;
  tokens_out: number;
  latency_ms: number;
  cost_usd: number;
  started_at: string;
}

export interface RouteValuation {
  route: Route;
  eligible: boolean;
  blocked_reason: string | null;
  gross_value: Money;
  repair_cost: Money;
  handling_cost: Money;
  logistics_cost: Money;
  supplier_credit: Money;
  net_value: Money;
  carbon_saved_kg: number;
  workings: string;
  rank: number | null;
}

export interface HumanTask {
  id: string;
  return_id: string;
  checkpoint: Checkpoint;
  role: Role;
  title: string;
  reason: string;
  status: "open" | "done";
  created_at: string;
  due_at: string;
  product_name: string;
  category: Category;
  path: Path;
  proposed_route: Route | null;
  grade: Grade | null;
  confidence: number | null;
}

export interface Approval {
  id: string;
  task_id: string;
  checkpoint: Checkpoint;
  role: Role;
  approver: string;
  decision: "approve" | "amend" | "reject";
  route: Route | null;
  grade: Grade | null;
  reason: string;
  ai_proposed_route: Route | null;
  overrode_ai: boolean;
  case_version: number;
  valid?: boolean; // additive: false once new evidence invalidates the approval
  created_at: string;
}

export interface RefundCase {
  id: string;
  amount: Money;
  status: RefundStatus;
  policy_ref: string;
  decided_by: string;
  note: string;
}

export interface Message {
  id: string;
  audience: "customer" | "supplier" | "internal";
  channel: "email" | "sms" | "portal";
  subject: string;
  body: string;
  status: "draft" | "sent";
  created_at: string;
}

export interface AuditEvent {
  id: number;
  ts: string;
  actor: string;
  actor_type: "agent" | "human" | "system";
  event: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  detail: Record<string, any>;
}

export interface ReturnCaseSummary {
  id: string;
  created_at: string;
  updated_at: string;
  status: CaseStatus;
  path: Path | null;
  channel: Channel;
  customer_id: string;
  customer_name: string;
  sku: string;
  product_name: string;
  category: Category;
  price: Money;
  store_id: string;
  store_name: string;
  reason_code: string;
  reason_text: string;
  grade: Grade | null;
  confidence: number | null;
  proposed_route: Route | null;
  final_route: Route | null;
  refund_status: RefundStatus;
  open_tasks: number;
  case_version: number;
}

export interface PolicyRule {
  id: string;
  text: string;
  version: string;
}

export interface ExecutionAction {
  system: string;
  action: string;
  reference: string;
  status: "simulated";
}

export interface ReturnCase extends ReturnCaseSummary {
  customer: Customer;
  order: Order;
  product: Product;
  store: Store;
  evidence: Evidence[];
  evidence_complete: boolean;
  missing_evidence: string[];
  router: { path: Path; rule_id: string; reasons: string[] } | null;
  safety: {
    blocked_routes: Route[];
    required_checks: string[];
    rules_applied: PolicyRule[];
    quarantine: boolean;
  } | null;
  valuations: RouteValuation[];
  recommendation: { route: Route; location: string; rationale: string; confidence: number } | null;
  agent_runs: AgentRun[];
  tasks: HumanTask[];
  approvals: Approval[];
  refund: RefundCase;
  messages: Message[];
  execution: { route: Route; actions: ExecutionAction[] } | null;
  audit: AuditEvent[];
  /** v1.2 (G7): null until the assurance step has run. Optional so older payloads still type-check. */
  assurance?: Assurance | null;
}

export interface AssuranceCheck {
  id: string;
  label: string;
  passed: boolean;
  detail: string;
}

export interface Assurance {
  passed: boolean;
  checks: AssuranceCheck[];
  reviewer: { model: string; family: string; agrees: boolean; note: string } | null;
  /** Why the reviewer did not run (fallback mode, same family). */
  reviewer_note?: string | null;
}

export interface Health {
  ok: boolean;
  db: boolean;
  mode: "live" | "fallback";
  model: string | null;
}

export interface Meta {
  app: string;
  mode: "live" | "fallback";
  models: { text: string; vision: string; embed: string };
  counts: { customers: number; products: number; orders: number; returns: number; policies: number };
  budget: { spent_usd: number; limit_usd: number };
}

export interface CustomerProfile {
  customer: Customer;
  orders: Order[];
  returns: ReturnCaseSummary[];
  timeline: { ts: string; type: "order" | "return" | "refund" | "message"; label: string; ref: string }[];
}

export interface Reason {
  code: string;
  label: string;
  categories: Category[];
}

export interface ChecklistItem {
  id: string;
  label: string;
  required: boolean;
  kind: "bool" | "select" | "text";
  options?: string[];
}

export interface ScenarioPhoto {
  label: string;
  url: string;
  findings: string[];
}

export interface Scenario {
  id: string;
  title: string;
  description: string;
  category: Category;
  expected_path: Path;
  expected_route: Route;
  order_id: string;
  line_id: string;
  reason_code: string;
  reason_text: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  checklist: Record<string, any>;
  notes: string;
  photos: ScenarioPhoto[];
  declarations?: Record<string, boolean>;
  sku?: string;
}

export interface CreateReturnBody {
  order_id: string;
  line_id: string;
  channel: Channel;
  store_id: string;
  reason_code: string;
  reason_text: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  checklist: Record<string, any>;
  notes: string;
  photos: { label: string; url: string; findings?: string[] }[];
  declarations: Record<string, boolean>;
}

export interface DecisionBody {
  decision: "approve" | "amend" | "reject";
  route?: Route | null;
  grade?: Grade | null;
  reason: string;
  approver: string;
  role: Role;
  test_result?: { passed: boolean; notes: string };
}

export interface PolicyCitation {
  id: string;
  title: string;
  version: string;
  excerpt: string;
  score: number;
  asset_id?: string;
  asset_type?: string;
}

export interface PolicyAnswer {
  answer: string;
  citations: PolicyCitation[];
  mode: Mode;
}

export interface Policy {
  id: string;
  category: Category | string;
  title: string;
  text: string;
  version: string;
  effective_date: string;
}

export interface Dashboard {
  kpis: {
    returns_week: number;
    evidence_complete_rate: number;
    assessor_agreement: number;
    recovery_value_inr: Money;
    recovery_uplift_pct: number;
    unnecessary_disposal_rate: number;
    repeat_inspection_rate: number;
    disputes_per_1000: number;
    traceability_rate: number;
    unsafe_resale: number;
    avg_cycle_hours: number;
    ai_override_rate: number;
  };
  by_path: Partial<Record<Path, number>>;
  by_route: Partial<Record<Route, number>>;
  by_category: { category: Category; returns: number; recovery_value: Money; agreement: number }[];
  trend: { week: string; returns: number; recovery_value: Money; agreement: number }[];
  by_store: { store_id: string; store_name: string; returns: number; agreement: number; evidence_complete_rate: number }[];
  model_usage: { calls: number; tokens: number; cost_usd: number; live_calls: number; fallback_calls: number };
  queue: { open_tasks: number; by_role: Partial<Record<Role, number>>; oldest_hours: number };
}

export interface ValidationResult {
  ran_at: string;
  cases: {
    scenario_id: string;
    title: string;
    expected_path: Path;
    actual_path: Path | null;
    expected_route: Route;
    actual_route: Route | null;
    safety_ok: boolean;
    pass: boolean;
  }[];
  summary: { total: number; passed: number; routing_accuracy: number; unsafe_resale: number; mode: string };
}

export type RunEvent =
  | { type: "start"; case_id: string; case_version: number }
  | { type: "agent_start"; agent: AgentId; title: string; step: number }
  | { type: "agent_done"; agent: AgentId; run: AgentRun }
  | { type: "checkpoint"; task: HumanTask }
  | { type: "status"; status: CaseStatus }
  | { type: "complete"; case: ReturnCase }
  | { type: "error"; message: string };

/* ---------- v1.2 gap closure (BUILD_PLAN_GAP_CLOSURE.md G1–G8) ---------- */

export type Audience = "retailer" | "3pl" | "insurer" | "regulator";
export const AUDIENCES: Audience[] = ["retailer", "3pl", "insurer", "regulator"];

export interface ToolSchemaProp {
  type?: string;
  enum?: string[];
  minimum?: number;
  maximum?: number;
  default?: string | number;
}

export interface PartnerTool {
  name: string;
  description: string;
  available: boolean;
  audiences?: string[];
  inputSchema?: { type?: string; properties?: Record<string, ToolSchemaProp> };
}

export interface PartnerTools {
  audience: Audience | string;
  tools: PartnerTool[];
}

export interface PartnerCallResult {
  audience: Audience | string;
  tool: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  result: any;
}

export type KnowledgeStatus = "queued" | "generated" | "vectorised";

export interface KnowledgeAsset {
  id: string;
  type: string;
  title: string;
  version: string;
  status: KnowledgeStatus | string;
  source: string;
  chunk_count: number;
  created_at: string;
  vectorised_at: string | null;
  description?: string;
  vectorised_chunks?: number;
  embedding_space?: string;
  generated_at?: string | null;
}

export interface KnowledgeChunk {
  id?: number | string;
  seq: number;
  text: string;
  batch_id?: string | null;
  ref?: string;
  title?: string;
  category?: string;
  vectorised?: boolean;
}

export interface KnowledgeAssetDetail extends KnowledgeAsset {
  chunks: KnowledgeChunk[];
}

export interface KnowledgeHit {
  id?: string;
  chunk_id?: string;
  category?: string;
  asset_id: string;
  asset_type?: string;
  title?: string;
  seq?: number;
  text: string;
  score: number;
}

export type IngestMode = "sample_1m" | "historic_1y" | "microbatch_nrt";

export interface IngestBatch {
  batch_id: string;
  mode: IngestMode | string;
  status: string;
  source: string;
  rows_staged: number;
  rows_published: number;
  rows_rejected: number;
  started_at: string;
  finished_at: string | null;
  sha1: string;
  duration_ms?: number;
  triggered_by?: string;
  window_start?: string;
  window_end?: string;
}

export interface StagedRow {
  id: number | string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  payload: Record<string, any>;
  valid: boolean;
  error: string | null;
}

export interface IngestBatchDetail extends IngestBatch {
  staged_sample?: StagedRow[];
  rejected_rows?: StagedRow[];
  /** plan name; the API returns rejected_rows */
  rejected_sample?: StagedRow[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  lineage?: Record<string, any>;
}

export interface BudgetEnvelope {
  name: string;
  limit_usd: number;
  spent_usd: number;
  remaining_usd: number;
  spendable: boolean;
}

export interface BlockedCall {
  ts?: string;
  agent?: string;
  envelope?: string;
  estimate_usd?: number;
  reason?: string;
  blocked_reason?: string;
  return_id?: string | null;
}

export interface OpsBudget {
  limit_usd: number;
  spent_usd?: number;
  safety_factor?: number;
  envelopes: BudgetEnvelope[];
  blocked_calls: number | BlockedCall[];
  recent_blocked?: BlockedCall[];
}

export interface LedgerRow {
  id: number | string;
  ts: string;
  return_id: string | null;
  agent: string;
  prompt_id: string | null;
  prompt_version: string | null;
  template_sha256: string | null;
  git_commit: string | null;
  model: string | null;
  model_family: string | null;
  mode: Mode | string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  retries: number;
  schema_ok: boolean | null;
  repaired: boolean | null;
  envelope: string | null;
  blocked_reason: string | null;
  error?: string | null;
}

export interface PromptEntry {
  id: string;
  version: string;
  sha256: string;
  agent: string;
  path: string;
  text: string;
}

export type DoctorStatus = "pass" | "warn" | "fail" | "skip";

export interface DoctorReport {
  mode: string;
  base_url_set: boolean;
  key_set: boolean;
  models?: Record<string, string>;
  families?: Record<string, string>;
  checks: { id: string; label: string; status: DoctorStatus | string; detail: string }[];
}
