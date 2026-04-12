/**
 * Library — tab shell with Variables / Saved Prompts sub-tabs.
 */

import { useCallback, useState } from "react";
import VariableEditor from "./VariableEditor";
import SavedPromptEditor from "./SavedPromptEditor";
import { useLibrary } from "../hooks/useLibrary";
import { SavedPrompt } from "../lib/api";

type SubTab = "variables" | "prompts";

interface Props {
  onLoadPreset: (preset: SavedPrompt) => void;
}

export default function Library({ onLoadPreset }: Props) {
  const [subTab, setSubTab] = useState<SubTab>("variables");
  const [selectedVarId, setSelectedVarId] = useState<string | null>(null);
  const [selectedPromptId, setSelectedPromptId] = useState<string | null>(null);
  const {
    variables,
    prompts,
    loading,
    error,
    createVariable,
    updateVariable,
    renameVariable,
    deleteVariable,
    updatePrompt,
    deletePrompt,
  } = useLibrary();

  const savedPromptCount = useCallback(
    (varName: string) => {
      const pattern = new RegExp("\\$" + varName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?![a-z0-9_])");
      return prompts.filter((p) => pattern.test(p.prompt) || pattern.test(p.negative_prompt)).length;
    },
    [prompts],
  );

  if (loading) {
    return <div className="library__loading">Loading library...</div>;
  }
  if (error) {
    return <div className="library__error">Library error: {error}</div>;
  }

  return (
    <div className="library">
      <div className="library__tabs">
        <button
          className={`library__tab ${
            subTab === "variables" ? "library__tab--active" : ""
          }`}
          onClick={() => setSubTab("variables")}
        >
          Variables
        </button>
        <button
          className={`library__tab ${
            subTab === "prompts" ? "library__tab--active" : ""
          }`}
          onClick={() => setSubTab("prompts")}
        >
          Saved Prompts
        </button>
      </div>

      <div className="library__content">
        {subTab === "variables" && (
          <VariableEditor
            variables={variables}
            selectedId={selectedVarId}
            onSelect={setSelectedVarId}
            onCreate={async (name, values) => {
              const v = await createVariable({ name, values });
              setSelectedVarId(v.id);
            }}
            onUpdate={updateVariable}
            onRename={renameVariable}
            onDelete={deleteVariable}
            savedPromptCount={savedPromptCount}
          />
        )}
        {subTab === "prompts" && (
          <SavedPromptEditor
            prompts={prompts}
            selectedId={selectedPromptId}
            onSelect={setSelectedPromptId}
            onUpdate={updatePrompt}
            onDelete={deletePrompt}
            onLoad={onLoadPreset}
          />
        )}
      </div>
    </div>
  );
}
