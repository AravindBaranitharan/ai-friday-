"use client";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { consumeSignOut, isCustomerPath, isPartnerPath, isPartnerRole, isPublicPath, PLATFORM_ROLES, useAuth } from "@/lib/auth";

const PLATFORM_PATHS = ["/knowledge", "/data-platform", "/ops"];

/** Client-side route guard. Every route except /login and /track/* needs a session. */
export default function AuthGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const { ready, user } = useAuth();
  const isPublic = isPublicPath(pathname);
  const customerBlocked = !!user && user.role === "customer" && !isCustomerPath(pathname) && pathname !== "/login";
  // Partner roles (3PL, insurer, regulator) are read-only and limited to /partners.
  const partnerBlocked = !!user && isPartnerRole(user.role) && !isPartnerPath(pathname) && pathname !== "/login";
  const platformBlocked =
    !!user && !partnerBlocked && !customerBlocked && PLATFORM_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`)) && !PLATFORM_ROLES.includes(user.role);
  const blocked = customerBlocked || partnerBlocked || platformBlocked;
  const needsLogin = ready && !user && !isPublic;

  useEffect(() => {
    if (needsLogin) {
      const next = window.location.pathname + window.location.search;
      router.replace(consumeSignOut() ? "/login" : `/login?next=${encodeURIComponent(next)}`);
    } else if (customerBlocked) {
      router.replace("/my-returns");
    } else if (partnerBlocked) {
      router.replace("/partners");
    } else if (platformBlocked) {
      router.replace(user?.home || "/");
    }
  }, [needsLogin, customerBlocked, partnerBlocked, platformBlocked, router, user?.home]);

  if (isPublic) return <>{children}</>;
  if (!ready || !user || blocked) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center" role="status" aria-live="polite">
        <span className="cap">{ready && !user ? "Redirecting to sign in…" : "Checking your session…"}</span>
      </div>
    );
  }
  return <>{children}</>;
}
