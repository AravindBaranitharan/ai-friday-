"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ChevronDown, LogOut, Menu, X } from "lucide-react";
import { isPartnerRole, PLATFORM_ROLES, RETAILER_PARTNER_VIEW, useAuth, USER_ROLE_LABEL, type User } from "@/lib/auth";
import { api } from "@/lib/api";
import type { Meta } from "@/lib/types";
import { usd } from "@/lib/format";

const NAV: { href: string; label: string; show?: (u: User) => boolean }[] = [
  { href: "/", label: "Overview" },
  { href: "/returns/new", label: "Returns desk", show: (u) => u.can_create_returns },
  { href: "/returns", label: "Cases" },
  { href: "/review", label: "Review queue" },
  { href: "/customers", label: "Customers" },
  { href: "/products", label: "Products" },
  { href: "/policy", label: "Policy assistant" },
  { href: "/insights", label: "Insights" },
  { href: "/partners", label: "Partners", show: (u) => RETAILER_PARTNER_VIEW.includes(u.role) || u.role === "supplier" },
];

/** Secondary "Platform" group (v1.2): knowledge, data and model operations. */
const PLATFORM: { href: string; label: string; sub: string }[] = [
  { href: "/knowledge", label: "Knowledge base", sub: "Assets and vector search" },
  { href: "/data-platform", label: "Data platform", sub: "Ingest batches and lineage" },
  { href: "/ops", label: "Model operations", sub: "Budget, prompt ledger, gateway" },
];

export default function TopBar() {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const nav = !user
    ? []
    : user.role === "customer"
      ? [{ href: "/my-returns", label: "My returns" }]
      : isPartnerRole(user.role)
        ? [{ href: "/partners", label: "Partner insights" }]
        : NAV.filter((n) => !n.show || n.show(user));
  const platform = user && PLATFORM_ROLES.includes(user.role) ? PLATFORM : [];
  const [platOpen, setPlatOpen] = useState(false);
  const platRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!platOpen) return;
    const onDown = (e: MouseEvent) => {
      if (platRef.current && !platRef.current.contains(e.target as Node)) setPlatOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setPlatOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [platOpen]);
  const signOut = () => {
    setOpen(false);
    logout(); // AuthGate redirects to /login on protected routes
  };
  const [meta, setMeta] = useState<Meta | null>(null);
  const [down, setDown] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () =>
      api
        .meta()
        .then((m) => {
          if (!alive) return;
          setMeta(m);
          setDown(false);
        })
        .catch(() => alive && setDown(true));
    load();
    const t = setInterval(load, 20000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  const isActive = (href: string) =>
    href === "/" ? pathname === "/" : href === "/returns" ? pathname === "/returns" || (/^\/returns\/(?!new)/.test(pathname)) : pathname.startsWith(href);

  if (pathname === "/login") return null;

  if (pathname.startsWith("/track")) {
    return (
      <header className="border-b border-rule bg-white">
        <div className="mx-auto flex h-14 max-w-[960px] items-center justify-between px-4">
          <span className="font-head text-[18px] text-black">ReCircle AI</span>
          {user ? (
            <span className="flex items-center gap-3 text-[13px]">
              {user.role === "customer" ? (
                <Link href="/my-returns" className="text-tcs-blue hover:underline">
                  My returns
                </Link>
              ) : null}
              <span className="hidden text-secondary sm:inline">{user.name}</span>
              <button className="btn btn-secondary btn-sm" onClick={signOut}>
                Sign out
              </button>
            </span>
          ) : (
            <span className="cap">Return status</span>
          )}
        </div>
      </header>
    );
  }

  return (
    <header className="sticky top-0 z-40 bg-black text-white">
      <div className="mx-auto flex h-14 max-w-[1360px] items-center gap-4 px-4 md:px-8">
        <Link href={user?.home ?? "/"} className="whitespace-nowrap font-head text-[19px] leading-none tracking-[.01em] text-white">
          ReCircle AI
        </Link>
        <nav aria-label="Main" className="hidden flex-1 items-center gap-0.5 xl:flex">
          {nav.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className={`relative whitespace-nowrap px-2 py-4 text-[13.5px] leading-5 transition-colors ${isActive(n.href) ? "text-white" : "text-grey hover:text-white"}`}
              aria-current={isActive(n.href) ? "page" : undefined}
            >
              {n.label}
              {isActive(n.href) ? <span className="absolute inset-x-2 bottom-0 h-[3px] bg-tcs-blue" /> : null}
            </Link>
          ))}
          {platform.length ? (
            <div className="relative" ref={platRef}>
              <button
                type="button"
                className={`relative inline-flex items-center gap-1 whitespace-nowrap px-2 py-4 text-[13.5px] leading-5 transition-colors ${
                  platform.some((p) => isActive(p.href)) || platOpen ? "text-white" : "text-grey hover:text-white"
                }`}
                aria-expanded={platOpen}
                aria-haspopup="menu"
                onClick={() => setPlatOpen((o) => !o)}
              >
                Platform
                <ChevronDown size={14} aria-hidden className={`transition-transform ${platOpen ? "rotate-180" : ""}`} />
                {platform.some((p) => isActive(p.href)) ? <span className="absolute inset-x-2 bottom-0 h-[3px] bg-tcs-blue" /> : null}
              </button>
              {platOpen ? (
                <div role="menu" className="absolute left-0 top-full z-50 w-[260px] overflow-hidden rounded-b-[8px] border border-graphite bg-charcoal shadow-[var(--shadow-overlay)]">
                  {platform.map((p) => (
                    <Link
                      key={p.href}
                      role="menuitem"
                      href={p.href}
                      onClick={() => setPlatOpen(false)}
                      aria-current={isActive(p.href) ? "page" : undefined}
                      className={`block border-l-[3px] px-4 py-2.5 hover:bg-graphite ${isActive(p.href) ? "border-l-tcs-blue" : "border-l-transparent"}`}
                    >
                      <span className="block text-[14px] text-white">{p.label}</span>
                      <span className="block text-[12px] text-grey">{p.sub}</span>
                    </Link>
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-[12.5px] xl:ml-0">
          {user?.role === "customer" ? null : down ? (
            <span className="rounded-[4px] border border-blocked px-2 py-px text-[#F2A39B]" title="Start backend/run.sh">
              Backend offline
            </span>
          ) : meta ? (
            <>
              <span
                className={`whitespace-nowrap rounded-[4px] border px-2 py-px ${meta.mode === "live" ? "border-tcs-blue-light text-tcs-blue-light" : "border-border-dark text-grey"}`}
                title={meta.models ? `Text ${meta.models.text} · Vision ${meta.models.vision} · Embed ${meta.models.embed}` : undefined}
              >
                {meta.mode === "live" ? "Live AI" : "Fallback mode"}
              </span>
              {meta.budget ? (
                <span className="hidden whitespace-nowrap text-grey sm:inline xl:hidden 2xl:inline" title="Model spend against hackathon budget">
                  {usd(meta.budget.spent_usd)} of {usd(meta.budget.limit_usd, 0)}
                </span>
              ) : null}
            </>
          ) : (
            <span className="text-grey">Connecting…</span>
          )}
          {user ? (
            <span className="flex items-center gap-3 border-l border-graphite pl-3">
              <span className="hidden text-right leading-4 md:block xl:hidden 2xl:block">
                <span className="block whitespace-nowrap text-[13px] text-white">{user.name}</span>
                <span className="block max-w-[200px] truncate text-[11.5px] text-grey">
                  {user.stakeholder} · {USER_ROLE_LABEL[user.role] ?? user.role}
                </span>
              </span>
              <button className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-graphite px-3 py-1 text-[13px] text-white hover:border-grey" onClick={signOut}>
                <LogOut size={14} aria-hidden />
                Sign out
              </button>
            </span>
          ) : null}
          <button className="p-2 text-white xl:hidden" aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </div>
      {open ? (
        <nav aria-label="Main mobile" className="border-t border-graphite bg-black px-4 pb-3 xl:hidden">
          {nav.map((n) => (
            <Link key={n.href} href={n.href} onClick={() => setOpen(false)} className={`block py-2.5 text-[15px] ${isActive(n.href) ? "text-white" : "text-grey"}`}>
              {n.label}
            </Link>
          ))}
          {platform.length ? (
            <>
              <p className="mt-2 border-t border-graphite pt-3 text-[11.5px] uppercase tracking-[.06em] text-grey">Platform</p>
              {platform.map((p) => (
                <Link key={p.href} href={p.href} onClick={() => setOpen(false)} className={`block py-2.5 text-[15px] ${isActive(p.href) ? "text-white" : "text-grey"}`}>
                  {p.label}
                </Link>
              ))}
            </>
          ) : null}
        </nav>
      ) : null}
    </header>
  );
}
