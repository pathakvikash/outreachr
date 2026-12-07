"use client";

import { useSyncExternalStore } from "react";

export type Settings = { baseUrl: string; token: string };

const KEY = "outreachr.settings";
const DEFAULTS: Settings = { baseUrl: "http://localhost:8000", token: "" };

let raw: string | null | undefined;
let cached: Settings = DEFAULTS;
const listeners = new Set<() => void>();

function read(): Settings {
  const now = localStorage.getItem(KEY);
  if (now !== raw) {
    raw = now;
    try {
      const p = now ? (JSON.parse(now) as Partial<Settings>) : {};
      cached = {
        baseUrl: typeof p.baseUrl === "string" && p.baseUrl ? p.baseUrl : DEFAULTS.baseUrl,
        token: typeof p.token === "string" ? p.token : "",
      };
    } catch {
      cached = DEFAULTS;
    }
  }
  return cached;
}

function subscribe(cb: () => void) {
  listeners.add(cb);
  window.addEventListener("storage", cb);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", cb);
  };
}

export function saveSettings(s: Settings) {
  localStorage.setItem(
    KEY,
    JSON.stringify({ baseUrl: s.baseUrl.trim().replace(/\/+$/, ""), token: s.token.trim() }),
  );
  listeners.forEach((l) => l());
}

export function useSettings(): Settings {
  return useSyncExternalStore(subscribe, read, () => DEFAULTS);
}
