import { useCallback, useState } from "react";
import type { ChatMessage, ChatEvent } from "../lib/apiTypes";
import { WS_BASE_URL } from "../lib/apiRequest";
import { useReconnectingWebSocket } from "./useReconnectingWebSocket";

const WS_URL = `${WS_BASE_URL}/ws/chat`;

export function useChat() {
  const [isGenerating, setIsGenerating] = useState(false);
  const [streamingContent, setStreamingContent] = useState("");
  const [tokensPerSecond, setTokensPerSecond] = useState<number | null>(null);

  const onMessage = useCallback((msg: ChatEvent) => {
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
  }, []);

  const { wsRef, connected } = useReconnectingWebSocket<ChatEvent>(WS_URL, onMessage);

  const sendMessage = useCallback(
    (messages: ChatMessage[], opts?: { temperature?: number; max_tokens?: number }) => {
      if (wsRef.current?.readyState !== WebSocket.OPEN) return;
      setIsGenerating(true);
      setStreamingContent("");
      setTokensPerSecond(null);
      wsRef.current.send(JSON.stringify({ messages, ...opts }));
    },
    [wsRef],
  );

  const cancelGeneration = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ event: "cancel" }));
    }
    setIsGenerating(false);
  }, [wsRef]);

  return {
    isConnected: connected,
    isGenerating,
    streamingContent,
    tokensPerSecond,
    sendMessage,
    cancelGeneration,
  };
}
