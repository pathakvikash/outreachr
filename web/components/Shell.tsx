"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useSettings } from "@/lib/settings";
import { ConnectionProvider, useConnection } from "./Connection";
import { ToastProvider } from "./Toast";

const NAV = [
  { href: "/", label: "Apply" },
  { href: "/recruiters/", label: "Recruiters" },
  { href: "/history/", label: "History" },
  { href: "/settings/", label: "Settings" },
];

function TopBar() {
  const path = usePathname() ?? "/";
  const conn = useConnection();
  const label = {
    ok: "API connected",
    unreachable: "API unreachable",
    unauthorized: "Token missing or rejected",
    checking: "Checking the API",
  }[conn.state];
  return (
    <header className="topbar">
      <div className="topbar-in">
        <Link href="/" className="brand">
          outreachr
        </Link>
        <nav aria-label="Main" className="nav">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href.slice(0, -1));
            return (
              <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined} className={active ? "nav-a nav-on" : "nav-a"}>
                {n.label}
              </Link>
            );
          })}
        </nav>
        <Link href="/settings/" className="conn" title={label}>
          <span className={`dot dot-${conn.state}`} aria-hidden="true" />
          <span className="sr-only">{label}</span>
        </Link>
      </div>
    </header>
  );
}

function Banner() {
  const conn = useConnection();
  const path = usePathname() ?? "/";
  const { baseUrl } = useSettings();
  if ((conn.state !== "unreachable" && conn.state !== "unauthorized") || path.startsWith("/settings")) return null;
  // The banner only shows after the first check completes, i.e. after mount, so reading the origin here is safe.
  return (
    <div className="banner" role="alert">
      <span>
        {conn.state === "unauthorized"
          ? "The API rejected the token. Check it in Settings."
          : `The API is not reachable at ${baseUrl}. If it is running, add this site's origin (${window.location.origin}) to OUTREACHR_ALLOWED_ORIGINS and restart it.`}
      </span>
      <Link href="/settings/" className="btn btn-ghost">
        Open Settings
      </Link>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  return (
    <ToastProvider>
      <ConnectionProvider>
        <TopBar />
        <main className="page">
          <Banner />
          {children}
        </main>
      </ConnectionProvider>
    </ToastProvider>
  );
}
