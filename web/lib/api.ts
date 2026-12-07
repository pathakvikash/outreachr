import { connState, type ConnState } from "./conn";
import { splitNdjson } from "./ndjson";
import type { Settings } from "./settings";

export type JobStatus = "Ready" | "Needs you" | "Not a fit" | "Closed" | "Skipped";

export type Job = {
  company: string;
  role: string;
  status: JobStatus;
  note: string;
  folder: string;
  files: string[];
};

export type Health = { ok: boolean; auth_required: boolean; llm: string; chrome: boolean };

export type ApplyEvent =
  | { type: "step"; label: string }
  | { type: "result"; job: Job }
  | { type: "error"; message: string };

export type BatchEvent =
  | { type: "start"; total: number }
  | { type: "row"; index: number; job: Job }
  | { type: "done"; csv: string; ready: number; total: number }
  | { type: "error"; message: string };

export type ApplicationItem = {
  company: string;
  role: string;
  url: string;
  status: string;
  notes: string;
  updated_at: string;
  resume_path: string;
  folder: string;
};

export type Recruiter = {
  recruiter_name: string;
  linkedin_url: string;
  reason_for_ranking: string;
  draft_message: string;
};

export type OutreachResponse = { results: Recruiter[]; cached: boolean };

/** History rows vary by backend version; rendered generically. */
export type OutreachHistoryItem = Record<string, unknown>;

/** `status` is the HTTP status; absent when the request never got a response. */
export class ApiError extends Error {
  status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.status = status;
  }
}

function url(s: Settings, path: string): string {
  return s.baseUrl.replace(/\/+$/, "") + path;
}

function headers(s: Settings, extra?: Record<string, string>): Record<string, string> {
  const h: Record<string, string> = { ...extra };
  if (s.token) h.Authorization = `Bearer ${s.token}`;
  return h;
}

async function send(s: Settings, path: string, init: RequestInit = {}): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(url(s, path), {
      ...init,
      headers: headers(s, init.headers as Record<string, string> | undefined),
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(`Cannot reach the API at ${s.baseUrl}. Check Settings and that the API is running.`);
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`.trim();
    try {
      const body = (await res.json()) as { error?: unknown };
      if (typeof body.error === "string") msg = body.error;
    } catch {
      /* keep status text */
    }
    throw new ApiError(msg, res.status);
  }
  return res;
}

async function json<T>(s: Settings, path: string, init?: RequestInit): Promise<T> {
  return (await send(s, path, init)).json() as Promise<T>;
}

/** Yields one parsed object per NDJSON line; copes with lines split across chunks. */
export async function* readNdjson<T>(res: Response): AsyncGenerator<T> {
  if (!res.body) throw new ApiError("The API sent no stream.");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  for (;;) {
    const { done, value } = await reader.read();
    const { lines, rest: next } = splitNdjson(rest, done ? "" : decoder.decode(value, { stream: true }), done);
    rest = next;
    for (const line of lines) {
      try {
        yield JSON.parse(line) as T;
      } catch {
        throw new ApiError("The API sent a line that is not valid JSON.");
      }
    }
    if (done) return;
  }
}

export const getHealth = (s: Settings) => json<Health>(s, "/api/health");

/** Health first, then one authenticated call when the API wants a token. */
export async function checkConnection(s: Settings): Promise<{ state: ConnState; health: Health | null }> {
  let health: Health;
  try {
    health = await getHealth(s);
  } catch {
    return { state: connState(null, null), health: null };
  }
  if (!health.auth_required) return { state: connState(health, null), health };
  try {
    await getProfile(s);
    return { state: connState(health, 200), health };
  } catch (e) {
    return { state: connState(health, e instanceof ApiError ? (e.status ?? null) : null), health };
  }
}

export async function* applyJob(s: Settings, form: FormData, signal?: AbortSignal) {
  const res = await send(s, "/api/apply/job", { method: "POST", body: form, signal });
  yield* readNdjson<ApplyEvent>(res);
}

export async function* applyBatch(s: Settings, form: FormData, signal?: AbortSignal) {
  const res = await send(s, "/api/apply/batch", { method: "POST", body: form, signal });
  yield* readNdjson<BatchEvent>(res);
}

/** Folder may arrive as a path; the route wants a single segment. */
function folderSegment(folder: string): string {
  return encodeURIComponent(folder.replace(/\/+$/, "").split("/").pop() ?? folder);
}

export async function fetchFile(s: Settings, folder: string, name: string): Promise<Blob> {
  return (await send(s, `/api/files/${folderSegment(folder)}/${encodeURIComponent(name)}`)).blob();
}

export const getProfile = (s: Settings) => json<{ has_profile: boolean }>(s, "/api/profile");
export const getApplications = (s: Settings) => json<{ items: ApplicationItem[] }>(s, "/api/applications");

export function uploadProfile(s: Settings, resume: File) {
  const form = new FormData();
  form.append("resume", resume);
  return json<{ has_profile: boolean }>(s, "/api/profile", { method: "POST", body: form });
}

export function findRecruiters(s: Settings, company: string, role: string, force: boolean) {
  return json<OutreachResponse>(s, "/api/outreach", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company, role, force }),
  });
}

export const getOutreachHistory = (s: Settings) => json<{ items: OutreachHistoryItem[] }>(s, "/api/outreach/history");
