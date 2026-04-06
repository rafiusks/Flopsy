import { useState, useEffect, useRef } from "react";
import { WS_BASE_URL } from "../lib/api";

const WS_URL = `${WS_BASE_URL}/ws/logs`;
const MAX_LINES = 500;

export interface LogLine {
  timestamp: string;
  level: "INFO" | "WARNING" | "ERROR" | "DEBUG";
  module: string;
  message: string;
}

interface LogEvent {
  event: string;
  line?: LogLine;
  lines?: LogLine[];
}

export function useBackendLogs() {
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;

    const connect = () => {
      if (!mountedRef.current) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (mountedRef.current) setConnected(true);
      };
      ws.onclose = () => {
        if (!mountedRef.current) return;
        setConnected(false);
        reconnectRef.current = setTimeout(connect, 2000);
      };

      ws.onmessage = (event) => {
        if (!mountedRef.current) return;
        let msg: LogEvent;
        try { msg = JSON.parse(event.data); } catch { return; }

        if (msg.event === "backfill" && msg.lines) {
          setLogs(msg.lines.slice(-MAX_LINES));
          return;
        }

        if (msg.event === "log" && msg.line) {
          setLogs((prev) => {
            const next = [...prev, msg.line!];
            return next.length > MAX_LINES ? next.slice(-MAX_LINES) : next;
          });
        }
      };
    };

    connect();
    return () => {
      mountedRef.current = false;
      clearTimeout(reconnectRef.current);
      wsRef.current?.close();
    };
  }, []);

  return { logs, connected };
}
