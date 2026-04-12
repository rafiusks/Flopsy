use std::process::{Child, Command};
use std::sync::{Mutex, MutexGuard, PoisonError};
use tauri::{Manager, RunEvent};

struct BackendProcess(Mutex<Option<Child>>);

impl BackendProcess {
    fn new() -> Self {
        Self(Mutex::new(None))
    }

    fn lock(&self) -> MutexGuard<'_, Option<Child>> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

fn resolve_backend_path() -> String {
    if let Ok(path) = std::env::var("FLOPSY_BACKEND") {
        return path;
    }
    // Dev-only fallback: CARGO_MANIFEST_DIR is baked at compile time, so this
    // path only works on the build machine. Release builds must set
    // FLOPSY_BACKEND or bundle the backend as a real Tauri sidecar.
    #[cfg(debug_assertions)]
    {
        format!(
            "{}/../backend/.venv/bin/flopsy-backend",
            env!("CARGO_MANIFEST_DIR")
        )
    }
    #[cfg(not(debug_assertions))]
    {
        panic!("FLOPSY_BACKEND must be set in release builds");
    }
}

fn spawn_backend() -> Option<Child> {
    let path = resolve_backend_path();
    match Command::new(&path).spawn() {
        Ok(child) => {
            eprintln!("[flopsy] spawned backend: {} (pid {})", path, child.id());
            Some(child)
        }
        Err(e) => {
            eprintln!("[flopsy] failed to spawn backend at {}: {}", path, e);
            None
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let mut builder = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_os::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init());

    #[cfg(debug_assertions)]
    {
        builder = builder.plugin(tauri_plugin_mcp::init_with_config(
            tauri_plugin_mcp::PluginConfig::new("Flopsy".to_string())
                .start_socket_server(true)
                .socket_path("/tmp/flopsy-mcp.sock".into()),
        ));
    }

    builder
        .manage(BackendProcess::new())
        .setup(|app| {
            *app.state::<BackendProcess>().lock() = spawn_backend();
            #[cfg(debug_assertions)]
            if let Some(window) = app.get_webview_window("main") {
                window.open_devtools();
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while running Flopsy")
        .run(|app_handle, event| {
            if let RunEvent::Exit = event {
                if let Some(mut child) = app_handle.state::<BackendProcess>().lock().take() {
                    if let Err(e) = child.kill() {
                        eprintln!("[flopsy] failed to kill backend: {}", e);
                    }
                    if let Err(e) = child.wait() {
                        eprintln!("[flopsy] failed to reap backend: {}", e);
                    }
                    eprintln!("[flopsy] backend terminated");
                }
            }
        });
}
