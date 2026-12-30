//! The workbench as an app: a window on the page, and the server that it is from, which starts and ends with it.
//!
//! Everything the workbench does is in the server and the page. What is here is what a browser does not have: the
//! system's own windows for a folder and a file, a board as a PDF without a dialog of settings, and the start and the
//! end of the server.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod ask;
mod leave;
mod menu;
mod pdf;
mod server;

use std::path::{Path, PathBuf};
use std::{env, fs, io, process, thread};

use tauri::ipc::CapabilityBuilder;
use tauri::webview::{NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_opener::OpenerExt;

use crate::pdf::Sheet;

/// What the page finds as `window.desktop`. The page has a declaration of it, in `page/src/desktop.ts`.
const DESKTOP: &str = "{
  const ask = (command, given) => window.__TAURI_INTERNALS__.invoke(command, given)
  window.desktop = {
    folder: (title) => ask('folder', { title }),
    place: (name) => ask('place', { name }),
    write: (path, bytes) => ask('write', { path, bytes }),
    pdf: (path, sheet) => ask('pdf', { path, sheet }),
  }
}";

/// Ask for a folder in the system's own window.
#[tauri::command]
async fn folder(window: WebviewWindow, title: String) -> Option<PathBuf> {
    ask::folder(&window, title)
}

/// Ask where a file goes that would be called *name*.
#[tauri::command]
async fn place(window: WebviewWindow, name: String) -> Option<PathBuf> {
    ask::place(&window, name)
}

#[tauri::command]
async fn write(app: AppHandle, path: PathBuf, bytes: Vec<u8>) {
    let written = fs::write(&path, bytes).map_err(|error| error.to_string());
    say_if_not(&app, &path, written);
}

/// Write the page as it prints to a PDF.
#[tauri::command]
async fn pdf(window: WebviewWindow, path: PathBuf, sheet: Sheet) {
    let written = pdf::write(&window, &path, sheet);
    say_if_not(window.app_handle(), &path, written);
}

fn say_if_not(app: &AppHandle, path: &Path, written: Result<(), String>) {
    if let Err(error) = written {
        ask::say(app, "The file is not written", format!("{}: {error}", path.display()));
    }
}

/// The folder for what the app keeps, which `WORKBENCH_HOME` names for the server too.
fn home(app: &AppHandle) -> Result<PathBuf, String> {
    let home = match env::var_os("WORKBENCH_HOME") {
        Some(home) => PathBuf::from(home),
        None => app.path().app_data_dir().map_err(|error| error.to_string())?,
    };
    let made = fs::create_dir_all(&home).map_err(|error| format!("{} cannot be made: {error}", home.display()));
    made.map(|()| home)
}

fn open(app: &AppHandle, address: &Url) -> tauri::Result<()> {
    app.add_capability(
        CapabilityBuilder::new("page")
            .window("main")
            .remote(address.to_string())
            .permission("allow-folder")
            .permission("allow-place")
            .permission("allow-write")
            .permission("allow-pdf"),
    )?;
    let ours = address.origin();
    let (going, opening) = (app.clone(), app.clone());
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(address.clone()))
        .title("Workbench")
        .inner_size(1400.0, 900.0)
        .incognito(true)
        .initialization_script(DESKTOP)
        .on_navigation(move |url| match url.scheme() {
            // A frame that the page makes for itself, as it does to take a picture.
            "about" => true,
            _ if url.origin() == ours => leave::to(&going, url),
            _ => {
                browse(&going, url);
                false
            }
        })
        .on_new_window(move |url, _| {
            browse(&opening, &url);
            NewWindowResponse::Deny
        })
        .on_page_load(|_, load| {
            if load.event() == PageLoadEvent::Finished {
                leave::arrived(load.url());
            }
        })
        .on_document_title_changed(|window, title| {
            let _ = window.set_title(&title);
        })
        .build()?;
    leave::ask_before_closing(&window);
    Ok(())
}

fn browse(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "http" | "https") {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

/// Serve the page and show it, and return why once the server has ended, which it does not on its own.
fn run(app: &AppHandle) -> Result<(), String> {
    let home = home(app)?;
    let server = server::start(app, &home)?;
    open(app, &server.address).map_err(|error| error.to_string())?;
    Err(server.ended())
}

fn main() -> io::Result<()> {
    let builder = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init());
    #[cfg(feature = "webdriver")]
    let builder = builder.plugin(tauri_plugin_wdio_webdriver::init());
    let app = builder
        .invoke_handler(tauri::generate_handler![folder, place, write, pdf])
        .menu(menu::made)
        .on_menu_event(menu::chosen)
        .setup(|app| {
            let app = app.handle().clone();
            thread::spawn(move || {
                if let Err(error) = run(&app) {
                    ask::say(&app, "The workbench has stopped", error);
                    process::exit(1);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .map_err(io::Error::other)?;
    app.run(|_, _| ());
    Ok(())
}
