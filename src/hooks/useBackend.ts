/**
 * React hooks for talking to the Flopsy backend.
 * Handles backend readiness polling.
 */

import { useEffect, useState } from "react";
import { systemClient } from "../lib/apiClients/systemClient";

const STARTUP_ERROR_DELAY_MS = 15_000;
const STARTUP_ERROR_MESSAGE =
  "Backend did not start. For release builds, run npm run tauri:build so the backend sidecar is bundled, or set FLOPSY_BACKEND to a backend executable.";

export function useBackendStatus() {
  const [connected, setConnected] = useState(false);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let interval: ReturnType<typeof setInterval>;
    const startupTimer = setTimeout(() => {
      if (!cancelled) {
        setChecking(false);
        setError(STARTUP_ERROR_MESSAGE);
      }
    }, STARTUP_ERROR_DELAY_MS);

    const check = async () => {
      try {
        await systemClient.health();
        if (!cancelled) {
          setConnected(true);
          setChecking(false);
          setError(null);
          clearTimeout(startupTimer);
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
      clearTimeout(startupTimer);
      clearInterval(interval);
    };
  }, []);

  return { connected, checking, error };
}
