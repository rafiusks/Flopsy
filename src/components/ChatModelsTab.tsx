import { AppSection } from "./IconRail";

interface Props {
  onNavigate?: (section: AppSection, params?: Record<string, unknown>) => void;
}

export default function ChatModelsTab({ onNavigate: _onNavigate }: Props) {
  return <div className="chat-models">Chat Models tab — coming soon</div>;
}
