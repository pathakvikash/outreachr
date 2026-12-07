"use client";

import { useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { useToast } from "./Toast";

export function Spinner() {
  return <span className="spinner" aria-hidden="true" />;
}

export function CheckIcon({ animate = false }: { animate?: boolean }) {
  return (
    <svg className={animate ? "check check-anim" : "check"} width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3 8.5l3.2 3.2L13 4.8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "ghost";
  busy?: boolean;
  busyLabel?: string;
};

/** Busy buttons are disabled, show a spinner and swap their label. */
export function Button({ variant = "ghost", busy, busyLabel, children, className = "", disabled, ...rest }: BtnProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`btn btn-${variant} ${className}`}
    >
      {busy ? <Spinner /> : null}
      {busy && busyLabel ? busyLabel : children}
    </button>
  );
}

export function CopyButton({ getText, label = "Copy" }: { getText: () => string | Promise<string>; label?: string }) {
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  async function copy() {
    setBusy(true);
    try {
      await navigator.clipboard.writeText(await getText());
      setCopied(true);
      toast.show("success", "Copied");
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.show("error", "Could not copy. Select the text and copy it by hand.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Button onClick={copy} busy={busy} className={copied ? "btn-done" : ""}>
      {copied ? (
        <>
          <CheckIcon animate /> Copied
        </>
      ) : (
        label
      )}
    </Button>
  );
}

const PILL: Record<string, string> = {
  Ready: "pill-ready",
  "Needs you": "pill-needs",
  "Not a fit": "pill-nofit",
  Closed: "pill-closed",
  Skipped: "pill-skipped",
};

export function StatusPill({ status }: { status: string }) {
  return <span className={`pill ${PILL[status] ?? "pill-skipped"}`}>{status || "Unknown"}</span>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
      {hint ? <p className="hint">{hint}</p> : null}
    </div>
  );
}

export function DropZone({
  label,
  accept,
  file,
  onFile,
  required,
}: {
  label: string;
  accept: string;
  file: File | null;
  onFile: (f: File | null) => void;
  required?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const lid = useId();
  const [over, setOver] = useState(false);
  return (
    <div className="field">
      <span className="label-text" id={lid}>
        {label}
        {required ? "" : " (optional)"}
      </span>
      <div
        className={`drop ${over ? "drop-over" : ""} ${file ? "drop-has" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          const f = e.dataTransfer.files[0];
          if (f) onFile(f);
        }}
      >
        <button type="button" className="drop-btn" aria-labelledby={lid} onClick={() => input.current?.click()}>
          {file ? (
            <span className="drop-name">
              <CheckIcon animate /> {file.name}
            </span>
          ) : (
            <span>
              Drop a file here or <u>choose one</u> <span className="muted">({accept})</span>
            </span>
          )}
        </button>
        {file ? (
          <button type="button" className="drop-x" aria-label={`Remove ${file.name}`} onClick={() => onFile(null)}>
            <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
              <path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        ) : null}
        <input
          ref={input}
          type="file"
          accept={accept}
          hidden
          tabIndex={-1}
          aria-labelledby={lid}
          onChange={(e) => {
            onFile(e.target.files?.[0] ?? null);
            e.target.value = "";
          }}
        />
      </div>
    </div>
  );
}
