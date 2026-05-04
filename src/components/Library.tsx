/**
 * Library — tab shell with Variables / Saved Prompts sub-tabs.
 */

import { useCallback, useRef, useState } from "react";
import { save, open } from "@tauri-apps/plugin-dialog";
import { writeTextFile, readTextFile } from "@tauri-apps/plugin-fs";
import VariableEditor from "./VariableEditor";
import SavedPromptEditor from "./SavedPromptEditor";
import { useLibrary } from "../hooks/useLibrary";
import type { SavedPrompt } from "../lib/apiTypes";
import { libraryClient } from "../lib/apiClients/libraryClient";
import { getErrorMessage } from "../lib/formatting";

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
    refetch,
    createVariable,
    updateVariable,
    renameVariable,
    deleteVariable,
    updatePrompt,
    deletePrompt,
  } = useLibrary();
  const [importExportStatus, setImportExportStatus] = useState("");
  const statusTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const flashStatus = useCallback((msg: string, ms = 3000) => {
    if (statusTimerRef.current) clearTimeout(statusTimerRef.current);
    setImportExportStatus(msg);
    statusTimerRef.current = setTimeout(() => setImportExportStatus(""), ms);
  }, []);

  const savedPromptCount = useCallback(
    (varName: string) => {
      const pattern = new RegExp("\\$" + varName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?![a-z0-9_])");
      return prompts.filter((p) => pattern.test(p.prompt) || pattern.test(p.negative_prompt)).length;
    },
    [prompts],
  );

  const handleExport = async () => {
    try {
      const data = await libraryClient.export();
      const path = await save({
        defaultPath: "flopsy-library.json",
        filters: [{ name: "JSON", extensions: ["json"] }],
      });
      if (path) {
        await writeTextFile(path, JSON.stringify(data, null, 2));
        flashStatus("Library exported.");
      }
    } catch (e) {
      console.error(e);
      flashStatus(getErrorMessage(e, "Export failed."));
    }
  };

  const handleImport = async () => {
    try {
      const selected = await open({
        multiple: false,
        filters: [{ name: "JSON", extensions: ["json"] }],
      });
      if (!selected) return;
      const content = await readTextFile(selected);
      const data = JSON.parse(content);
      const mode = window.confirm(
        "Replace existing library?\n\nOK = Replace all (overwrites current data)\nCancel = Merge (adds new entries, renames collisions)",
      )
        ? "replace"
        : "merge";
      const result = await libraryClient.import(mode, data);
      await refetch();
      const parts = [`Imported ${result.imported_variables} variables, ${result.imported_prompts} prompts.`];
      if (result.conflicts.length > 0) {
        parts.push(`${result.conflicts.length} name collision(s) renamed.`);
      }
      flashStatus(parts.join(" "), 5000);
    } catch (e) {
      console.error(e);
      flashStatus(getErrorMessage(e, "Import failed."));
    }
  };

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
        <span className="library__tab-spacer" />
        <button className="library__io-btn" onClick={handleExport}>
          Export
        </button>
        <button className="library__io-btn" onClick={handleImport}>
          Import
        </button>
      </div>
      {importExportStatus && (
        <div className="library__status">{importExportStatus}</div>
      )}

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
