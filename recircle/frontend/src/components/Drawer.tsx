"use client";
import { useEffect } from "react";
import { X } from "lucide-react";

/** Right-hand detail drawer. Escape or the backdrop closes it. */
export default function Drawer({
  open,
  title,
  eyebrow,
  onClose,
  children,
  actions,
}: {
  open: boolean;
  title: React.ReactNode;
  eyebrow?: string;
  onClose: () => void;
  children: React.ReactNode;
  actions?: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : undefined}>
      <button className="absolute inset-0 bg-black/40" aria-label="Close" onClick={onClose} />
      <div className="enter relative flex h-full w-full max-w-[640px] flex-col bg-white shadow-[var(--shadow-overlay)]">
        <div className="flex items-start gap-3 bg-black px-6 py-5 text-white">
          <div className="min-w-0 flex-1">
            {eyebrow ? <p className="text-[12px] uppercase tracking-[.06em] text-grey">{eyebrow}</p> : null}
            <h2 className="text-[22px] leading-8 text-white">{title}</h2>
          </div>
          {actions}
          <button className="rounded-full border border-graphite p-1.5 text-white hover:border-grey" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-6 py-5" data-lenis-prevent>
          {children}
        </div>
      </div>
    </div>
  );
}
