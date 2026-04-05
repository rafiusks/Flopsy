/**
 * TopBar — full-width window chrome row.
 *
 * Contains: traffic light clearance + sidebar toggle.
 * Acts as Tauri drag region.
 */

import Icon from "./Icon";

interface Props {
  sidebarExpanded: boolean;
  onToggleSidebar: () => void;
}

export default function TopBar({ sidebarExpanded, onToggleSidebar }: Props) {
  return (
    <header className="topbar" data-tauri-drag-region>
      <button
        className="topbar__sidebar-toggle"
        onClick={onToggleSidebar}
        aria-label={sidebarExpanded ? "Collapse sidebar" : "Expand sidebar"}
      >
        <Icon name="sidebar" size={18} strokeWidth={1.5} />
      </button>
      <span className="topbar__title">Flopsy</span>
    </header>
  );
}
