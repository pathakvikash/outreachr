"use client";

import { useState } from "react";
import { useConnection } from "@/components/Connection";
import { useToast } from "@/components/Toast";
import { Button, Field } from "@/components/ui";
import { checkConnection, type Health } from "@/lib/api";
import type { ConnState } from "@/lib/conn";
import { saveSettings, useSettings } from "@/lib/settings";

type Test = { state: ConnState; health: Health | null } | null;

export default function SettingsPage() {
  const stored = useSettings();
  const conn = useConnection();
  const toast = useToast();
  // Form state starts as null and falls back to the stored values until edited.
  const [baseUrl, setBaseUrl] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [show, setShow] = useState(false);
  const [testing, setTesting] = useState(false);
  const [test, setTest] = useState<Test>(null);

  const url = baseUrl ?? stored.baseUrl;
  const tok = token ?? stored.token;

  function save() {
    saveSettings({ baseUrl: url, token: tok });
    setBaseUrl(null);
    setToken(null);
    toast.show("success", "Saved");
  }

  async function check() {
    setTesting(true);
    setTest(null);
    try {
      setTest(await checkConnection({ baseUrl: url.trim().replace(/\/+$/, ""), token: tok.trim() }));
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="stack">
      <div>
        <h1>Settings</h1>
        <p className="lead">Stored in this browser only. Every request goes straight from your browser to this API.</p>
      </div>

      <div className="card stack">
        <Field label="API base URL">
          {(id) => <input id={id} type="url" value={url} onChange={(e) => setBaseUrl(e.target.value)} placeholder="http://localhost:8000" />}
        </Field>
        <Field label="Token (optional)" hint="Sent as a Bearer token. Needed when the API sets OUTREACHR_API_TOKEN.">
          {(id) => (
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <input id={id} type={show ? "text" : "password"} value={tok} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
              <Button onClick={() => setShow(!show)} aria-pressed={show}>
                {show ? "Hide" : "Show"}
              </Button>
            </div>
          )}
        </Field>
        <div className="row">
          <Button variant="primary" onClick={save}>
            Save
          </Button>
          <Button onClick={check} busy={testing} busyLabel="Testing">
            Test connection
          </Button>
        </div>

        {test ? (
          <div className="enter" role="status">
            {test.health ? (
              <dl className="dl">
                <dt>Reachable</dt>
                <dd>Yes</dd>
                <dt>Auth</dt>
                <dd>{test.health.auth_required ? "Token required" : "No token required"}</dd>
                <dt>Token</dt>
                <dd>{!test.health.auth_required ? "Not needed" : test.state === "unauthorized" ? "Rejected" : test.state === "ok" ? "Accepted" : "Could not check"}</dd>
                <dt>LLM backend</dt>
                <dd>{test.health.llm || "Not reported"}</dd>
                <dt>Chrome</dt>
                <dd>{test.health.chrome ? "Found" : "Not found. Job pages cannot be checked."}</dd>
              </dl>
            ) : (
              <p className="err">The API is not reachable at that URL.</p>
            )}
          </div>
        ) : (
          <p className="muted" style={{ margin: 0 }}>
            Current status: {{ ok: "connected", unreachable: "not reachable", unauthorized: "token missing or rejected", checking: "checking" }[
              conn.state
            ]}.
          </p>
        )}
      </div>

      <div className="card">
        <h2>How to connect</h2>
        <p>
          Start the API on your machine from the project folder: <code>uvicorn api:app --port 8000</code>. It needs headless
          Chrome and your local LLM login, so it runs where you are signed in.
        </p>
        <p>
          If this site is opened from Vercel, your browser calls the API on your machine directly. Browsers allow that for{" "}
          <code>localhost</code>, but Safari may block it. Opening this site at <code>localhost:3000</code> avoids the issue.
        </p>
        <p>
          For an API on another machine, set <code>OUTREACHR_API_TOKEN</code> there, enter the same token above, and add this
          site&apos;s origin to <code>OUTREACHR_ALLOWED_ORIGINS</code> so the browser is allowed to call it.
        </p>
        <p style={{ marginBottom: 0 }}>Your resume, jobs and tokens go only to the API URL above. Nothing is sent to Vercel.</p>
      </div>
    </div>
  );
}
