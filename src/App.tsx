/**
 * Flopsy — main app shell.
 *
 * Layout:
 * ┌───┬──────────────────────────────────────────┐
 * │   │  TopBar: 🐰 Flopsy [ Model ▾ ] ⏏        │
 * │ I ├────────────┬─────────────────────────────┤
 * │ c │  Settings  │                             │
 * │ o │  Panel     │      Canvas / Section       │
 * │ n │  (left)    │                             │
 * │   │            ├─────────────────────────────┤
 * │ R │            │  Prompt bar                 │
 * │ a ├────────────┴─────────────────────────────┤
 * │ i │  HardwareFooter                          │
 * │ l │                                          │
 * └───┴──────────────────────────────────────────┘
 */

import { useEffect, useState, useCallback, useRef } from "react";
import { platform } from "@tauri-apps/plugin-os";
import Onboarding from "./components/Onboarding";
import IconRail, { AppSection } from "./components/IconRail";
import TopBar from "./components/TopBar";
import HardwareFooter from "./components/HardwareFooter";
import SettingsPanel, { GenerationSettings } from "./components/SettingsPanel";
import GenerateView from "./components/GenerateView";
import ModelBrowser from "./components/ModelBrowser";
import Gallery from "./components/Gallery";
import BackendConsole from "./components/BackendConsole";
import ToastContainer, { ToastData } from "./components/Toast";
import QueuePanel from "./components/QueuePanel";
import { useBackendStatus, useHardware, useModels } from "./hooks/useBackend";
import { useJobQueue } from "./hooks/useJobQueue";
import { ModelInfo, GalleryEntry, api } from "./lib/api";
import { truncate, getErrorMessage } from "./lib/formatting";

export default function App() {
  const { connected, checking } = useBackendStatus();
  const { hardware, refresh: refreshHw } = useHardware();
  const { models, refresh: refreshModels } = useModels();
  const { activeJobs, runningJob, connected: queueConnected, cancelJob, submitJob, lastCompleted } = useJobQueue();
  const [selectedModel, setSelectedModel] = useState<ModelInfo | null>(null);
  const [modelLoaded, setModelLoaded] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(
    () => !localStorage.getItem("flopsy:onboarding-done")
  );
  const [activeSection, setActiveSection] = useState<AppSection>("generate");
  const [sidebarExpanded, setSidebarExpanded] = useState(
    () => localStorage.getItem("flopsy:sidebar-expanded") === "true"
  );
  const [queueOpen, setQueueOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastData[]>([]);
  const [remixEntry, setRemixEntry] = useState<GalleryEntry | null>(null);

  const [settings, setSettings] = useState<GenerationSettings>({
    width: 1024,
    height: 1024,
    steps: 25,
    guidanceScale: 7.5,
    seed: null,
    selectedRatio: "1:1",
    orientation: "square",
    sizeMultiplier: 1,
  });

  // Detect macOS for traffic light padding
  useEffect(() => {
    try {
      const os = platform();
      if (os === "macos") document.body.classList.add("app--macos");
    } catch {
      // Not running in Tauri (e.g., browser dev mode) — skip
    }
  }, []);

  const toggleSidebar = useCallback(() => {
    setSidebarExpanded((prev) => {
      const next = !prev;
      localStorage.setItem("flopsy:sidebar-expanded", String(next));
      return next;
    });
  }, []);

  // Toast helpers
  const addToast = useCallback((toast: Omit<ToastData, "id">) => {
    const id = Date.now().toString();
    setToasts((prev) => [...prev, { ...toast, id }]);
    return id;
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  // Fetch hardware and models on connect
  useEffect(() => {
    if (connected) {
      refreshHw();
      refreshModels();
    }
  }, [connected]);

  // Refresh models when entering models tab (picks up new downloads)
  const prevSection = useRef(activeSection);
  useEffect(() => {
    const wasModels = prevSection.current === "models";
    prevSection.current = activeSection;
    if (wasModels && activeSection !== "models") {
      refreshModels();
    }
  }, [activeSection]);

  // Sync defaults when model changes
  useEffect(() => {
    if (selectedModel) {
      const isSquare = selectedModel.default_width === selectedModel.default_height;
      const isLandscape = selectedModel.default_width > selectedModel.default_height;
      setSettings((prev) => ({
        ...prev,
        width: selectedModel.default_width,
        height: selectedModel.default_height,
        steps: selectedModel.default_steps,
        selectedRatio: isSquare ? "1:1" : null,
        orientation: isSquare ? "square" : isLandscape ? "landscape" : "portrait",
        sizeMultiplier: 1,
      }));
      setModelLoaded(false);
    }
  }, [selectedModel?.id]);

  // Auto-select first compatible model (after onboarding)
  useEffect(() => {
    if (!showOnboarding && !selectedModel && models.length > 0) {
      const best = models.find(
        (m) => m.compatibility === "full" || m.compatibility === "compatible"
      );
      if (best) setSelectedModel(best);
    }
  }, [models, showOnboarding]);

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey) {
        if (e.key === "m") {
          e.preventDefault();
          setActiveSection((s) => (s === "models" ? "generate" : "models"));
        } else if (e.key === "1") {
          e.preventDefault();
          setActiveSection("generate");
        } else if (e.key === "2") {
          e.preventDefault();
          setActiveSection("gallery");
        } else if (e.key === "3") {
          e.preventDefault();
          setActiveSection("console");
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const handleGenerate = async (prompt: string, negativePrompt: string) => {
    if (!selectedModel) return;
    setModelLoaded(true);
    try {
      await submitJob("generate", {
        model_id: selectedModel.id,
        prompt,
        negative_prompt: negativePrompt,
        width: settings.width,
        height: settings.height,
        steps: settings.steps,
        guidance_scale: settings.guidanceScale,
        seed: settings.seed,
      });
      addToast({
        type: "info",
        title: "Added to queue",
        message: `Generating "${truncate(prompt, 40)}"`,
        autoDismiss: 3000,
      });
    } catch (e) {
      addToast({
        type: "error",
        title: "Queue error",
        message: getErrorMessage(e, "Failed to submit job"),
        autoDismiss: 5000,
      });
    }
  };

  const handleEject = async () => {
    try {
      await api.unloadModel();
      setModelLoaded(false);
      addToast({
        type: "info",
        title: "Model Unloaded",
        message: "GPU memory freed.",
        autoDismiss: 3000,
      });
    } catch (e) {
      console.error("Failed to eject model:", e);
    }
  };

  const handleOnboardingComplete = () => {
    localStorage.setItem("flopsy:onboarding-done", "1");
    setShowOnboarding(false);
  };

  const handleOnboardingDownload = (model: ModelInfo) => {
    setSelectedModel(model);
    addToast({
      type: "success",
      title: "Model Selected",
      message: `${model.name} is ready. It will download on first generation.`,
      autoDismiss: 5000,
    });
  };

  const handleRemix = useCallback((entry: GalleryEntry) => {
    // Find matching model
    const model = models.find((m) => m.id === entry.model_id);
    if (model) setSelectedModel(model);

    // Apply settings from the gallery entry
    setSettings((prev) => ({
      ...prev,
      width: entry.width,
      height: entry.height,
      steps: entry.steps,
      guidanceScale: entry.guidance_scale,
      seed: entry.seed,
      selectedRatio: null, // Manual dimensions from the original generation
      sizeMultiplier: 1,
    }));

    setRemixEntry(entry);
    setActiveSection("generate");
  }, [models]);

  const handleModelSelectFromBrowser = (model: ModelInfo) => {
    setSelectedModel(model);
    setActiveSection("generate");
  };

  // Startup / connection screen
  if (checking || !connected) {
    return (
      <div className="app-startup">
        <span className="app-startup__rabbit">🐰</span>
        <h1>Flopsy</h1>
        <p className="app-startup__tagline">The image gen tool that doesn't suck.</p>
        <div className="app-startup__status">
          <div className="app-startup__spinner" />
          <span>{checking ? "Starting backend..." : "Connecting..."}</span>
        </div>
      </div>
    );
  }

  // Onboarding (first run)
  if (showOnboarding) {
    return (
      <Onboarding
        hardware={hardware}
        models={models}
        onComplete={handleOnboardingComplete}
        onDownloadModel={handleOnboardingDownload}
      />
    );
  }

  return (
    <div className="app">
      <TopBar
        sidebarExpanded={sidebarExpanded}
        onToggleSidebar={toggleSidebar}
      />
      <div className="app__body">
        <IconRail
          active={activeSection}
          onChange={setActiveSection}
          expanded={sidebarExpanded}
          queueCount={activeJobs.length}
          queueOpen={queueOpen}
          onToggleQueue={() => setQueueOpen((o) => !o)}
        />

        <div className="app__workspace">

          {/* Section: Generate */}
          {activeSection === "generate" && (
            <div className="app__main">
              <SettingsPanel
                models={models}
                selectedModel={selectedModel}
                onSelectModel={setSelectedModel}
                onBrowseModels={() => setActiveSection("models")}
                modelLoaded={modelLoaded}
                onEject={handleEject}
                settings={settings}
                onSettingsChange={setSettings}
              />
              <GenerateView
                selectedModel={selectedModel}
                onGenerate={handleGenerate}
                lastCompleted={lastCompleted}
                runningJob={runningJob}
                remixEntry={remixEntry}
                onRemixConsumed={() => setRemixEntry(null)}
              />
            </div>
          )}

          {/* Section: Models */}
          {activeSection === "models" && (
            <div className="app__section">
              <ModelBrowser
                hardware={hardware}
                onSelect={handleModelSelectFromBrowser}
                isOpen={true}
                onClose={() => setActiveSection("generate")}
              />
            </div>
          )}

          {/* Section: Gallery */}
          {activeSection === "gallery" && (
            <div className="app__section">
              <Gallery refreshTrigger={lastCompleted?.id ?? null} submitJob={submitJob} onRemix={handleRemix} />
            </div>
          )}

          {activeSection === "console" && (
            <div className="app__section">
              <BackendConsole />
            </div>
          )}

        </div>
      </div>

      {queueOpen && (
        <QueuePanel
          activeJobs={activeJobs}
          connected={queueConnected}
          onCancel={cancelJob}
          onClose={() => setQueueOpen(false)}
        />
      )}

      <HardwareFooter hardware={hardware} backendConnected={connected} />

      {/* Toast notifications */}
      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
