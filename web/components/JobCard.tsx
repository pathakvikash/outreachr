"use client";

import { useEffect, useState } from "react";
import { fetchFile, type Job } from "@/lib/api";
import { useSettings } from "@/lib/settings";
import { Button, CopyButton, StatusPill } from "./ui";
import { useToast } from "./Toast";

const base = (p: string) => p.split("/").pop() ?? p;

function Report({ folder, defaultOpen }: { folder: string; defaultOpen: boolean }) {
  const settings = useSettings();
  const [open, setOpen] = useState(defaultOpen);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || text !== null || error !== null) return;
    let live = true;
    fetchFile(settings, folder, "report.md")
      .then((b) => b.text())
      .then((t) => live && setText(t))
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : "Could not load the report."));
    return () => {
      live = false;
    };
  }, [open, text, error, settings, folder]);

  return (
    <div className="panel">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        View report <span aria-hidden="true">{open ? "−" : "+"}</span>
      </button>
      {open ? (
        <div className="enter" aria-live="polite">
          {error ? <p className="err" style={{ margin: 8 }}>{error}</p> : <pre>{text ?? "Loading…"}</pre>}
        </div>
      ) : null}
    </div>
  );
}

export function JobCard({ job }: { job: Job }) {
  const settings = useSettings();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const names = job.files.map(base);
  const has = (n: string) => names.includes(n);
  const stopped = job.status === "Needs you" || job.status === "Not a fit";
  const hasFolder = job.folder !== "";
  const showReport = hasFolder && has("report.md");
  const needsPaste = job.status === "Needs you" && /job\.txt/.test(job.note);

  // Object URLs are freed after a minute: long enough for a tab or download to start reading them.
  function blobUrl(blob: Blob) {
    const u = URL.createObjectURL(blob);
    setTimeout(() => URL.revokeObjectURL(u), 60_000);
    return u;
  }

  async function openPdf() {
    // Open the tab synchronously so popup blockers allow it, then point it at the blob.
    const w = window.open("", "_blank");
    setBusy("pdf");
    try {
      const blob = await fetchFile(settings, job.folder, "resume.pdf");
      const url = blobUrl(blob);
      if (w) w.location.href = url;
      else {
        // Popup blocked: never navigate this page away, download instead.
        const a = document.createElement("a");
        a.href = url;
        a.download = "resume.pdf";
        a.click();
      }
    } catch (e) {
      w?.close();
      toast.show("error", e instanceof Error ? e.message : "Could not open the resume.");
    } finally {
      setBusy(null);
    }
  }

  async function downloadCover() {
    setBusy("cover");
    try {
      const url = blobUrl(await fetchFile(settings, job.folder, "cover-letter.md"));
      const a = document.createElement("a");
      a.href = url;
      a.download = "cover-letter.md";
      a.click();
      toast.show("success", "Saved");
    } catch (e) {
      toast.show("error", e instanceof Error ? e.message : "Could not download the cover letter.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <article className="card card-raised enter">
      <div className="res-head">
        <h2>
          {job.company || "Unknown company"} <span className="muted">· {job.role || "Unknown role"}</span>
        </h2>
        <StatusPill status={job.status} />
      </div>
      <p style={{ marginBottom: 0 }}>{job.note || "No note."}</p>
      {needsPaste ? <p className="muted" style={{ marginBottom: 0 }}>Paste the posting text into the box above and run again.</p> : null}
      {hasFolder && (has("resume.pdf") || has("cover-letter.md")) ? (
        <div className="row" style={{ marginTop: 12 }}>
          {has("resume.pdf") ? (
            <Button variant="primary" onClick={openPdf} busy={busy === "pdf"} busyLabel="Opening">
              Open resume PDF
            </Button>
          ) : null}
          {has("cover-letter.md") ? (
            <>
              <Button onClick={downloadCover} busy={busy === "cover"} busyLabel="Downloading">
                Download cover letter
              </Button>
              <CopyButton
                label="Copy cover letter"
                getText={async () => (await fetchFile(settings, job.folder, "cover-letter.md")).text()}
              />
            </>
          ) : null}
        </div>
      ) : null}
      {showReport ? <Report folder={job.folder} defaultOpen={stopped} /> : null}
    </article>
  );
}
