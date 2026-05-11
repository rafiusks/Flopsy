import { useEffect, useRef, useState } from "react";
import { platform } from "@tauri-apps/plugin-os";
import Onboarding from "./components/Onboarding";
import IconRail from "./components/IconRail";
import TopBar from "./components/TopBar";
import HardwareFooter from "./components/HardwareFooter";
import SettingsPanel from "./components/SettingsPanel";
import GenerateView from "./components/GenerateView";
import ModelsScreen from "./components/ModelsScreen";
import Gallery from "./components/Gallery";
import BackendConsole from "./components/BackendConsole";
import Library from "./components/Library";
import ChatView from "./components/ChatView";
import ToastContainer from "./components/Toast";
import QueuePanel from "./components/QueuePanel";
import { useBackendStatus } from "./hooks/useBackend";
import { hasPreference, preferenceKeys, setStringPreference } from "./lib/preferences";
import { useAppNavigation } from "./hooks/useAppNavigation";
import { useGenerationController } from "./hooks/useGenerationController";
import { ModelCatalogProvider, useModelCatalog } from "./hooks/useModelCatalog";
import { useQueueController } from "./hooks/useQueueController";
import { useToasts } from "./hooks/useToasts";
import type { RemoteModelInfo } from "./lib/apiTypes";

export default function App() {
  const { connected, checking, error } = useBackendStatus();

  // Detect macOS for traffic light padding
  useEffect(() => {
    try {
      const os = platform();
      if (os === "macos") document.body.classList.add("app--macos");
    } catch {
      // Not running in Tauri (e.g., browser dev mode) — skip
    }
  }, []);

  // Startup / connection screen
  if (checking || !connected) {
    return (
      <div className="app-startup">
        <span className="app-startup__rabbit">🐰</span>
        <h1>Flopsy</h1>
        <p className="app-startup__tagline">The image gen tool that doesn't suck.</p>
        <div
          className={`app-startup__status ${error ? "app-startup__status--error" : ""}`}
          role={error ? "alert" : "status"}
        >
          {!error && <div className="app-startup__spinner" />}
          <span>{error ?? (checking ? "Starting backend..." : "Connecting...")}</span>
        </div>
        {error && <p className="app-startup__hint">Still retrying in the background.</p>}
      </div>
    );
  }

  return (
    <ModelCatalogProvider>
      <AppShell backendConnected={connected} />
    </ModelCatalogProvider>
  );
}

function AppShell({ backendConnected }: { backendConnected: boolean }) {
  const {
    hardware,
    models,
    refreshModels,
    discoverModels,
    discoverError,
    downloadTasks,
    refreshDiscover,
    getDownloadVariants,
    startModelDownload,
  } = useModelCatalog();
  const {
    activeJobs,
    runningJob,
    connected: queueConnected,
    cancelJob,
    submitJob,
    lastCompleted,
    lastFailed,
    queueOpen,
    queueCount,
    toggleQueue,
    closeQueue,
  } = useQueueController();
  const [showOnboarding, setShowOnboarding] = useState(
    () => !hasPreference(preferenceKeys.onboardingDone)
  );
  const {
    activeSection,
    sectionParams,
    sidebarExpanded,
    navigate,
    selectSection,
    toggleSidebar,
  } = useAppNavigation();
  const { toasts, addToast, dismissToast } = useToasts();
  const {
    selectedModel,
    modelLoaded,
    settings,
    remixEntry,
    setSelectedModel,
    setRemixEntry,
    updateSettings,
    handleResetSettings,
    handleGenerate,
    handleEject,
    handleOnboardingDownload,
    handleRemix,
    handleLoadPreset,
    handleSavePreset,
    handleModelSelectFromBrowser,
  } = useGenerationController({
    models,
    showOnboarding,
    submitJob,
    addToast,
    navigate,
    lastFailed,
  });

  // Refresh image models after leaving Models (picks up new downloads)
  const prevSection = useRef(activeSection);
  useEffect(() => {
    const wasModels = prevSection.current === "models";
    prevSection.current = activeSection;
    if (wasModels && activeSection !== "models") {
      refreshModels();
    }
  }, [activeSection, refreshModels]);

  const handleOnboardingComplete = () => {
    setStringPreference(preferenceKeys.onboardingDone, "1");
    setShowOnboarding(false);
  };

  const handleOnboardingRemoteDownload = async (model: RemoteModelInfo) => {
    const variants = await getDownloadVariants(model.id);
    const selected = variants.find((variant) =>
      variant.is_recommended && variant.compatibility !== "no_space"
    ) ?? variants.find((variant) => variant.compatibility !== "no_space");

    if (!selected) {
      throw new Error("No downloadable variant has enough free disk space.");
    }

    await startModelDownload(model, selected.key);
    addToast({
      type: "info",
      title: "Download started",
      message: `${model.name} is downloading. Progress stays visible here until it finishes.`,
      autoDismiss: 5000,
    });
  };

  // Onboarding (first run)
  if (showOnboarding) {
    return (
      <Onboarding
        hardware={hardware}
        models={models}
        remoteModels={discoverModels}
        remoteError={discoverError}
        downloadTasks={downloadTasks}
        onComplete={handleOnboardingComplete}
        onUseLocalModel={handleOnboardingDownload}
        onDownloadModel={handleOnboardingRemoteDownload}
        onLoadRemoteModels={refreshDiscover}
        onRefreshModels={refreshModels}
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
          onChange={selectSection}
          expanded={sidebarExpanded}
          queueCount={queueCount}
          queueOpen={queueOpen}
          onToggleQueue={toggleQueue}
        />

        <div className="app__workspace">

          {/* Section: Generate */}
          {activeSection === "generate" && (
            <div className="app__main">
              <SettingsPanel
                models={models}
                selectedModel={selectedModel}
                onSelectModel={setSelectedModel}
                onBrowseModels={() => navigate("models")}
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
                lastFailed={lastFailed}
                runningJob={runningJob}
                activeJobs={activeJobs}
                onCancelJob={cancelJob}
                remixEntry={remixEntry}
                onRemixConsumed={() => setRemixEntry(null)}
              />
            </div>
          )}

          {/* Section: Models */}
          {activeSection === "models" && (
            <div className="app__section">
              <ModelsScreen
                onSelectModel={handleModelSelectFromBrowser}
                initialTab={sectionParams.tab as string | undefined}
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
                initialMode={(sectionParams.view ?? sectionParams.mode) as string | undefined}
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
          onClose={closeQueue}
        />
      )}

      <HardwareFooter hardware={hardware} backendConnected={backendConnected} />

      {/* Toast notifications */}
      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
