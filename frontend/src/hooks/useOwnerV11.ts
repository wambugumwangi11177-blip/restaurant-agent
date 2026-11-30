"use client";

import { useEffect, useState } from "react";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { getErrorMessage } from "@/lib/errors";

const REQUEST_TIMEOUT_MS = 40_000;
const MAX_OWNER_PARALLEL = 4;

let ownerActive = 0;
const ownerWaiters: (() => void)[] = [];

async function acquireOwnerSlot(): Promise<() => void> {
  if (ownerActive < MAX_OWNER_PARALLEL) {
    ownerActive += 1;
    return () => {
      ownerActive -= 1;
      const next = ownerWaiters.shift();
      if (next) next();
    };
  }
  await new Promise<void>((resolve) => ownerWaiters.push(resolve));
  ownerActive += 1;
  return () => {
    ownerActive -= 1;
    const next = ownerWaiters.shift();
    if (next) next();
  };
}

export function useOwnerGet<T = Record<string, unknown>>(path: string, deps: unknown[] = []) {
  const { token, isLoading: authLoading } = useAuth();
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (authLoading) return;
    if (!token) {
      setData(null);
      setError("Sign in to load this page.");
      setLoading(false);
      return;
    }

    let cancel = false;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

    setLoading(true);
    setError("");

    (async () => {
      const release = await acquireOwnerSlot();
      try {
        const r = await api.get(path, {
          params: { _: Date.now() },
          headers: { "Cache-Control": "no-cache" },
          signal: controller.signal,
          timeout: REQUEST_TIMEOUT_MS,
        });
        if (!cancel) setData(r.data as T);
      } catch (err) {
        if (!cancel) {
          setData(null);
          setError(getErrorMessage(err, "This section could not be loaded."));
        }
      } finally {
        release();
        window.clearTimeout(timer);
        if (!cancel) setLoading(false);
      }
    })();

    return () => {
      cancel = true;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [path, token, authLoading, ...deps]);

  return { data, loading, error };
}