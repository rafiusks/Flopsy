use std::path::{Path, PathBuf};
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

const BACKEND_EXECUTABLE: &str = "flopsy-backend";

fn is_executable_file(path: &Path) -> bool {
    if !path.is_file() {
        return false;
    }

    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        return path
            .metadata()
            .map(|metadata| metadata.permissions().mode() & 0o111 != 0)
            .unwrap_or(false);
    }

    #[cfg(not(unix))]
    {
        true
    }
}

fn resolve_backend_path_from(
    env_backend: Option<PathBuf>,
    resource_dirs: Vec<PathBuf>,
    debug_manifest_dir: Option<&str>,
    debug_assertions: bool,
) -> Result<PathBuf, String> {
    if let Some(path) = env_backend {
        if !path.as_os_str().is_empty() {
            return Ok(path);
        }
    }

    for resource_dir in resource_dirs {
        let bundled = resource_dir.join("backend").join(BACKEND_EXECUTABLE);
        if is_executable_file(&bundled) {
            return Ok(bundled);
        }
    }

    // Dev-only fallback: CARGO_MANIFEST_DIR is baked at compile time, so this
    // path only works on the build machine. Release builds must set
    // FLOPSY_BACKEND or bundle the backend as a real Tauri sidecar.
    if debug_assertions {
        if let Some(manifest_dir) = debug_manifest_dir {
            return Ok(PathBuf::from(manifest_dir)
                .join("../backend/.venv/bin")
                .join(BACKEND_EXECUTABLE));
        }
    }

    Err(
        "Flopsy backend not found. Set FLOPSY_BACKEND or bundle resources/backend/flopsy-backend."
            .into(),
    )
}

fn executable_resource_dir() -> Option<PathBuf> {
    std::env::current_exe()
        .ok()
        .and_then(|path| path.parent().map(|dir| dir.join("resources")))
}

fn backend_resource_dirs(resource_dir: Option<PathBuf>) -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Some(resource_dir) = resource_dir {
        let nested_resource_dir = resource_dir.join("resources");
        dirs.push(resource_dir);
        dirs.push(nested_resource_dir);
    }
    if let Some(exe_resource_dir) = executable_resource_dir() {
        if !dirs.iter().any(|dir| dir == &exe_resource_dir) {
            dirs.push(exe_resource_dir);
        }
    }
    dirs
}

fn resolve_backend_path(resource_dir: Option<PathBuf>) -> Result<PathBuf, String> {
    resolve_backend_path_from(
        std::env::var_os("FLOPSY_BACKEND").map(PathBuf::from),
        backend_resource_dirs(resource_dir),
        Some(env!("CARGO_MANIFEST_DIR")),
        cfg!(debug_assertions),
    )
}

fn spawn_backend(resource_dir: Option<PathBuf>) -> Option<Child> {
    let path = match resolve_backend_path(resource_dir) {
        Ok(path) => path,
        Err(e) => {
            eprintln!("[flopsy] failed to resolve backend path: {}", e);
            return None;
        }
    };
    match Command::new(&path).spawn() {
        Ok(child) => {
            eprintln!(
                "[flopsy] spawned backend: {} (pid {})",
                path.display(),
                child.id()
            );
            Some(child)
        }
        Err(e) => {
            eprintln!(
                "[flopsy] failed to spawn backend at {}: {}",
                path.display(),
                e
            );
            None
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[allow(unused_mut)]
    let mut builder = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_os::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init());

    #[cfg(feature = "dev-mcp")]
    {
        builder = builder.plugin(tauri_plugin_mcp_bridge::init());
    }

    builder
        .manage(BackendProcess::new())
        .setup(|app| {
            let resource_dir = app.path().resource_dir().ok();
            *app.state::<BackendProcess>().lock() = spawn_backend(resource_dir);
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

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn unique_temp_dir(name: &str) -> PathBuf {
        let suffix = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .expect("system time before epoch")
            .as_nanos();
        std::env::temp_dir().join(format!("flopsy-{name}-{suffix}"))
    }

    fn write_fake_executable(path: &Path) {
        fs::write(path, "").expect("create fake backend");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(path, fs::Permissions::from_mode(0o755))
                .expect("make fake backend executable");
        }
    }

    #[test]
    fn resolve_backend_prefers_env_override() {
        let env_path = PathBuf::from("/custom/flopsy-backend");
        let resource_dir = unique_temp_dir("env");

        let resolved = resolve_backend_path_from(
            Some(env_path.clone()),
            vec![resource_dir],
            Some("/debug"),
            true,
        )
        .expect("path should resolve");

        assert_eq!(resolved, env_path);
    }

    #[test]
    fn resolve_backend_uses_bundled_resource_before_debug_fallback() {
        let resource_dir = unique_temp_dir("resource");
        let backend_dir = resource_dir.join("backend");
        fs::create_dir_all(&backend_dir).expect("create backend dir");
        let bundled = backend_dir.join(BACKEND_EXECUTABLE);
        write_fake_executable(&bundled);

        let resolved =
            resolve_backend_path_from(None, vec![resource_dir.clone()], Some("/debug"), true)
                .expect("path should resolve");

        assert_eq!(resolved, bundled);
        let _ = fs::remove_dir_all(resource_dir);
    }

    #[test]
    fn backend_resource_dirs_include_tauri_nested_resources() {
        let resource_dir = PathBuf::from("/app/Contents/Resources");

        let dirs = backend_resource_dirs(Some(resource_dir.clone()));

        assert!(dirs.contains(&resource_dir));
        assert!(dirs.contains(&resource_dir.join("resources")));
    }

    #[cfg(unix)]
    #[test]
    fn resolve_backend_ignores_non_executable_resource() {
        let resource_dir = unique_temp_dir("non-executable-resource");
        let backend_dir = resource_dir.join("backend");
        fs::create_dir_all(&backend_dir).expect("create backend dir");
        let bundled = backend_dir.join(BACKEND_EXECUTABLE);
        fs::write(&bundled, "").expect("create fake backend");

        let resolved =
            resolve_backend_path_from(None, vec![resource_dir.clone()], Some("/debug"), true)
                .expect("path should resolve");

        assert_eq!(
            resolved,
            PathBuf::from("/debug/../backend/.venv/bin/flopsy-backend"),
        );
        let _ = fs::remove_dir_all(resource_dir);
    }

    #[test]
    fn resolve_backend_uses_debug_venv_fallback() {
        let resolved = resolve_backend_path_from(None, vec![], Some("/repo/src-tauri"), true)
            .expect("path should resolve");

        assert_eq!(
            resolved,
            PathBuf::from("/repo/src-tauri/../backend/.venv/bin/flopsy-backend"),
        );
    }

    #[test]
    fn resolve_backend_uses_executable_adjacent_resources_in_release() {
        let resource_dir = unique_temp_dir("release-resource");
        let backend_dir = resource_dir.join("backend");
        fs::create_dir_all(&backend_dir).expect("create backend dir");
        let bundled = backend_dir.join(BACKEND_EXECUTABLE);
        write_fake_executable(&bundled);

        let resolved = resolve_backend_path_from(None, vec![resource_dir.clone()], None, false)
            .expect("path should resolve");

        assert_eq!(resolved, bundled);
        let _ = fs::remove_dir_all(resource_dir);
    }
}
