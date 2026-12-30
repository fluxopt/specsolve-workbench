//! The server that the page is from: the Python that is packed with the app, and how it starts and ends.

use std::fs::File;
use std::io::{BufRead, BufReader, Lines};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::{env, fs};

use tauri::{AppHandle, Manager, Url};

use crate::menu;

pub struct Server {
    pub address: Url,
    said: Lines<BufReader<ChildStdout>>,
    process: Child,
    log: PathBuf,
    /// The server ends once this closes, which it does too when the app is killed.
    _input: ChildStdin,
}

impl Server {
    /// Wait until the server ends, and return what it said last.
    pub fn ended(mut self) -> String {
        self.said.by_ref().for_each(drop);
        let _ = self.process.wait();
        last(&self.log)
    }
}

/// Start the server and wait for its address, which is the first thing it prints. Its errors are in a file in *home*.
pub fn start(app: &AppHandle, home: &Path) -> Result<Server, String> {
    let log = home.join("server.log");
    let errors = File::create(&log).map_err(|error| format!("{} cannot be written: {error}", log.display()))?;
    let mut command = python(app)?;
    command.args(["-m", "workbench.cli", "serve", "--port", "0", "--stop-with-stdin"]);
    if let Some(agent) = menu::agent(home)? {
        command.args(["--agent", &agent]);
    }
    let started = command
        .current_dir(home)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(errors)
        .spawn();
    let mut process = started.map_err(|error| format!("Python does not start: {error}"))?;
    let input = process.stdin.take().expect("it is a pipe");
    let mut said = BufReader::new(process.stdout.take().expect("it is a pipe")).lines();
    let address = said
        .next()
        .and_then(Result::ok)
        .and_then(|line| line.trim().parse().ok());
    match address {
        Some(address) => Ok(Server {
            address,
            said,
            process,
            log,
            _input: input,
        }),
        None => Err(last(&log)),
    }
}

/// The end of what is in *log*.
fn last(log: &Path) -> String {
    let said = fs::read(log).unwrap_or_default();
    let said = String::from_utf8_lossy(&said);
    let from = said.char_indices().rev().nth(3999).map_or(0, |(at, _)| at);
    match said[from..].trim() {
        "" => "It said nothing.".into(),
        said => said.into(),
    }
}

/// The Python that is packed with the app, or while working on the app the one of the repository.
fn python(app: &AppHandle) -> Result<Command, String> {
    let mut command = if tauri::is_dev() {
        let mut uv = Command::new("uv");
        uv.args(["run", "--project", concat!(env!("CARGO_MANIFEST_DIR"), "/.."), "python"]);
        uv
    } else {
        let packed = app.path().resource_dir().map_err(|error| error.to_string())?;
        let program = if cfg!(windows) {
            "runtime/python.exe"
        } else {
            "runtime/bin/python3"
        };
        Command::new(packed.join(program))
    };
    // Nothing is written into the app, and what is printed is UTF-8, which on Windows it would not be.
    command.env_remove("PYTHONHOME").env_remove("PYTHONPATH");
    command.envs([
        ("PYTHONNOUSERSITE", "1"),
        ("PYTHONDONTWRITEBYTECODE", "1"),
        ("PYTHONUTF8", "1"),
    ]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(windows::Win32::System::Threading::CREATE_NO_WINDOW.0);
    }
    #[cfg(unix)]
    if !tauri::is_dev()
        && let Some(path) = path()
    {
        command.env("PATH", path);
    }
    Ok(command)
}

/// The PATH of a terminal. An app that is started from the dock of macOS, or from a menu of Linux, has one without what
/// the shell adds to it, so git, gh and an agent would not be found.
#[cfg(unix)]
fn path() -> Option<String> {
    use std::io::Read;
    use std::sync::mpsc;
    use std::thread;
    use std::time::Duration;

    let shell = env::var("SHELL").unwrap_or_else(|_| "/bin/sh".into());
    let asked = ["-ilc", r#"printf "<path>%s</path>" "$PATH""#];
    let started = Command::new(shell)
        .args(asked)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn();
    let mut process = started.ok()?;
    let mut output = process.stdout.take()?;
    let (say, said) = mpsc::channel();
    thread::spawn(move || {
        let mut text = String::new();
        let _ = output.read_to_string(&mut text);
        let _ = say.send(text);
    });
    let text = said.recv_timeout(Duration::from_secs(5));
    let _ = process.kill();
    let _ = process.wait();
    let text = text.ok()?;
    let (_, after) = text.split_once("<path>")?;
    let (path, _) = after.split_once("</path>")?;
    (!path.is_empty()).then(|| path.to_owned())
}
