"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Grade, HumanTask, ReturnCase, Role, Route } from "@/lib/types";
import { ROLES, ROUTES } from "@/lib/types";
import { ROLE_LABEL, ROUTE_LABEL } from "@/lib/format";

const DEFAULT_NAMES: Record<Role, string> = {
  returns_assessor: "Priya Nair",
  product_safety: "Arjun Mehta",
  merchandising: "Kavya Iyer",
  returns_operations: "Rahul Desai",
  customer_service: "Sneha Kulkarni",
};

export default function DecisionForm({
  task,
  blockedRoutes = [],
  proposedRoute,
  proposedGrade,
  onDone,
  compact = false,
}: {
  task: HumanTask;
  blockedRoutes?: Route[];
  proposedRoute?: Route | null;
  proposedGrade?: Grade | null;
  onDone: (c: ReturnCase) => void;
  compact?: boolean;
}) {
  const initialRoute = proposedRoute ?? task.proposed_route ?? null;
  const [role, setRole] = useState<Role>(task.role);
  const [approver, setApprover] = useState(DEFAULT_NAMES[task.role] ?? "");
  const [decision, setDecision] = useState<"approve" | "amend" | "reject">("approve");
  const [route, setRoute] = useState<Route | "">(initialRoute && !blockedRoutes.includes(initialRoute) ? initialRoute : "");
  const [grade, setGrade] = useState<Grade | "">(proposedGrade ?? task.grade ?? "");
  const [reason, setReason] = useState("");
  const [testPassed, setTestPassed] = useState<"" | "pass" | "fail">("");
  const [testNotes, setTestNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const isSafety = task.checkpoint === "HC-SAFETY";
  const idp = `t-${task.id}`;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (!approver.trim()) return setErr("Enter the approver name. Every decision is bound to a named person.");
    if (decision !== "approve" && !reason.trim()) return setErr("Give a reason when amending or rejecting.");
    if (isSafety && !testPassed) return setErr("Record the physical or functional test result.");
    setBusy(true);
    try {
      const c = await api.decide(task.id, {
        decision,
        route: route || null,
        grade: grade || null,
        reason: reason.trim() || (decision === "approve" ? "Agree with AI recommendation and evidence." : ""),
        approver: approver.trim(),
        role,
        ...(isSafety ? { test_result: { passed: testPassed === "pass", notes: testNotes } } : {}),
      });
      onDone(c);
    } catch (e2) {
      if (e2 instanceof ApiError && e2.status === 409) {
        setErr(`Not saved. The safety gate blocks this route for this item (${e2.message}). Choose an eligible route.`);
      } else {
        setErr(e2 instanceof Error ? e2.message : String(e2));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className={`grid gap-3 ${compact ? "" : "rounded-[8px] border border-rule bg-mist p-4"}`}>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <div className="field">
          <label htmlFor={`${idp}-role`}>Role</label>
          <select id={`${idp}-role`} className="select" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${idp}-name`}>Approver name</label>
          <input id={`${idp}-name`} className="input" value={approver} onChange={(e) => setApprover(e.target.value)} />
        </div>
        <fieldset className="field">
          <legend className="field-label mb-1">Decision</legend>
          <div className="flex gap-1 rounded-full border border-rule bg-white p-0.5">
            {(["approve", "amend", "reject"] as const).map((d) => (
              <label key={d} className={`flex-1 cursor-pointer rounded-full px-3 py-1.5 text-center text-[13.5px] ${decision === d ? "bg-charcoal text-white" : "text-ink"}`}>
                <input type="radio" name={`${idp}-dec`} className="sr-only" checked={decision === d} onChange={() => setDecision(d)} />
                {d === "approve" ? "Approve" : d === "amend" ? "Amend" : "Reject"}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="field">
          <label htmlFor={`${idp}-route`}>Route</label>
          <select id={`${idp}-route`} className="select" value={route} onChange={(e) => setRoute(e.target.value as Route)}>
            <option value="">No route change</option>
            {ROUTES.map((r) => (
              <option key={r} value={r} disabled={blockedRoutes.includes(r)}>
                {ROUTE_LABEL[r]}
                {blockedRoutes.includes(r) ? " (blocked by safety gate)" : ""}
                {r === initialRoute ? " (AI proposal)" : ""}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${idp}-grade`}>Grade</label>
          <select id={`${idp}-grade`} className="select" value={grade} onChange={(e) => setGrade(e.target.value as Grade)}>
            <option value="">Keep</option>
            {(["A", "B", "C", "D"] as Grade[]).map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </div>
        {isSafety ? (
          <fieldset className="field">
            <legend className="field-label mb-1">Test result</legend>
            <div className="flex gap-2">
              {(["pass", "fail"] as const).map((v) => (
                <label key={v} className={`flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-[4px] border px-3 py-2 text-[13.5px] ${testPassed === v ? (v === "pass" ? "border-resale bg-resale-tint text-resale" : "border-blocked bg-blocked-tint text-blocked") : "border-[#a9abb2] bg-white"}`}>
                  <input type="radio" name={`${idp}-test`} className="sr-only" checked={testPassed === v} onChange={() => setTestPassed(v)} />
                  {v === "pass" ? "Passed" : "Failed"}
                </label>
              ))}
            </div>
          </fieldset>
        ) : null}
      </div>
      {isSafety ? (
        <div className="field">
          <label htmlFor={`${idp}-tn`}>Test notes</label>
          <input id={`${idp}-tn`} className="input" value={testNotes} onChange={(e) => setTestNotes(e.target.value)} placeholder="e.g. Powered on, charged to 80%, all buttons respond" />
        </div>
      ) : null}
      <div className="field">
        <label htmlFor={`${idp}-reason`}>Reason</label>
        <textarea id={`${idp}-reason`} className="textarea !min-h-[60px]" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={decision === "approve" ? "Optional when approving" : "Required: why you differ from the AI proposal"} />
      </div>
      {err ? (
        <p role="alert" className="rounded-[4px] border border-blocked bg-blocked-tint px-3 py-2 text-[13.5px] text-blocked">
          {err}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
          {busy ? "Recording decision…" : "Record decision"}
        </button>
        <span className="cap">Bound to case version and written to the audit trail.</span>
      </div>
    </form>
  );
}
