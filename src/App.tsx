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

import { useEffect, useState, useCallback } from "react";
import Onboarding from "./components/Onboarding";
import IconRail, { AppSection } from "./components/IconRail";
import TopBar from "./components/TopBar";
import HardwareFooter from "./components/HardwareFooter";
import SettingsPanel, { GenerationSettings } from "./components/SettingsPanel";
import GenerateView from "./components/GenerateView";
import ModelBrowser from "./components/ModelBrowser";
import Gallery from "./components/Gallery";
import ToastContainer, { ToastData } from "./components/Toast";
import { useBackendStatus, useHardware, useModels } from "./hooks/useBackend";
import { useGenerate } from "./hooks/useGenerate";
import { ModelInfo, api } from "./lib/api";

export default function App() {
  const { connected, checking } = useBackendStatus();
  const { hardware, refresh: refreshHw } = useHardware();
  const { models, refresh: refreshModels } = useModels();
  const { generate, cancel, status, progress, preview, result, error, loadingMessage } = useGenerate();
  const generating = status === "generating";
  const modelLoading = status === "loading";
  const [selectedModel, setSelectedModel] = useState<ModelInfo | null>(null);
  const [modelLoaded, setModelLoaded] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(
    () => !localStorage.getItem("flopsy:onboarding-done")
  );
  const [activeSection, setActiveSection] = useState<AppSection>("generate");
  const [toasts, setToasts] = useState<ToastData[]>([]);

  const [settings, setSettings] = useState<GenerationSettings>({
    width: 1024,
    height: 1024,
    steps: 25,
    guidanceScale: 7.5,
    seed: null,
  });

  // Toast helpers
  const addToast = useCallback((toast: Omit<ToastData, "id">) => {
    const id = Date.now().toString();
    setToasts((prev) => [...prev, { ...toast, id }]);
    return id;
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  // Fetch hardware and models on connect, and refresh models when leaving model browser
  useEffect(() => {
    if (connected) {
      refreshHw();
      refreshModels();
    }
  }, [connected]);

  useEffect(() => {
    if (activeSection !== "models") {
      refreshModels();
    }
  }, [activeSection]);

  // Sync defaults when model changes
  useEffect(() => {
    if (selectedModel) {
      setSettings((prev) => ({
        ...prev,
        width: selectedModel.default_width,
        height: selectedModel.default_height,
        steps: selectedModel.default_steps,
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
        } else if (e.key === ",") {
          e.preventDefault();
          setActiveSection("settings");
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const handleGenerate = (prompt: string, negativePrompt: string) => {
    if (!selectedModel) return;
    setModelLoaded(true);
    generate({
      model_id: selectedModel.id,
      prompt,
      negative_prompt: negativePrompt,
      width: settings.width,
      height: settings.height,
      steps: settings.steps,
      guidance_scale: settings.guidanceScale,
      seed: settings.seed,
    });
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
      <div className="app__body">
        <IconRail active={activeSection} onChange={setActiveSection} />

        <div className="app__workspace">
          <TopBar
            models={models}
            selectedModel={selectedModel}
            onSelectModel={setSelectedModel}
            onEject={handleEject}
            onGetModels={() => setActiveSection("models")}
            modelLoaded={modelLoaded}
          />

          {/* Section: Generate */}
          {activeSection === "generate" && (
            <div className="app__main">
              <SettingsPanel
                selectedModel={selectedModel}
                settings={settings}
                onSettingsChange={setSettings}
              />
              <GenerateView
                selectedModel={selectedModel}
                generating={generating}
                loading={modelLoading}
                loadingMessage={loadingMessage}
                result={result}
                error={error}
                progress={progress}
                preview={preview}
                onGenerate={handleGenerate}
                onCancel={cancel}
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
              <Gallery isOpen={true} />
            </div>
          )}

          {/* Section: Settings (placeholder) */}
          {activeSection === "settings" && (
            <div className="app__section app__section--empty">
              <span className="app__section-icon">⚙</span>
              <h2>Settings</h2>
              <p>App preferences, model cache, and backend configuration.</p>
              <p className="app__section-hint">Coming soon</p>
            </div>
          )}
        </div>
      </div>

      <HardwareFooter hardware={hardware} backendConnected={connected} />

      {/* Toast notifications */}
      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
