/**
 * React hooks for talking to the Flopsy backend.
 * Handles backend readiness polling.
 */

import { useEffect, useState } from "react";
import { systemClient } from "../lib/apiClients/systemClient";

export function useBackendStatus() {
  const [connected, setConnected] = useState(false);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let cancelled = false;
    let interval: ReturnType<typeof setInterval>;

    const check = async () => {
      try {
        await systemClient.health();
        if (!cancelled) {
          setConnected(true);
          setChecking(false);
          clearInterval(interval);
        }
      } catch {
        if (!cancelled) setConnected(false);
      }
    };

    // Poll every second until backend is ready
    check();
    interval = setInterval(check, 1000);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  return { connected, checking };
}
