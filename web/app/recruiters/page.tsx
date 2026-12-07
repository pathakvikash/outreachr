"use client";

import { useEffect, useState } from "react";
import { useConnection } from "@/components/Connection";
import { useToast } from "@/components/Toast";
import { Button, CopyButton, DropZone, Field } from "@/components/ui";
import { findRecruiters, getProfile, uploadProfile, type OutreachResponse } from "@/lib/api";
import { useSettings } from "@/lib/settings";

export default function RecruitersPage() {
  const settings = useSettings();
  const conn = useConnection();
  const toast = useToast();
  const [profile, setProfile] = useState<boolean | null>(null);
  const [pdf, setPdf] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [company, setCompany] = useState("");
  const [role, setRole] = useState("");
  const [force, setForce] = useState(false);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [data, setData] = useState<OutreachResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (conn.state !== "ok") return;
    let live = true;
    getProfile(settings)
      .then((p) => live && setProfile(p.has_profile))
      .catch(() => live && setProfile(null));
    return () => {
      live = false;
    };
  }, [settings, conn.state]);

  useEffect(() => {
    if (!busy) return;
    const t0 = Date.now();
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(id);
  }, [busy]);

  async function upload() {
    if (!pdf) return toast.show("error", "Choose your resume PDF first.");
    setUploading(true);
    try {
      setProfile((await uploadProfile(settings, pdf)).has_profile);
      setPdf(null);
      toast.show("success", "Saved");
    } catch (e) {
      toast.show("error", e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function find() {
    if (!company.trim() || !role.trim()) return toast.show("error", "Enter a company and a role.");
    setBusy(true);
    setElapsed(0);
    setData(null);
    setError(null);
    try {
      const res = await findRecruiters(settings, company.trim(), role.trim(), force);
      setData(res);
      toast.show("success", `Found ${res.results.length} recruiters`);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Search failed.";
      setError(msg);
      toast.show("error", msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h1>Recruiters</h1>
        <p className="lead">Three ranked recruiters for a company and role, each with a draft LinkedIn message.</p>
      </div>

      <div className="card stack">
        {profile ? (
          <p style={{ margin: 0 }} className="row">
            <span className="pill pill-ready">Profile stored</span>
            <span className="muted">Upload a new PDF below to replace it.</span>
          </p>
        ) : (
          <p className="muted" style={{ margin: 0 }}>
            {profile === false ? "No profile yet. Upload your resume PDF once so drafts can use it." : "Profile status unknown."}
          </p>
        )}
        <DropZone label="Resume PDF" accept=".pdf" file={pdf} onFile={setPdf} required />
        <div>
          <Button onClick={upload} busy={uploading} busyLabel="Uploading" disabled={!pdf}>
            {profile ? "Replace profile" : "Store profile"}
          </Button>
        </div>
      </div>

      <div className="card stack">
        <div className="grid2">
          <Field label="Company">{(id) => <input id={id} type="text" value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Acme" />}</Field>
          <Field label="Role">{(id) => <input id={id} type="text" value={role} onChange={(e) => setRole(e.target.value)} placeholder="AI Engineer" />}</Field>
        </div>
        <label className="check-row">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
          Refresh (ignore cache)
        </label>
        <div>
          <Button variant="primary" onClick={find} busy={busy} busyLabel="Searching">
            Find recruiters
          </Button>
        </div>
        {busy ? (
          <p className="muted enter" role="status" style={{ margin: 0 }}>
            Looking for recruiters. This can take a minute. {elapsed}s elapsed.
          </p>
        ) : null}
      </div>

      {error ? (
        <p className="err enter" role="alert">
          {error}
        </p>
      ) : null}

      {data && data.results.length === 0 ? <p className="muted">No recruiters found. Try a different role or refresh.</p> : null}
      {data?.results.map((r, i) => (
        <article key={`${r.linkedin_url}-${i}`} className="card card-raised enter">
          <div className="res-head">
            <h2>
              {i + 1}.{" "}
              {r.linkedin_url ? (
                <a href={r.linkedin_url} target="_blank" rel="noopener noreferrer">
                  {r.recruiter_name}
                </a>
              ) : (
                r.recruiter_name
              )}
            </h2>
            {data.cached ? <span className="tag">cached</span> : null}
          </div>
          <p className="muted" style={{ marginBottom: 0 }}>{r.reason_for_ranking}</p>
          <div className="msg">{r.draft_message}</div>
          <CopyButton label="Copy message" getText={() => r.draft_message} />
        </article>
      ))}
    </div>
  );
}
