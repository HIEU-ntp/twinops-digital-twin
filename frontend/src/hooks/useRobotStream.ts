import { useCallback, useEffect, useRef, useState } from "react";

import { streamUrl } from "@/api/client";
import type { RobotPose } from "@/types";

export type StreamStatus = "connecting" | "live" | "stale" | "error" | "disabled";

const STALE_AFTER_MS = 1500;
const AUTO_RETRY_MS = 3000;

export function useRobotStream(robotId: string, enabled = true) {
  const [pose, setPose] = useState<RobotPose | null>(null);
  const [status, setStatus] = useState<StreamStatus>(enabled ? "connecting" : "disabled");
  const [attempt, setAttempt] = useState(0);
  const lastEventRef = useRef<number | null>(null);

  useEffect(() => {
    setPose(null);
    lastEventRef.current = null;
  }, [robotId, enabled]);

  useEffect(() => {
    setStatus(enabled ? "connecting" : "disabled");
    if (!enabled) return;

    const source = new EventSource(
      streamUrl(`/api/stream/robots/${encodeURIComponent(robotId)}`),
    );

    const onPose = (event: Event) => {
      try {
        const data = JSON.parse((event as MessageEvent<string>).data) as RobotPose;
        setPose(data);
        lastEventRef.current = Date.now();
        setStatus("live");
      } catch {
        setStatus("error");
      }
    };

    source.addEventListener("pose", onPose);
    source.onerror = () => setStatus("error");

    const staleTimer = window.setInterval(() => {
      if (lastEventRef.current && Date.now() - lastEventRef.current > STALE_AFTER_MS) {
        setStatus("stale");
      }
    }, 500);

    return () => {
      source.removeEventListener("pose", onPose);
      source.close();
      window.clearInterval(staleTimer);
    };
  }, [enabled, robotId, attempt]);

  useEffect(() => {
    if (status !== "error") return;
    const timer = window.setTimeout(() => {
      setAttempt((value) => value + 1);
    }, AUTO_RETRY_MS);
    return () => window.clearTimeout(timer);
  }, [status]);

  const reconnect = useCallback(() => {
    lastEventRef.current = null;
    setStatus("connecting");
    setAttempt((value) => value + 1);
  }, []);

  return { pose, status, reconnect };
}
