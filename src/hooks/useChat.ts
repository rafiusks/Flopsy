import { useState, useEffect, useCallback, useRef } from "react";
import { WS_BASE_URL, ChatMessage, ChatEvent } from "../lib/api";

const WS_URL = `${WS_BASE_URL}/ws/chat`;

export function useChat() {
  const [isConnected, setIsConnected] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [tokensPerSecond, setTokensPerSecond] = useState<number | null>(null);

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
        if (mountedRef.current) setIsConnected(true);
      };

      ws.onclose = () => {
        if (!mountedRef.current) return;
        setIsConnected(false);
        reconnectRef.current = setTimeout(connect, 2000);
      };

      ws.onmessage = (event) => {
        let msg: ChatEvent;
        try {
          msg = JSON.parse(event.data);
        } catch {
          return;
        }

        if (msg.event === "token") {
          setStreamingContent((prev) => prev + msg.content);
        } else if (msg.event === "done") {
          setIsGenerating(false);
          if (msg.timings?.tokens_per_second) {
            setTokensPerSecond(msg.timings.tokens_per_second);
          }
        } else if (msg.event === "error") {
          setIsGenerating(false);
          setStreamingContent((prev) => prev || msg.message);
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

  const sendMessage = useCallback(
    (messages: ChatMessage[], opts?: { temperature?: number; max_tokens?: number }) => {
      if (wsRef.current?.readyState !== WebSocket.OPEN) return;
      setIsGenerating(true);
      setStreamingContent("");
      setTokensPerSecond(null);
      wsRef.current.send(JSON.stringify({ messages, ...opts }));
    },
    [],
  );

  const cancelGeneration = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ event: "cancel" }));
    }
    setIsGenerating(false);
  }, []);

  return {
    isConnected,
    isGenerating,
    streamingContent,
    tokensPerSecond,
    sendMessage,
    cancelGeneration,
  };
}
