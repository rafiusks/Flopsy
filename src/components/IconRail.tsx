/**
 * IconRail — thin vertical nav on the far left.
 *
 * Inspired by LM Studio + Draw Things: a narrow strip of icons
 * for top-level navigation between major app sections.
 *
 * Sections:
 * - Generate (main canvas — the default)
 * - Models (model browser / management)
 * - Gallery (past generations — future)
 * - Settings (app preferences — future)
 */

export type AppSection = "generate" | "models" | "gallery" | "settings";

interface Props {
  active: AppSection;
  onChange: (section: AppSection) => void;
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
  { id: "generate", icon: "✦", label: "Generate", shortcut: "⌘1" },
  { id: "models", icon: "⬡", label: "Models", shortcut: "⌘M" },
  { id: "gallery", icon: "▦", label: "Gallery", shortcut: "⌘2" },
];

const BOTTOM_ITEMS: NavItem[] = [
  { id: "settings", icon: "⚙", label: "Settings", shortcut: "⌘," },
];

export default function IconRail({ active, onChange, modelBrowserHasUpdate, queueCount, queueOpen, onToggleQueue }: Props) {
  return (
    <nav className="icon-rail">
      <div className="icon-rail__top">
        {TOP_ITEMS.map((item) => (
          <button
            key={item.id}
            className={`icon-rail__btn ${active === item.id ? "icon-rail__btn--active" : ""}`}
            onClick={() => onChange(item.id)}
            title={`${item.label}${item.shortcut ? ` (${item.shortcut})` : ""}`}
          >
            <span className="icon-rail__icon">{item.icon}</span>
            <span className="icon-rail__label">{item.label}</span>
            {item.id === "models" && modelBrowserHasUpdate && (
              <span className="icon-rail__badge" />
            )}
          </button>
        ))}
      </div>

      <div className="icon-rail__bottom">
        {onToggleQueue && (
          <button
            className={`icon-rail__btn ${queueOpen ? "icon-rail__btn--active" : ""}`}
            onClick={onToggleQueue}
            title="Job Queue"
          >
            <span className="icon-rail__icon">☰</span>
            <span className="icon-rail__label">Queue</span>
            {(queueCount ?? 0) > 0 && (
              <span className="icon-rail__badge icon-rail__badge--count">
                {queueCount}
              </span>
            )}
          </button>
        )}
        {BOTTOM_ITEMS.map((item) => (
          <button
            key={item.id}
            className={`icon-rail__btn ${active === item.id ? "icon-rail__btn--active" : ""}`}
            onClick={() => onChange(item.id)}
            title={`${item.label}${item.shortcut ? ` (${item.shortcut})` : ""}`}
          >
            <span className="icon-rail__icon">{item.icon}</span>
            <span className="icon-rail__label">{item.label}</span>
          </button>
        ))}
      </div>
    </nav>
  );
}
