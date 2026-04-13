use std::fs;
use std::path::Path;

fn main() {
    // When the dev-mcp feature is active, inject the MCP bridge capability so
    // the plugin can interact with the webview. Tauri's build step
    // auto-discovers all files in capabilities/, so we copy the file in at
    // build time and remove it otherwise. Don't add the capability to
    // capabilities/default.json — Tauri's compile-time capability resolver
    // hard-fails on unknown permission prefixes when the plugin isn't a
    // dependency.
    let cap_path = Path::new("capabilities/dev-mcp.json");
    if std::env::var("CARGO_FEATURE_DEV_MCP").is_ok() {
        fs::write(
            cap_path,
            r#"{
  "identifier": "dev-mcp",
  "description": "MCP bridge capability (debug builds with --features dev-mcp only)",
  "windows": ["*"],
  "permissions": ["mcp-bridge:default"]
}
"#,
        )
        .expect("failed to write dev-mcp capability");
    } else if cap_path.exists() {
        fs::remove_file(cap_path)
            .unwrap_or_else(|e| eprintln!("warn: could not remove dev-mcp.json: {e}"));
    }

    tauri_build::build()
}
