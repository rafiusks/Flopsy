import { useCallback, useEffect, useState } from "react";
import { AppSection } from "../components/IconRail";
import { getStringPreference, preferenceKeys, setStringPreference } from "../lib/preferences";

export type SectionParams = Record<string, unknown>;

export function useAppNavigation() {
  const [activeSection, setActiveSection] = useState<AppSection>("generate");
  const [sectionParams, setSectionParams] = useState<SectionParams>({});
  const [sidebarExpanded, setSidebarExpanded] = useState(
    () => getStringPreference(preferenceKeys.sidebarExpanded) === "true"
  );

  const navigate = useCallback((section: AppSection, params?: SectionParams) => {
    setActiveSection(section);
    setSectionParams(params ?? {});
  }, []);

  const selectSection = useCallback((section: AppSection) => {
    setActiveSection(section);
    setSectionParams({});
  }, []);

  const toggleSidebar = useCallback(() => {
    setSidebarExpanded((prev) => {
      const next = !prev;
      setStringPreference(preferenceKeys.sidebarExpanded, String(next));
      return next;
    });
  }, []);

  useEffect(() => {
    if (Object.keys(sectionParams).length === 0) return;
    const timer = setTimeout(() => setSectionParams({}), 0);
    return () => clearTimeout(timer);
  }, [sectionParams]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (!e.metaKey && !e.ctrlKey) return;

      if (e.key === "m") {
        e.preventDefault();
        setSectionParams({});
        setActiveSection((section) => (section === "models" ? "generate" : "models"));
      } else if (e.key === "1") {
        e.preventDefault();
        selectSection("generate");
      } else if (e.key === "2") {
        e.preventDefault();
        selectSection("gallery");
      } else if (e.key === "3") {
        e.preventDefault();
        selectSection("console");
      } else if (e.key === "4") {
        e.preventDefault();
        selectSection("library");
      } else if (e.key === "5") {
        e.preventDefault();
        selectSection("chat");
      }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [selectSection]);

  return {
    activeSection,
    sectionParams,
    sidebarExpanded,
    navigate,
    selectSection,
    toggleSidebar,
  };
}
