"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { checkConnection, type Health } from "@/lib/api";
import type { ConnState } from "@/lib/conn";
import { useSettings } from "@/lib/settings";

export type Conn = { state: "checking" | ConnState; health: Health | null; recheck: () => void };

const ConnCtx = createContext<Conn>({ state: "checking", health: null, recheck: () => {} });
export const useConnection = () => useContext(ConnCtx);

type Result = { key: string; state: ConnState; health: Health | null };

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const settings = useSettings();
  const [tick, setTick] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const key = `${settings.baseUrl}|${settings.token}|${tick}`;

  useEffect(() => {
    let live = true;
    checkConnection(settings).then((r) => live && setResult({ key, ...r }));
    return () => {
      live = false;
    };
  }, [settings, key]);

  const value = useMemo<Conn>(() => {
    const recheck = () => setTick((t) => t + 1);
    if (!result || result.key !== key) return { state: "checking", health: null, recheck };
    return { state: result.state, health: result.health, recheck };
  }, [result, key]);

  return <ConnCtx.Provider value={value}>{children}</ConnCtx.Provider>;
}
