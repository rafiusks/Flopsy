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
const LEVEL_NAMES: string[] = ["INFO", "WARNING", "ERROR"];
const DEFAULT_COLOR = "rgba(255,255,255,0.5)";

function getModuleColor(mod: string): string {
  return MODULE_COLORS[mod] ?? DEFAULT_COLOR;
}

function toggleSetItem<T>(setter: React.Dispatch<React.SetStateAction<Set<T>>>, item: T) {
  setter((prev) => {
    const next = new Set(prev);
    if (next.has(item)) next.delete(item);
    else next.add(item);
    return next;
  });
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
    if (atBottom !== autoScroll) setAutoScroll(atBottom);
  };

  const jumpToBottom = () => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
    setAutoScroll(true);
  };

  return (
    <div className="console">
      <div className="console__filters">
        <span className="console__filter-label">Modules</span>
        {MODULE_NAMES.map((mod) => {
          const color = getModuleColor(mod);
          const active = enabledModules.has(mod);
          return (
            <button
              key={mod}
              className={`console__pill ${active ? "console__pill--active" : ""}`}
              style={active ? { borderColor: color, color, background: `${color}20` } : undefined}
              onClick={() => toggleSetItem(setEnabledModules, mod)}
            >
              {mod}
            </button>
          );
        })}

        <span className="console__filter-sep" />

        <span className="console__filter-label">Level</span>
        {LEVEL_NAMES.map((level) => (
          <button
            key={level}
            className={`console__pill ${enabledLevels.has(level) ? "console__pill--active" : ""}`}
            onClick={() => toggleSetItem(setEnabledLevels, level)}
          >
            {level}
          </button>
        ))}
      </div>

      <div className="console__log" ref={logRef} onScroll={handleScroll}>
        {filteredLogs.map((line, i) => {
          const msgColor = line.level === "ERROR" ? "#fca5a5" : line.level === "WARNING" ? "#fde68a" : undefined;
          return (
            <div
              key={`${line.timestamp}-${i}`}
              className={`console__line ${({ ERROR: "console__line--error", WARNING: "console__line--warning" } as Record<string, string>)[line.level] ?? ""}`}
            >
              <span className="console__timestamp">{line.timestamp}</span>
              <span className="console__module" style={{ color: getModuleColor(line.module) }}>
                {line.module}
              </span>
              <span className="console__message" style={msgColor ? { color: msgColor } : undefined}>
                {line.message}
              </span>
            </div>
          );
        })}
      </div>

      {!autoScroll && (
        <button className="console__jump" onClick={jumpToBottom}>
          ↓ Jump to bottom
        </button>
      )}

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
