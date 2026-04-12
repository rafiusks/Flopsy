import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";

import("tauri-plugin-mcp")
  .then((m) => m.setupPluginListeners())
  .catch(() => {});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
