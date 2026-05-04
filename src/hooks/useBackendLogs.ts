import { useCallback, useState } from "react";
import { WS_BASE_URL } from "../lib/apiRequest";
import { useReconnectingWebSocket } from "./useReconnectingWebSocket";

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

  const onMessage = useCallback((msg: LogEvent) => {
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
  }, []);

  const { connected } = useReconnectingWebSocket<LogEvent>(WS_URL, onMessage);
  return { logs, connected };
}
