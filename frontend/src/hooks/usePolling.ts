import { useCallback, useEffect, useRef, useState } from "react";

interface PollingState<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  refreshing: boolean;
  refresh: () => void;
}

export function usePolling<T>(
  load: () => Promise<T>,
  intervalMs = 5000,
  enabled = true,
): PollingState<T> {
  const loadRef = useRef(load);
  loadRef.current = load;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [refreshing, setRefreshing] = useState(false);
  const [nonce, setNonce] = useState(0);
  const hasDataRef = useRef(false);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    let active = true;
    let running = false;

    const run = async () => {
      if (running) return;
      running = true;
      if (hasDataRef.current) setRefreshing(true);
      try {
        const result = await loadRef.current();
        if (!active) return;
        setData(result);
        hasDataRef.current = true;
        setError(null);
      } catch (caught) {
        if (!active) return;
        setError(caught instanceof Error ? caught : new Error("Unknown error"));
      } finally {
        if (!active) return;
        running = false;
        setLoading(false);
        setRefreshing(false);
      }
    };

    void run();
    const timer = window.setInterval(() => {
      if (!document.hidden) void run();
    }, Math.max(1000, intervalMs));

    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [intervalMs, nonce, enabled]);

  const refresh = useCallback(() => setNonce((value) => value + 1), []);

  return { data, error, loading, refreshing, refresh };
}
