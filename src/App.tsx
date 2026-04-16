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
import SettingsPanel, { GenerationSettings, orientationFromDims } from "./components/SettingsPanel";
import GenerateView from "./components/GenerateView";
import ModelsScreen from "./components/ModelsScreen";
import Gallery from "./components/Gallery";
import BackendConsole from "./components/BackendConsole";
import Library from "./components/Library";
import ChatView from "./components/ChatView";
import ToastContainer, { ToastData } from "./components/Toast";
import QueuePanel from "./components/QueuePanel";
import { useBackendStatus, useHardware, useModels } from "./hooks/useBackend";
import { useJobQueue } from "./hooks/useJobQueue";
import { ModelInfo, GalleryEntry, SavedPrompt, api } from "./lib/api";
import { truncate, getErrorMessage } from "./lib/formatting";
import { loadJSON, saveJSON } from "./lib/storage";
import { parsePins } from "./lib/parsePins";

function settingsKey(modelId: string): string {
  return `flopsy:settings:${modelId}`;
}

function buildRecommendedSettings(model: ModelInfo): GenerationSettings {
  const orientation = orientationFromDims(model.default_width, model.default_height);
  return {
    width: model.default_width,
    height: model.default_height,
    steps: model.default_steps,
    guidanceScale: model.default_guidance_scale,
    seed: null,
    iterations: 1,
    selectedRatio: orientation === "square" ? "1:1" : null,
    orientation,
    sizeMultiplier: 1,
  };
}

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
  const [sectionParams, setSectionParams] = useState<Record<string, unknown>>({});
  const [sidebarExpanded, setSidebarExpanded] = useState(
    () => localStorage.getItem("flopsy:sidebar-expanded") === "true"
  );
  const [queueOpen, setQueueOpen] = useState(false);
  const [ggufDownloadCount, setGgufDownloadCount] = useState(0);
  const [toasts, setToasts] = useState<ToastData[]>([]);
  const [remixEntry, setRemixEntry] = useState<GalleryEntry | null>(null);

  const [settings, setSettings] = useState<GenerationSettings>({
    width: 1024,
    height: 1024,
    steps: 25,
    guidanceScale: 7.5,
    seed: null,
    iterations: 1,
    selectedRatio: "1:1",
    orientation: "square",
    sizeMultiplier: 1,
  });

  const handleNavigate = useCallback((section: AppSection, params?: Record<string, unknown>) => {
    setActiveSection(section);
    setSectionParams(params ?? {});
  }, []);

  useEffect(() => {
    if (Object.keys(sectionParams).length > 0) {
      // Clear params after one render cycle so remount doesn't re-trigger
      const timer = setTimeout(() => setSectionParams({}), 0);
      return () => clearTimeout(timer);
    }
  }, [sectionParams]);

  // Poll active GGUF download count for queue badge
  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const all = await api.getDownloads();
        if (!cancelled) {
          setGgufDownloadCount(
            all.filter((d) => d.model_id.length === 36 && (d.status === "downloading" || d.status === "queued")).length
          );
        }
      } catch { /* ignore */ }
    };
    poll();
    const interval = setInterval(poll, 3000);
    return () => { cancelled = true; clearInterval(interval); };
  }, []);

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

  // Toast helpers — use a counter ref so rapid-fire calls (Promise.all, etc.)
  // don't collide on a same-millisecond Date.now() id.
  const toastIdCounter = useRef(0);
  const addToast = useCallback((toast: Omit<ToastData, "id">) => {
    toastIdCounter.current += 1;
    const id = `t${toastIdCounter.current}`;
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

  useEffect(() => {
    if (!selectedModel) return;
    const persisted = loadJSON<GenerationSettings>(settingsKey(selectedModel.id));
    setSettings(persisted ?? buildRecommendedSettings(selectedModel));
    setModelLoaded(false);
  }, [selectedModel?.id]);

  const selectedModelId = selectedModel?.id;
  const updateSettings = useCallback((next: GenerationSettings) => {
    setSettings(next);
    if (selectedModelId) saveJSON(settingsKey(selectedModelId), next);
  }, [selectedModelId]);

  const handleResetSettings = useCallback(() => {
    if (!selectedModel) return;
    updateSettings(buildRecommendedSettings(selectedModel));
  }, [selectedModel, updateSettings]);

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
        } else if (e.key === "4") {
          e.preventDefault();
          setActiveSection("library");
        } else if (e.key === "5") {
          e.preventDefault();
          setActiveSection("chat");
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const handleGenerate = async (prompt: string, negativePrompt: string) => {
    if (!selectedModel) return;
    setModelLoaded(true);
    const count = Math.max(1, settings.iterations);
    const posParsed = parsePins(prompt);
    const negParsed = parsePins(negativePrompt);
    const pins = { ...posParsed.pins, ...negParsed.pins };
    try {
      // Submit in parallel — the backend worker is single-threaded so ordering
      // comes from the queue, not the order of these fire-and-forget posts.
      await Promise.all(
        Array.from({ length: count }, (_, i) =>
          submitJob("generate", {
            model_id: selectedModel.id,
            prompt: posParsed.cleanPrompt,
            negative_prompt: negParsed.cleanPrompt,
            width: settings.width,
            height: settings.height,
            steps: settings.steps,
            guidance_scale: settings.guidanceScale,
            seed: settings.seed === null ? null : settings.seed + i,
            ...(Object.keys(pins).length > 0 ? { pins } : {}),
          }),
        ),
      );
      addToast({
        type: "info",
        title: count > 1 ? `Queued ${count} jobs` : "Added to queue",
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

  const applySettingsAndNavigate = useCallback((
    model: ModelInfo,
    genSettings: GenerationSettings,
    entry: GalleryEntry,
  ) => {
    saveJSON(settingsKey(model.id), genSettings);
    if (model.id !== selectedModel?.id) {
      setSelectedModel(model);
    } else {
      setSettings(genSettings);
    }
    setRemixEntry(entry);
    setActiveSection("generate");
  }, [selectedModel]);

  const handleRemix = useCallback((entry: GalleryEntry) => {
    const model = models.find((m) => m.id === entry.model_id) ?? selectedModel;
    if (!model) return;

    const orientation = orientationFromDims(entry.width, entry.height);
    applySettingsAndNavigate(model, {
      width: entry.width,
      height: entry.height,
      steps: entry.steps,
      guidanceScale: entry.guidance_scale,
      seed: entry.seed,
      iterations: 1,
      selectedRatio: orientation === "square" ? "1:1" : null,
      orientation,
      sizeMultiplier: 1,
    }, entry);
  }, [models, selectedModel, applySettingsAndNavigate]);

  const handleLoadPreset = useCallback((preset: SavedPrompt) => {
    const model = models.find((m) => m.id === preset.model_id) ?? selectedModel;
    if (!model) {
      addToast({
        type: "error",
        title: "Model not found",
        message: `Model ${preset.model_id} is not available locally.`,
        autoDismiss: 5000,
      });
      return;
    }

    applySettingsAndNavigate(model, {
      width: preset.settings.width,
      height: preset.settings.height,
      steps: preset.settings.steps,
      guidanceScale: preset.settings.guidance_scale,
      seed: preset.settings.seed,
      iterations: 1,
      selectedRatio: null,
      orientation: orientationFromDims(preset.settings.width, preset.settings.height),
      sizeMultiplier: 1,
    }, {
      id: "",
      prompt: preset.prompt,
      negative_prompt: preset.negative_prompt,
      model_id: model.id,
      width: preset.settings.width,
      height: preset.settings.height,
      steps: preset.settings.steps,
      guidance_scale: preset.settings.guidance_scale,
      seed: preset.settings.seed ?? 0,
      time_seconds: 0,
      created_at: "",
      has_image: false,
    });
  }, [models, selectedModel, addToast, applySettingsAndNavigate]);

  const handleSavePreset = useCallback(async (title: string, prompt: string, negativePrompt: string) => {
    if (!selectedModel) return;
    try {
      await api.library.prompts.create({
        title,
        prompt,
        negative_prompt: negativePrompt,
        model_id: selectedModel.id,
        settings: {
          width: settings.width,
          height: settings.height,
          steps: settings.steps,
          guidance_scale: settings.guidanceScale,
          seed: settings.seed,
        },
      });
      addToast({
        type: "success",
        title: "Preset saved",
        message: `"${truncate(title, 30)}" saved to library.`,
        autoDismiss: 3000,
      });
    } catch (e) {
      addToast({
        type: "error",
        title: "Save failed",
        message: getErrorMessage(e, "Failed to save preset"),
        autoDismiss: 5000,
      });
      throw e;
    }
  }, [selectedModel, settings, addToast]);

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
          onChange={(section) => { setActiveSection(section); setSectionParams({}); }}
          expanded={sidebarExpanded}
          queueCount={activeJobs.length + ggufDownloadCount}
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
                onSettingsChange={updateSettings}
                onReset={handleResetSettings}
              />
              <GenerateView
                selectedModel={selectedModel}
                onGenerate={handleGenerate}
                onSavePreset={handleSavePreset}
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
              <ModelsScreen
                models={models}
                onSelectModel={handleModelSelectFromBrowser}
                initialTab={sectionParams.tab as string | undefined}
                onNavigate={handleNavigate}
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

          {activeSection === "library" && (
            <div className="app__section">
              <Library onLoadPreset={handleLoadPreset} />
            </div>
          )}

          {activeSection === "chat" && (
            <div className="app__section">
              <ChatView
                onNavigate={handleNavigate}
                loadModel={sectionParams.loadModel as string | undefined}
              />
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
