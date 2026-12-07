"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useConnection } from "@/components/Connection";
import { StatusPill } from "@/components/ui";
import { getApplications, getOutreachHistory, type ApplicationItem, type OutreachHistoryItem } from "@/lib/api";
import { useSettings } from "@/lib/settings";

type Tab = "apps" | "outreach";
type Loaded<T> = { items: T[] } | { error: string } | null;

function pick(item: OutreachHistoryItem, ...keys: string[]): string {
  for (const k of keys) {
    const v = item[k];
    if (typeof v === "string" && v) return v;
    if (typeof v === "number") return String(v);
  }
  return "";
}

function when(s: string): string {
  const d = new Date(s);
  return s && !Number.isNaN(d.getTime()) ? d.toLocaleString() : s;
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="muted">{children}</p>;
}

export default function HistoryPage() {
  const settings = useSettings();
  const conn = useConnection();
  const [tab, setTab] = useState<Tab>("apps");
  const [apps, setApps] = useState<Loaded<ApplicationItem>>(null);
  const [outreach, setOutreach] = useState<Loaded<OutreachHistoryItem>>(null);

  useEffect(() => {
    if (conn.state !== "ok") return;
    let live = true;
    const fail = (e: unknown) => ({ error: e instanceof Error ? e.message : "Could not load." });
    getApplications(settings).then((r) => live && setApps(r)).catch((e) => live && setApps(fail(e)));
    getOutreachHistory(settings).then((r) => live && setOutreach(r)).catch((e) => live && setOutreach(fail(e)));
    return () => {
      live = false;
    };
  }, [settings, conn.state]);

  const state = tab === "apps" ? apps : outreach;

  return (
    <div className="stack">
      <div>
        <h1>History</h1>
        <p className="lead">Past application packs and recruiter drafts.</p>
      </div>
      <div className="tabs" role="tablist">
        <button role="tab" type="button" aria-selected={tab === "apps"} onClick={() => setTab("apps")}>
          Applications
        </button>
        <button role="tab" type="button" aria-selected={tab === "outreach"} onClick={() => setTab("outreach")}>
          Recruiter drafts
        </button>
      </div>

      <div role="tabpanel" className="card enter" key={tab}>
        {conn.state === "unreachable" ? (
          <Empty>History is not available while the API is unreachable.</Empty>
        ) : state === null ? (
          <Empty>Loading…</Empty>
        ) : "error" in state ? (
          <p className="err">{state.error}</p>
        ) : state.items.length === 0 ? (
          tab === "apps" ? (
            <Empty>
              No applications yet. <Link href="/">Prepare an application pack</Link> and it will show up here.
            </Empty>
          ) : (
            <Empty>
              No recruiter drafts yet. <Link href="/recruiters/">Find recruiters</Link> for a role to get started.
            </Empty>
          )
        ) : tab === "apps" ? (
          (apps as { items: ApplicationItem[] }).items.map((a, i) => (
            <div className="item" key={`${a.folder}-${i}`}>
              <div className="item-top">
                <strong>
                  {a.company} <span className="muted">· {a.role}</span>
                </strong>
                <StatusPill status={a.status} />
              </div>
              {a.notes ? <span>{a.notes}</span> : null}
              <span className="muted">
                {when(a.updated_at)}
                {a.url ? (
                  <>
                    {" · "}
                    <a href={a.url} target="_blank" rel="noopener noreferrer">
                      Posting
                    </a>
                  </>
                ) : null}
              </span>
            </div>
          ))
        ) : (
          (outreach as { items: OutreachHistoryItem[] }).items.map((o, i) => {
            const link = pick(o, "linkedin_url");
            return (
              <div className="item" key={i}>
                <div className="item-top">
                  <strong>
                    {pick(o, "company_name", "company") || "Unknown company"}{" "}
                    <span className="muted">· {pick(o, "job_role", "role") || "Unknown role"}</span>
                  </strong>
                  <span className="muted">{when(pick(o, "created_at", "updated_at", "date", "timestamp"))}</span>
                </div>
                <span>
                  {link ? (
                    <a href={link} target="_blank" rel="noopener noreferrer">
                      {pick(o, "recruiter_name") || link}
                    </a>
                  ) : (
                    pick(o, "recruiter_name")
                  )}
                </span>
                {pick(o, "draft_message") ? <div className="msg">{pick(o, "draft_message")}</div> : null}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
