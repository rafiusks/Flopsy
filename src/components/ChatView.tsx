import { useState, useEffect, useRef, useCallback, lazy, Suspense } from "react";
import type { ChatMessage } from "../lib/apiTypes";
import { useChat } from "../hooks/useChat";
import { useChatModelRuntime } from "../hooks/useChatModelRuntime";
import Icon from "./Icon";
import ChatModelsTab from "./ChatModelsTab";

const ChatMarkdown = lazy(() => import("./ChatMarkdown"));

interface LocalMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: number;
}

interface Props {
  initialMode?: string;
  loadModel?: string;
}

type ChatMode = "chat" | "models";

const normalizeMode = (mode?: string): ChatMode =>
  mode === "models" ? "models" : "chat";

export default function ChatView({ initialMode, loadModel }: Props) {
  const [messages, setMessages] = useState<LocalMessage[]>([]);
  const [inputText, setInputText] = useState("");
  const [mode, setMode] = useState<ChatMode>(() => normalizeMode(initialMode));

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const prevGeneratingRef = useRef(false);

  const {
    isGenerating,
    streamingContent,
    tokensPerSecond,
    sendMessage,
    cancelGeneration,
  } = useChat();

  const handleModelLoaded = useCallback(() => {
    textareaRef.current?.focus();
  }, []);

  const {
    selectedModel,
    setSelectedModel,
    availableModels,
    chatAvailable,
    loadedModel,
    isModelLoading,
    error,
    loadModel: loadChatModel,
    unloadModel: unloadChatModel,
  } = useChatModelRuntime({
    loadModel,
    onModelLoaded: handleModelLoaded,
  });

  useEffect(() => {
    if (initialMode) setMode(normalizeMode(initialMode));
  }, [initialMode]);

  useEffect(() => {
    if (loadModel) setMode("chat");
  }, [loadModel]);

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

  const handleUnloadModel = useCallback(async () => {
    await unloadChatModel();
  }, [unloadChatModel]);

  const handleBrowseModels = useCallback(() => {
    setMode("models");
  }, []);

  const handleLoadInChat = useCallback(
    (filename: string) => {
      setMode("chat");
      void loadChatModel(filename);
    },
    [loadChatModel],
  );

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
        <div className="chat-view__mode-tabs" role="tablist" aria-label="Chat workspace">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "chat"}
            className={mode === "chat" ? "chat-view__mode-tab chat-view__mode-tab--active" : "chat-view__mode-tab"}
            onClick={() => setMode("chat")}
          >
            Chat
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "models"}
            className={mode === "models" ? "chat-view__mode-tab chat-view__mode-tab--active" : "chat-view__mode-tab"}
            onClick={handleBrowseModels}
            disabled={isGenerating}
          >
            Models
          </button>
        </div>

        <select
          className="chat-view__model-select"
          value={selectedModel ?? ""}
          onChange={(e) => {
            const fn = e.target.value;
            if (fn === "__browse__") {
              handleBrowseModels();
              return;
            }
            setSelectedModel(fn);
            if (fn) void loadChatModel(fn);
          }}
          disabled={isModelLoading || isGenerating}
        >
          <option value="">Select a model...</option>
          {availableModels.map((m) => (
            <option key={m.filename} value={m.filename}>
              {m.filename.replace('.gguf', '')} ({formatSize(m.size_bytes)})
            </option>
          ))}
          <option value="__browse__">Manage chat models</option>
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

      {mode === "models" ? (
        <ChatModelsTab onLoadInChat={handleLoadInChat} />
      ) : (
        <>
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
                  <p>Browse GGUF models in this Chat workspace, or place .gguf files in ~/.flopsy/models/gguf/</p>
                  <button
                    className="chat-view__browse-btn"
                    onClick={handleBrowseModels}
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
        </>
      )}

      {isModelLoading && (
        <div className="chat-view__loading-overlay">
          <div className="chat-view__loading-spinner" />
          <span>Loading {selectedModel}...</span>
        </div>
      )}
    </div>
  );
}
