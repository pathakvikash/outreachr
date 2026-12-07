"use client";

import { useState } from "react";
import { JobCard } from "@/components/JobCard";
import { useToast } from "@/components/Toast";
import { Button, CheckIcon, DropZone, Field, Spinner, StatusPill } from "@/components/ui";
import { applyBatch, applyJob, type Job } from "@/lib/api";
import { useSettings } from "@/lib/settings";

type Mode = "job" | "batch";
type Step = { label: string; done: boolean };
type Batch = { total: number; rows: { index: number; job: Job }[]; csv?: string; ready?: number };

export default function ApplyPage() {
  const settings = useSettings();
  const toast = useToast();
  const [mode, setMode] = useState<Mode>("job");
  const [master, setMaster] = useState<File | null>(null);
  const [config, setConfig] = useState<File | null>(null);
  const [csv, setCsv] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [company, setCompany] = useState("");
  const [role, setRole] = useState("");
  const [force, setForce] = useState(false);

  const [running, setRunning] = useState(false);
  const [steps, setSteps] = useState<Step[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    if (!master) return toast.show("error", "Add your master resume (HTML file) first.");
    const form = new FormData();
    form.append("master", master);
    if (config) form.append("config", config);
    if (mode === "job") {
      if (!url.trim() && !text.trim()) return toast.show("error", "Add a job URL or paste the posting text.");
      form.append("url", url.trim());
      form.append("text", text.trim());
      form.append("company", company.trim());
      form.append("role", role.trim());
    } else {
      if (!csv) return toast.show("error", "Add your tracker CSV first.");
      form.append("csv", csv);
      form.append("force", String(force));
    }

    setRunning(true);
    setSteps([]);
    setJob(null);
    setBatch(null);
    setError(null);
    try {
      if (mode === "job") {
        for await (const ev of applyJob(settings, form)) {
          if (ev.type === "step") {
            setSteps((s) => [...s.map((x) => ({ ...x, done: true })), { label: ev.label, done: false }]);
          } else if (ev.type === "result") {
            setSteps((s) => s.map((x) => ({ ...x, done: true })));
            setJob(ev.job);
            if (ev.job.status === "Ready") toast.show("success", `Pack ready: ${ev.job.company} - ${ev.job.role}`);
          } else {
            throw new Error(ev.message);
          }
        }
      } else {
        for await (const ev of applyBatch(settings, form)) {
          if (ev.type === "start") setBatch({ total: ev.total, rows: [] });
          else if (ev.type === "row") setBatch((b) => (b ? { ...b, rows: [...b.rows, { index: ev.index, job: ev.job }] } : b));
          else if (ev.type === "done") {
            setBatch((b) => (b ? { ...b, csv: ev.csv, ready: ev.ready, total: ev.total } : b));
            toast.show("success", `${ev.ready} of ${ev.total} packs ready`);
          } else throw new Error(ev.message);
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Something went wrong.";
      setError(msg);
      toast.show("error", msg);
    } finally {
      setRunning(false);
    }
  }

  function downloadCsv() {
    if (!batch?.csv) return;
    const u = URL.createObjectURL(new Blob([batch.csv], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = u;
    a.download = "tracker-updated.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(u), 1000);
    toast.show("success", "Saved");
  }

  const doneCount = batch?.rows.length ?? 0;
  const pct = batch && batch.total > 0 ? Math.round((doneCount / batch.total) * 100) : 0;

  return (
    <div className="stack">
      <div>
        <h1>Apply</h1>
        <p className="lead">
          Checks the posting and your fit, tailors a one-page resume and writes a cover letter. It never submits anything.
        </p>
      </div>

      <div className="card stack">
        <div className="seg" role="group" aria-label="What to apply to" style={{ justifySelf: "start" }}>
          <button type="button" aria-pressed={mode === "job"} onClick={() => setMode("job")} disabled={running}>
            One job
          </button>
          <button type="button" aria-pressed={mode === "batch"} onClick={() => setMode("batch")} disabled={running}>
            Tracker CSV
          </button>
        </div>

        <DropZone label="Master resume" accept=".html,.htm" file={master} onFile={setMaster} required />

        {mode === "job" ? (
          <>
            <Field label="Job URL">{(id) => <input id={id} type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/jobs/123" />}</Field>
            <Field label="Or paste the posting text" hint="Used instead of the URL when filled in.">
              {(id) => <textarea id={id} value={text} onChange={(e) => setText(e.target.value)} />}
            </Field>
            <div className="grid2">
              <Field label="Company (optional)">{(id) => <input id={id} type="text" value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Acme" />}</Field>
              <Field label="Role (optional)">{(id) => <input id={id} type="text" value={role} onChange={(e) => setRole(e.target.value)} placeholder="AI Engineer" />}</Field>
            </div>
          </>
        ) : (
          <>
            <DropZone label="Tracker CSV" accept=".csv" file={csv} onFile={setCsv} required />
            <label className="check-row">
              <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
              Redo rows that already have a pack
            </label>
          </>
        )}

        <DropZone label="Config JSON" accept=".json" file={config} onFile={setConfig} />

        {error ? (
          <p className="err" role="alert" style={{ margin: 0 }}>
            {error}
          </p>
        ) : null}

        <div>
          <Button variant="primary" onClick={run} busy={running} busyLabel="Preparing">
            Prepare application pack
          </Button>
        </div>
      </div>

      {mode === "job" && steps.length > 0 ? (
        <div className="card enter">
          <h2>Progress</h2>
          <ol className="steps" aria-live="polite">
            {steps.map((s, i) => (
              <li key={i} className={`step ${s.done ? "step-done" : "step-active"}`}>
                <span className="step-ico">{s.done ? <CheckIcon animate /> : <Spinner />}</span>
                <span className="step-txt">
                  {s.label}
                  <span className="sr-only">{s.done ? ", done" : ", in progress"}</span>
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      {mode === "job" && job ? <JobCard job={job} /> : null}

      {mode === "batch" && batch ? (
        <>
          <div className="card enter">
            <div className="res-head">
              <h2>{`${doneCount} of ${batch.total}`}</h2>
              {batch.csv !== undefined ? (
                <Button variant="primary" onClick={downloadCsv}>
                  Download updated CSV
                </Button>
              ) : null}
            </div>
            <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={batch.total} aria-valuenow={doneCount} aria-label="Rows processed">
              <div style={{ width: `${pct}%` }} />
            </div>
            <p className="muted" aria-live="polite" style={{ margin: "8px 0 0" }}>
              {batch.csv !== undefined ? `Done: ${batch.ready ?? 0} of ${batch.total} ready.` : "Working through your tracker."}
            </p>
            <ul className="rows">
              {batch.rows.map((r) => (
                <li key={r.index}>
                  <span>
                    {r.job.company} <span className="muted">· {r.job.role}</span>
                  </span>
                  <StatusPill status={r.job.status} />
                </li>
              ))}
            </ul>
          </div>
          {batch.rows.map((r) => (r.job.status === "Skipped" ? null : <JobCard key={r.index} job={r.job} />))}
        </>
      ) : null}
    </div>
  );
}
