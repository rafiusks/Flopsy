import { loadJSON, saveJSON } from "./storage";

export const preferenceKeys = {
  onboardingDone: "flopsy:onboarding-done",
  sidebarExpanded: "flopsy:sidebar-expanded",
  prompt: "flopsy:prompt",
  negativePrompt: "flopsy:negative-prompt",
  showNegative: "flopsy:show-negative",
  modelsTab: "flopsy:models-tab",
  discoverFilters: "flopsy:discover-filters",
  generationSettings: (modelId: string) => `flopsy:settings:${modelId}`,
} as const;

export function hasPreference(key: string): boolean {
  try {
    return localStorage.getItem(key) !== null;
  } catch {
    return false;
  }
}

export function getStringPreference(key: string, fallback = ""): string {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

export function setStringPreference(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // localStorage unavailable or quota exceeded — non-fatal
  }
}

export function getPreference<T>(key: string, fallback: T): T {
  return loadJSON<T>(key) ?? fallback;
}

export function getOptionalPreference<T>(key: string): T | null {
  return loadJSON<T>(key);
}

export function setPreference(key: string, value: unknown): void {
  saveJSON(key, value);
}
