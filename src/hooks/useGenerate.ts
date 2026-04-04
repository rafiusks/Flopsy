/**
 * WebSocket-based generation hook with progress, preview, and cancel support.
 *
 * Connects to ws://127.0.0.1:18423/ws/generate, sends generation params,
 * and receives streaming events: started, step (with optional preview),
 * complete, error, cancelled.
 */

import { useState, useRef, useCallback } from "react";

type GenerationEvent =
  | { type: "started"; model_id: string; backend_name: string }
  | { type: "loading"; message: string }
  | { type: "generating" }
  | { type: "step"; step: number; total_steps: number; preview?: string }
  | { type: "complete"; gallery_id: string; image_url: string; seed_used: number;
      time_seconds: number; iterations_per_second: number; peak_memory_mb: number;
      backend_name: string }
  | { type: "error"; message: string }
  | { type: "cancelled" };

interface GenerateParams {
  model_id: string;
  prompt: string;
  negative_prompt?: string;
  width?: number;
  height?: number;
  steps?: number;
  guidance_scale?: number;
  seed?: number | null;
}

export interface GenerateResult {
  gallery_id: string;
  image_url: string;
  seed_used: number;
  time_seconds: number;
  iterations_per_second: number;
  peak_memory_mb: number;
  backend_name: string;
}

export function useGenerate() {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<"idle" | "loading" | "generating" | "error">("idle");
  const [loadingMessage, setLoadingMessage] = useState<string | null>(null);
  const [progress, setProgress] = useState({ step: 0, total: 0 });
  const [preview, setPreview] = useState<string | null>(null);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const generate = useCallback((params: GenerateParams) => {
    // Prevent duplicate connections
    if (wsRef.current && wsRef.current.readyState <= WebSocket.OPEN) {
      return;
    }

    setError(null);
    setResult(null);
    setPreview(null);

    const ws = new WebSocket("ws://127.0.0.1:18423/ws/generate");
    wsRef.current = ws;

    ws.onopen = () => {
      setStatus("generating");
      setLoadingMessage(null);
      setProgress({ step: 0, total: params.steps ?? 20 });
      ws.send(JSON.stringify({ type: "generate", ...params }));
    };

    ws.onmessage = (event) => {
      const msg: GenerationEvent = JSON.parse(event.data);
      switch (msg.type) {
        case "loading":
          setStatus("loading");
          setLoadingMessage(msg.message);
          break;
        case "started":
          setLoadingMessage(null);
          break;
        case "generating":
          setStatus("generating");
          setLoadingMessage(null);
          break;
        case "step":
          setStatus("generating");
          setProgress({ step: msg.step, total: msg.total_steps });
          if (msg.preview) setPreview(`data:image/jpeg;base64,${msg.preview}`);
          break;
        case "complete":
          setResult(msg);
          setStatus("idle");
          ws.close();
          break;
        case "error":
          setError(msg.message);
          setStatus("error");
          ws.close();
          break;
        case "cancelled":
          setStatus("idle");
          ws.close();
          break;
      }
    };

    ws.onerror = () => {
      setError("WebSocket connection failed");
      setStatus("error");
    };
  }, []);

  const cancel = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
  }, []);

  const reset = useCallback(() => {
    setStatus("idle");
    setResult(null);
    setError(null);
    setPreview(null);
    setProgress({ step: 0, total: 0 });
    setLoadingMessage(null);
  }, []);

  return { generate, cancel, reset, status, progress, preview, result, error, loadingMessage };
}
