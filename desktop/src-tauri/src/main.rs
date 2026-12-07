#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream, ToSocketAddrs};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;
use tauri::{Manager, RunEvent};

const API_HOST: &str = "127.0.0.1";
const API_PORT: u16 = 8765;
const API_HEALTH_PATH: &str = "/api/v1/health";
const STARTUP_TIMEOUT_ATTEMPTS: usize = 150;
const STARTUP_RETRY_INTERVAL: Duration = Duration::from_millis(200);

struct BackendProcess(Mutex<Option<Child>>);

impl BackendProcess {
    fn stop(&self) {
        if let Ok(mut guard) = self.0.lock() {
            terminate_child(&mut guard);
        }
    }
}

impl Drop for BackendProcess {
    fn drop(&mut self) {
        if let Ok(slot) = self.0.get_mut() {
            terminate_child(slot);
        }
    }
}

fn terminate_child(slot: &mut Option<Child>) {
    if let Some(mut child) = slot.take() {
        // The backend is one PyInstaller process (or one Python process in dev mode).
        // Kill only the child started by this application; never target a port owner by PID.
        let still_running = child.try_wait().map(|status| status.is_none()).unwrap_or(true);
        if still_running {
            let _ = child.kill();
        }
        let _ = child.wait();
    }
}

fn project_resource_root(app: &tauri::App) -> Result<PathBuf, Box<dyn std::error::Error>> {
    if cfg!(debug_assertions) {
        let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        return Ok(manifest
            .parent()
            .and_then(|path| path.parent())
            .unwrap_or(&manifest)
            .to_path_buf());
    }

    // The build script maps desktop/binaries/tawleed-api into this resource tree.
    Ok(app.path().resource_dir()?)
}

fn backend_executable(root: &PathBuf) -> PathBuf {
    root.join("desktop")
        .join("binaries")
        .join("tawleed-api")
        .join("tawleed-api.exe")
}

fn start_backend(root: &PathBuf, log_dir: &PathBuf) -> Result<Child, Box<dyn std::error::Error>> {
    // Refuse to attach to another process that happens to use the expected local port.
    let listener = TcpListener::bind((API_HOST, API_PORT))?;
    drop(listener);

    fs::create_dir_all(log_dir)?;
    let log_path = log_dir.join("desktop-api.log");
    let stdout_log = OpenOptions::new().create(true).append(true).open(&log_path)?;
    let stderr_log = stdout_log.try_clone()?;

    let bundled = backend_executable(root);
    let mut command = if bundled.is_file() {
        Command::new(&bundled)
    } else if cfg!(debug_assertions) {
        let python = std::env::var("TAWLEED_PYTHON")
            .unwrap_or_else(|_| "python".to_string());
        let mut cmd = Command::new(python);
        let port = API_PORT.to_string();
        cmd.args([
            "-m",
            "uvicorn",
            "presentation.api.main:app",
            "--host",
            API_HOST,
            "--port",
            &port,
            "--no-access-log",
        ]);
        cmd.current_dir(root);
        cmd
    } else {
        return Err(format!(
            "Desktop backend is missing: {}. Run scripts/build_desktop_backend.ps1 before building the installer.",
            bundled.display()
        )
        .into());
    };

    command
        .env("TAWLEED_HOST", API_HOST)
        .env("TAWLEED_PORT", API_PORT.to_string())
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout_log))
        .stderr(Stdio::from(stderr_log));

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }

    Ok(command.spawn()?)
}

fn health_check() -> Result<bool, String> {
    let address = (API_HOST, API_PORT)
        .to_socket_addrs()
        .map_err(|error| error.to_string())?
        .next()
        .ok_or_else(|| "Could not resolve the local API address".to_string())?;

    let mut stream = TcpStream::connect_timeout(&address, Duration::from_secs(1))
        .map_err(|error| error.to_string())?;
    stream
        .set_read_timeout(Some(Duration::from_secs(2)))
        .map_err(|error| error.to_string())?;
    stream
        .set_write_timeout(Some(Duration::from_secs(2)))
        .map_err(|error| error.to_string())?;

    let request = format!(
        "GET {} HTTP/1.1\r\nHost: {}:{}\r\nConnection: close\r\nAccept: application/json\r\n\r\n",
        API_HEALTH_PATH, API_HOST, API_PORT
    );
    stream
        .write_all(request.as_bytes())
        .map_err(|error| error.to_string())?;

    let mut response = String::new();
    stream
        .read_to_string(&mut response)
        .map_err(|error| error.to_string())?;

    let (headers, body) = response
        .split_once("\r\n\r\n")
        .ok_or_else(|| "Local API returned an invalid HTTP response".to_string())?;
    let status_line = headers.lines().next().unwrap_or_default();
    Ok((status_line.contains(" 200 ") || status_line.ends_with(" 200"))
        && body.contains("\"status\":\"ok\"")
        && body.contains("\"service\":\"Tawleed\""))
}

fn wait_for_backend(child: &mut Child, log_path: &PathBuf) -> Result<(), String> {
    let mut last_health_error = String::from("health endpoint did not respond");

    for _ in 0..STARTUP_TIMEOUT_ATTEMPTS {
        if let Some(status) = child
            .try_wait()
            .map_err(|error| format!("Could not inspect local API process: {}", error))?
        {
            return Err(format!(
                "The local API process exited before becoming ready ({status}). Log: {}",
                log_path.display()
            ));
        }

        match health_check() {
            Ok(true) => return Ok(()),
            Ok(false) => last_health_error = "health endpoint returned an unexpected response".into(),
            Err(error) => last_health_error = error,
        }
        thread::sleep(STARTUP_RETRY_INTERVAL);
    }

    Err(format!(
        "Tawleed API did not become healthy on http://{}:{} ({last_health_error}). Log: {}",
        API_HOST,
        API_PORT,
        log_path.display()
    ))
}

fn main() {
    let app = tauri::Builder::default()
        .manage(BackendProcess(Mutex::new(None)))
        .setup(|app| {
            let root = project_resource_root(app)?;
            let log_dir = app.path().app_log_dir()?;
            fs::create_dir_all(&log_dir)?;
            let log_path = log_dir.join("desktop-api.log");
            let mut child = start_backend(&root, &log_dir)?;

            if let Err(error) = wait_for_backend(&mut child, &log_path) {
                let _ = child.kill();
                let _ = child.wait();
                return Err(std::io::Error::new(std::io::ErrorKind::Other, error).into());
            }

            let state = app.state::<BackendProcess>();
            *state
                .0
                .lock()
                .map_err(|error| std::io::Error::new(std::io::ErrorKind::Other, error.to_string()))? =
                Some(child);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Tawleed desktop app");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<BackendProcess>() {
                state.stop();
            }
        }
    });
}
