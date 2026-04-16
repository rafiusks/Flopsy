/**
 * IconRail — vertical nav sidebar.
 *
 * Icons only when collapsed, icons + labels when expanded.
 * Toggle lives in TopBar (next to traffic lights), not here.
 */

import { useRef, useEffect, useState } from "react";
import Icon from "./Icon";

export type AppSection = "generate" | "models" | "gallery" | "console" | "library" | "chat" | "settings";

interface Props {
  active: AppSection;
  onChange: (section: AppSection) => void;
  expanded: boolean;
  modelBrowserHasUpdate?: boolean;
  queueCount?: number;
  queueOpen?: boolean;
  onToggleQueue?: () => void;
}

interface NavItem {
  id: AppSection;
  icon: string;
  label: string;
  shortcut?: string;
}

const TOP_ITEMS: NavItem[] = [
  { id: "generate", icon: "sparkle", label: "Generate", shortcut: "⌘1" },
  { id: "models", icon: "cube", label: "Models", shortcut: "⌘M" },
  { id: "gallery", icon: "grid", label: "Gallery", shortcut: "⌘2" },
  { id: "console", icon: "terminal", label: "Console", shortcut: "⌘3" },
  { id: "library", icon: "book", label: "Library", shortcut: "⌘4" },
  { id: "chat", icon: "chat", label: "Chat", shortcut: "⌘5" },
];

export default function IconRail({
  active,
  onChange,
  expanded,
  modelBrowserHasUpdate,
  queueCount,
  queueOpen,
  onToggleQueue,
}: Props) {
  const btnRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const queueRef = useRef<HTMLButtonElement | null>(null);
  const [indicatorTop, setIndicatorTop] = useState(0);

  const activeTopIndex = TOP_ITEMS.findIndex((item) => item.id === active);

  useEffect(() => {
    requestAnimationFrame(() => {
      if (queueOpen && queueRef.current) {
        setIndicatorTop(queueRef.current.offsetTop);
      } else if (activeTopIndex >= 0 && btnRefs.current[activeTopIndex]) {
        setIndicatorTop(btnRefs.current[activeTopIndex]!.offsetTop);
      }
    });
  }, [activeTopIndex, queueOpen, expanded]);

  const showIndicator = activeTopIndex >= 0 || queueOpen;

  return (
    <nav className={`icon-rail ${expanded ? "icon-rail--expanded" : ""}`}>
      {showIndicator && (
        <div
          className="icon-rail__indicator"
          style={{ transform: `translateY(${indicatorTop}px)` }}
        />
      )}

      {/* Nav items */}
      <div className="icon-rail__nav">
        {TOP_ITEMS.map((item, i) => (
          <button
            key={item.id}
            ref={(el) => { btnRefs.current[i] = el; }}
            className={`icon-rail__btn ${active === item.id && !queueOpen ? "icon-rail__btn--active" : ""}`}
            aria-current={active === item.id && !queueOpen ? "page" : undefined}
            onClick={() => onChange(item.id)}
            data-tooltip={!expanded ? `${item.label}${item.shortcut ? ` (${item.shortcut})` : ""}` : undefined}
          >
            <span className="icon-rail__icon">
              <Icon name={item.icon} size={22} />
            </span>
            {expanded && <span className="icon-rail__label">{item.label}</span>}
            {item.id === "models" && modelBrowserHasUpdate && (
              <span className="icon-rail__badge" />
            )}
          </button>
        ))}
      </div>

      {/* Bottom — queue */}
      <div className="icon-rail__bottom">
        {onToggleQueue && (
          <button
            ref={queueRef}
            className={`icon-rail__btn ${queueOpen ? "icon-rail__btn--active" : ""}`}
            onClick={onToggleQueue}
            data-tooltip={!expanded ? "Job Queue" : undefined}
          >
            <span className="icon-rail__icon">
              <Icon name="layers" size={22} />
            </span>
            {expanded && <span className="icon-rail__label">Queue</span>}
            {(queueCount ?? 0) > 0 && (
              <span className="icon-rail__badge icon-rail__badge--count icon-rail__badge--active">
                {queueCount}
              </span>
            )}
          </button>
        )}
      </div>
    </nav>
  );
}
