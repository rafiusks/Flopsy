import { useState, useEffect, useRef, useCallback, lazy, Suspense } from "react";
import { api, ChatModelEntry, ChatMessage } from "../lib/api";
import { useChat } from "../hooks/useChat";
import Icon from "./Icon";
import { AppSection } from "./IconRail";

const ChatMarkdown = lazy(() => import("./ChatMarkdown"));

interface LocalMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: number;
}

interface Props {
  onNavigate?: (section: AppSection, params?: Record<string, unknown>) => void;
  loadModel?: string;
}

export default function ChatView({ onNavigate, loadModel }: Props) {
  const [messages, setMessages] = useState<LocalMessage[]>([]);
  const [inputText, setInputText] = useState("");
  const [selectedModel, setSelectedModel] = useState<string | null>(null);
  const [availableModels, setAvailableModels] = useState<ChatModelEntry[]>([]);
  const [chatAvailable, setChatAvailable] = useState(true);
  const [loadedModel, setLoadedModel] = useState<string | null>(null);
  const [isModelLoading, setIsModelLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const prevGeneratingRef = useRef(false);
  const mountedRef = useRef(true);

  const {
    isGenerating,
    streamingContent,
    tokensPerSecond,
    sendMessage,
    cancelGeneration,
  } = useChat();

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const status = await api.chat.getStatus();
        setChatAvailable(status.available);
        setLoadedModel(status.loaded_model);
        if (status.loaded_model) setSelectedModel(status.loaded_model);
      } catch {
        /* backend not running */
      }
      try {
        const models = await api.chat.getModels();
        setAvailableModels(Array.isArray(models) ? models : []);
      } catch {
        /* ignore */
      }
    };
    fetchStatus();
  }, []);

  useEffect(() => {
    // Use instant scroll during streaming (per-token churn) and smooth scroll
    // on user-message append + completion. Avoids hundreds of stacked smooth
    // animations during long responses.
    messagesEndRef.current?.scrollIntoView({
      behavior: isGenerating ? "auto" : "smooth",
    });
  }, [messages, streamingContent, isGenerating]);

  useEffect(() => {
    if (prevGeneratingRef.current && !isGenerating && streamingContent) {
      setMessages((prev) => [
        ...prev,
        {
          id: `msg-${Date.now()}`,
          role: "assistant",
          content: streamingContent,
          timestamp: Date.now(),
        },
      ]);
    }
    prevGeneratingRef.current = isGenerating;
  }, [isGenerating, streamingContent]);

  const handleLoadModel = useCallback(async (filename: string) => {
    setIsModelLoading(true);
    setError(null);
    try {
      await api.chat.loadModel(filename);
      for (let i = 0; i < 60; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        if (!mountedRef.current) return;
        const status = await api.chat.getStatus();
        if (!mountedRef.current) return;
        if (status.health === "ok" && status.loaded_model) {
          setLoadedModel(status.loaded_model);
          setIsModelLoading(false);
          textareaRef.current?.focus();
          return;
        }
        if (status.health === "error") {
          throw new Error("Model failed to load");
        }
      }
      throw new Error("Model loading timed out");
    } catch (e) {
      if (!mountedRef.current) return;
      setError(e instanceof Error ? e.message : "Failed to load model");
      setIsModelLoading(false);
    }
  }, []);

  // Capture loadModel on mount so it survives sectionParams clearing
  const pendingLoadModel = useRef(loadModel);
  const loadModelTriggered = useRef(false);
  useEffect(() => {
    const target = pendingLoadModel.current;
    if (target && !loadModelTriggered.current && availableModels.length > 0) {
      loadModelTriggered.current = true;
      handleLoadModel(target);
    }
  }, [availableModels, handleLoadModel]);

  const handleUnloadModel = useCallback(async () => {
    try {
      await api.chat.unloadModel();
      setLoadedModel(null);
    } catch {
      /* ignore */
    }
  }, []);

  const handleSend = useCallback(() => {
    const text = inputText.trim();
    if (!text || isGenerating || !loadedModel) return;

    const userMsg: LocalMessage = {
      id: `msg-${Date.now()}`,
      role: "user",
      content: text,
      timestamp: Date.now(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setInputText("");

    // Build ChatMessage array for the API
    const chatMessages: ChatMessage[] = [...messages, userMsg].map((m) => ({
      role: m.role,
      content: m.content,
    }));
    sendMessage(chatMessages);
  }, [inputText, isGenerating, loadedModel, messages, sendMessage]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const formatSize = (bytes: number) => {
    const gb = bytes / (1024 * 1024 * 1024);
    return gb >= 1
      ? `${gb.toFixed(1)} GB`
      : `${(bytes / (1024 * 1024)).toFixed(0)} MB`;
  };

  // ── Empty state: no binary ────────────────────────────────
  if (!chatAvailable) {
    return (
      <div className="chat-view chat-view--empty">
        <div className="chat-view__empty-icon">
          <Icon name="chat" size={48} />
        </div>
        <h2>Chat requires llama.cpp</h2>
        <p>
          Install via <code>brew install llama.cpp</code>
        </p>
        <p className="chat-view__hint">
          Or set the <code>FLOPSY_LLAMA_SERVER</code> environment variable
        </p>
      </div>
    );
  }

  // ── Main layout ───────────────────────────────────────────
  return (
    <div className="chat-view">
      <div className="chat-view__topbar">
        <select
          className="chat-view__model-select"
          value={selectedModel ?? ""}
          onChange={(e) => {
            const fn = e.target.value;
            if (fn === "__browse__") {
              onNavigate?.("models", { tab: "chat-models" });
              return;
            }
            setSelectedModel(fn);
            if (fn) handleLoadModel(fn);
          }}
          disabled={isModelLoading || isGenerating}
        >
          <option value="">Select a model...</option>
          {availableModels.map((m) => (
            <option key={m.filename} value={m.filename}>
              {m.filename.replace('.gguf', '')} ({formatSize(m.size_bytes)})
            </option>
          ))}
          <option value="__browse__">Browse models →</option>
        </select>

        {loadedModel && (
          <button
            className="chat-view__unload-btn"
            onClick={handleUnloadModel}
            disabled={isGenerating}
            title="Unload model"
          >
            Unload
          </button>
        )}

        <span className="chat-view__status">
          {isModelLoading
            ? "Loading model..."
            : loadedModel
              ? "Ready"
              : "No model loaded"}
        </span>
      </div>

      {error && <div className="chat-view__error">{error}</div>}

      <div className="chat-view__messages">
        <div className="chat-view__stream">
        {messages.length === 0 && !isGenerating && loadedModel && (
          <div className="chat-view__welcome">
            <p>Model loaded. Start chatting!</p>
          </div>
        )}

        {messages.length === 0 && !loadedModel && availableModels.length === 0 && (
          <div className="chat-view__welcome">
            <h3>Download a chat model to get started</h3>
            <p>Browse GGUF models in the Models tab, or place .gguf files in ~/.flopsy/models/gguf/</p>
            <button
              className="chat-view__browse-btn"
              onClick={() => onNavigate?.("models", { tab: "chat-models" })}
              type="button"
            >
              Browse models
            </button>
          </div>
        )}

        {messages.length === 0 && !loadedModel && availableModels.length > 0 && (
          <div className="chat-view__welcome">
            <h3>Select a model to start chatting</h3>
            <p>Pick a model from the dropdown above</p>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`chat-view__bubble chat-view__bubble--${msg.role}`}
          >
            {msg.role === "assistant" ? (
              <Suspense fallback={<span>{msg.content}</span>}>
                <ChatMarkdown content={msg.content} />
              </Suspense>
            ) : (
              <span>{msg.content}</span>
            )}
          </div>
        ))}

        {isGenerating && streamingContent && (
          <div className="chat-view__bubble chat-view__bubble--assistant">
            <Suspense fallback={<span>{streamingContent}</span>}>
              <ChatMarkdown content={streamingContent} />
            </Suspense>
          </div>
        )}

        {isGenerating && !streamingContent && (
          <div className="chat-view__bubble chat-view__bubble--assistant chat-view__bubble--thinking">
            <span className="chat-view__dots">...</span>
          </div>
        )}

        {tokensPerSecond !== null && !isGenerating && messages.length > 0 && (
          <div className="chat-view__tps">
            {tokensPerSecond.toFixed(1)} tok/s
          </div>
        )}

        <div ref={messagesEndRef} />
        </div>
      </div>

      <div className="chat-view__inputbar">
        <textarea
          ref={textareaRef}
          className="chat-view__textarea"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={loadedModel ? "Type a message..." : "Load a model first"}
          disabled={!loadedModel || isModelLoading}
          rows={1}
        />
        {isGenerating ? (
          <button
            className="chat-view__stop-btn"
            onClick={cancelGeneration}
            title="Stop generating"
          >
            <Icon name="layers" size={16} />
          </button>
        ) : (
          <button
            className="chat-view__send-btn"
            onClick={handleSend}
            disabled={!inputText.trim() || !loadedModel}
            title="Send message"
          >
            &#9650;
          </button>
        )}
      </div>

      {isModelLoading && (
        <div className="chat-view__loading-overlay">
          <div className="chat-view__loading-spinner" />
          <span>Loading {selectedModel}...</span>
        </div>
      )}
    </div>
  );
}
