/**
 * Library — tab shell with Variables / Saved Prompts sub-tabs.
 */

import { useState } from "react";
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
    deleteVariable,
    updatePrompt,
    deletePrompt,
  } = useLibrary();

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
            onUpdate={async (id, patch) => {
              await updateVariable(id, patch);
            }}
            onDelete={deleteVariable}
          />
        )}
        {subTab === "prompts" && (
          <SavedPromptEditor
            prompts={prompts}
            selectedId={selectedPromptId}
            onSelect={setSelectedPromptId}
            onUpdate={async (id, patch) => {
              await updatePrompt(id, patch);
            }}
            onDelete={deletePrompt}
            onLoad={onLoadPreset}
          />
        )}
      </div>
    </div>
  );
}
