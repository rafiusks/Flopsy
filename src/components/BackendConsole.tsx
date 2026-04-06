/**
 * BackendConsole — real-time backend log viewer.
 *
 * Shows a filterable stream of Python log messages from the backend.
 * Module and level filter pills toggle visibility. Auto-scrolls to
 * bottom, pauses on scroll-up with a jump-to-bottom button.
 */

import { useState, useEffect, useRef, useMemo } from "react";
import { useBackendLogs } from "../hooks/useBackendLogs";

const MODULE_COLORS: Record<string, string> = {
  engine: "#818cf8",
  diffusers: "#4ade80",
  mlx: "#c084fc",
  queue: "#facc15",
  server: "rgba(255,255,255,0.4)",
  coreml: "#38bdf8",
  upscaler: "#fb923c",
  face_restore: "#f472b6",
};

const MODULE_NAMES = Object.keys(MODULE_COLORS);
const LEVEL_NAMES = ["INFO", "WARNING", "ERROR"] as const;
const DEFAULT_COLOR = "rgba(255,255,255,0.5)";

function getModuleColor(mod: string): string {
  return MODULE_COLORS[mod] ?? DEFAULT_COLOR;
}

export default function BackendConsole() {
  const { logs, connected } = useBackendLogs();

  const [enabledModules, setEnabledModules] = useState<Set<string>>(
    () => new Set(MODULE_NAMES),
  );
  const [enabledLevels, setEnabledLevels] = useState<Set<string>>(
    () => new Set(LEVEL_NAMES),
  );

  const logRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);

  const toggleModule = (mod: string) => {
    setEnabledModules((prev) => {
      const next = new Set(prev);
      if (next.has(mod)) next.delete(mod);
      else next.add(mod);
      return next;
    });
  };

  const toggleLevel = (level: string) => {
    setEnabledLevels((prev) => {
      const next = new Set(prev);
      if (next.has(level)) next.delete(level);
      else next.add(level);
      return next;
    });
  };

  const filteredLogs = useMemo(
    () =>
      logs.filter(
        (l) => enabledModules.has(l.module) && enabledLevels.has(l.level),
      ),
    [logs, enabledModules, enabledLevels],
  );

  useEffect(() => {
    if (autoScroll && logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [filteredLogs, autoScroll]);

  const handleScroll = () => {
    const el = logRef.current;
    if (!el) return;
    const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 30;
    setAutoScroll(atBottom);
  };

  const jumpToBottom = () => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
    setAutoScroll(true);
  };

  const levelColor = (level: string) => {
    if (level === "ERROR") return "#fca5a5";
    if (level === "WARNING") return "#fde68a";
    return undefined;
  };

  return (
    <div className="console">
      {/* Filter bar */}
      <div className="console__filters">
        <span className="console__filter-label">Modules</span>
        {MODULE_NAMES.map((mod) => (
          <button
            key={mod}
            className={`console__pill ${enabledModules.has(mod) ? "console__pill--active" : ""}`}
            style={
              enabledModules.has(mod)
                ? { borderColor: getModuleColor(mod), color: getModuleColor(mod), background: `${getModuleColor(mod)}20` }
                : undefined
            }
            onClick={() => toggleModule(mod)}
          >
            {mod}
          </button>
        ))}

        <span className="console__filter-sep" />

        <span className="console__filter-label">Level</span>
        {LEVEL_NAMES.map((level) => (
          <button
            key={level}
            className={`console__pill ${enabledLevels.has(level) ? "console__pill--active" : ""}`}
            onClick={() => toggleLevel(level)}
          >
            {level}
          </button>
        ))}
      </div>

      {/* Log area */}
      <div className="console__log" ref={logRef} onScroll={handleScroll}>
        {filteredLogs.map((line, i) => (
          <div
            key={i}
            className={`console__line ${line.level === "ERROR" ? "console__line--error" : line.level === "WARNING" ? "console__line--warning" : ""}`}
          >
            <span className="console__timestamp">{line.timestamp}</span>
            <span className="console__module" style={{ color: getModuleColor(line.module) }}>
              {line.module}
            </span>
            <span className="console__message" style={levelColor(line.level) ? { color: levelColor(line.level) } : undefined}>
              {line.message}
            </span>
          </div>
        ))}
      </div>

      {/* Jump to bottom */}
      {!autoScroll && (
        <button className="console__jump" onClick={jumpToBottom}>
          ↓ Jump to bottom
        </button>
      )}

      {/* Status bar */}
      <div className="console__status">
        <span className={connected ? "console__dot console__dot--on" : "console__dot console__dot--off"} />
        <span>{connected ? "Connected" : "Disconnected"}</span>
        <span>
          {logs.length} lines
          {filteredLogs.length < logs.length && ` (showing ${filteredLogs.length})`}
        </span>
        <span className="console__status-right">
          {autoScroll ? "Auto-scroll ON" : "Auto-scroll paused"}
        </span>
      </div>
    </div>
  );
}
