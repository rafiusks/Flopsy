import { useEffect, useRef, useState } from "react";

const RECONNECT_MS = 2000;

/**
 * Reconnecting WebSocket hook. Parses each frame as JSON (drops non-JSON),
 * auto-reconnects 2s after close, cleans up on unmount. Returns the socket
 * ref (for callers that need to .send) and a `connected` flag.
 */
export function useReconnectingWebSocket<T>(
  url: string,
  onMessage: (msg: T) => void,
): {
  wsRef: React.MutableRefObject<WebSocket | null>;
  connected: boolean;
} {
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  const mountedRef = useRef(true);
  const handlerRef = useRef(onMessage);
  handlerRef.current = onMessage;

  useEffect(() => {
    mountedRef.current = true;

    const connect = () => {
      if (!mountedRef.current) return;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (mountedRef.current) setConnected(true);
      };
      ws.onclose = () => {
        if (!mountedRef.current) return;
        setConnected(false);
        reconnectRef.current = setTimeout(connect, RECONNECT_MS);
      };
      ws.onmessage = (event) => {
        if (!mountedRef.current) return;
        let msg: T;
        try {
          msg = JSON.parse(event.data);
        } catch {
          return;
        }
        handlerRef.current(msg);
      };
    };

    connect();
    return () => {
      mountedRef.current = false;
      clearTimeout(reconnectRef.current);
      wsRef.current?.close();
    };
  }, [url]);

  return { wsRef, connected };
}
