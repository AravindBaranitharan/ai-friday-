import { CheckCircle2, XCircle } from "lucide-react";
import type { AgentRun, Assurance } from "@/lib/types";
import { humanize } from "@/lib/format";
import { ModeBadge } from "./PathBadge";
import { Chip } from "./StatusChip";

function normalise(a: Assurance | null | undefined, run: AgentRun | undefined): Assurance | null {
  if (a && Array.isArray(a.checks)) return a;
  const o = run?.output;
  if (o && Array.isArray(o.checks)) return { passed: !!o.passed, checks: o.checks, reviewer: o.reviewer ?? null, reviewer_note: o.reviewer_note ?? null };
  return null;
}

/** Case workspace panel: deterministic assurance checks plus the second-family reviewer verdict. */
export default function AssurancePanel({ assurance, run }: { assurance: Assurance | null | undefined; run?: AgentRun }) {
  const a = normalise(assurance, run);
  if (!a && !run) return null;
  const failed = a ? a.checks.filter((c) => !c.passed).length : 0;
  const reviewerDisagrees = a?.reviewer && a.reviewer.agrees === false;
  return (
    <section id="assurance" className="panel scroll-mt-20">
      <div className="panel-head">
        <h2>Decision assurance</h2>
        <span className="flex flex-wrap items-center gap-2">
          {run ? <ModeBadge mode={run.mode} /> : null}
          {a ? (
            a.passed && !reviewerDisagrees ? (
              <Chip tone="approved">All checks passed</Chip>
            ) : (
              <Chip tone="review">
                {failed ? `${failed} check${failed > 1 ? "s" : ""} failed` : "Reviewer disagrees"} · HC-CONDITION raised
              </Chip>
            )
          ) : null}
        </span>
      </div>
      <div className="panel-body grid gap-5">
        {!a ? (
          <p className="text-[14px] text-secondary">{run?.summary || "Assurance results are not available for this case version."}</p>
        ) : (
          <>
            <ul className="grid gap-0 text-[14px]">
              {a.checks.map((c) => (
                <li key={c.id} className="flex items-start gap-3 border-b border-rule py-2.5 last:border-0">
                  {c.passed ? (
                    <CheckCircle2 size={16} className="mt-0.5 flex-none text-resale" aria-label="Passed" />
                  ) : (
                    <XCircle size={16} className="mt-0.5 flex-none text-repair" aria-label="Failed" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="text-ink">
                      {c.label || humanize(c.id)} <span className="cap ml-1">{c.id}</span>
                    </p>
                    {c.detail ? <p className="text-[13px] text-secondary">{c.detail}</p> : null}
                  </div>
                  <span className={`text-[12.5px] font-semibold ${c.passed ? "text-resale" : "text-repair"}`}>{c.passed ? "Pass" : "Fail"}</span>
                </li>
              ))}
            </ul>
            <div className="rounded-[8px] border border-rule bg-mist p-4 text-[14px]">
              <p className="field-label mb-1">Second-family model review</p>
              {a.reviewer ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{a.reviewer.model}</span>
                    <Chip>{humanize(a.reviewer.family)} family</Chip>
                    {a.reviewer.agrees ? <Chip tone="approved">Agrees</Chip> : <Chip tone="review">Disagrees</Chip>}
                  </div>
                  {a.reviewer.note ? <p className="mt-2 text-secondary">{a.reviewer.note}</p> : null}
                </>
              ) : (
                <>
                  <p className="text-secondary">Second-family review runs in live mode. Deterministic checks above still apply.</p>
                  {a.reviewer_note ? <p className="cap mt-1">{a.reviewer_note}</p> : null}
                </>
              )}
            </div>
            <p className="cap">Assurance cannot change the recommendation. A failed check or a disagreeing reviewer raises HC-CONDITION for a named person to decide.</p>
          </>
        )}
      </div>
    </section>
  );
}
