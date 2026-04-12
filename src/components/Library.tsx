/**
 * Library — tab shell with Variables / Saved Prompts sub-tabs.
 *
 * Stage 1: Variables populated via useLibrary hook; Saved Prompts stubbed.
 * Stage 2 will replace the stub with SavedPromptEditor.
 */

import { useState } from "react";
import VariableEditor from "./VariableEditor";
import { useLibrary } from "../hooks/useLibrary";

type SubTab = "variables" | "prompts";

export default function Library() {
  const [subTab, setSubTab] = useState<SubTab>("variables");
  const [selectedVarId, setSelectedVarId] = useState<string | null>(null);
  const {
    variables,
    loading,
    error,
    createVariable,
    updateVariable,
    deleteVariable,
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
          <div className="library__stub">
            <p>Saved Prompts — coming in stage 2.</p>
          </div>
        )}
      </div>
    </div>
  );
}
