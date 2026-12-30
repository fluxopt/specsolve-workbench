//! The menu of the app, and the file of settings that it opens.

use std::fs;
use std::path::Path;

use serde_json::Value;
use tauri::menu::{Menu, MenuEvent, MenuItem, PredefinedMenuItem, Submenu};
use tauri::{AppHandle, Manager, Wry};
use tauri_plugin_opener::OpenerExt;

const FILE: &str = "settings.json";
/// What a new file of settings says.
const NEW: &str = "{\n  \"agent\": \"\"\n}\n";

/// The command that a draft can ask, as `workbench serve --agent` takes it, where the file of settings has one.
pub fn agent(home: &Path) -> Result<Option<String>, String> {
    let file = home.join(FILE);
    if !file.exists() {
        return Ok(None);
    }
    let read = fs::read_to_string(&file).map_err(|error| error.to_string());
    let settings = read.and_then(|text| serde_json::from_str::<Value>(&text).map_err(|error| error.to_string()));
    let settings = settings.map_err(|error| format!("{} cannot be read: {error}", file.display()))?;
    Ok(settings["agent"]
        .as_str()
        .filter(|agent| !agent.is_empty())
        .map(str::to_owned))
}

pub fn made(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let settings = MenuItem::with_id(app, "settings", "Settings…", true, None::<&str>)?;
    // The system's own item for it ends the app on macOS without closing its window, which is what asks.
    let quit = MenuItem::with_id(app, "quit", "Quit", true, Some("CmdOrCtrl+Q"))?;
    let line = || PredefinedMenuItem::separator(app);
    #[cfg(not(target_os = "macos"))]
    return Menu::with_items(
        app,
        &[&Submenu::with_items(app, "File", true, &[&settings, &line()?, &quit])?],
    );
    #[cfg(target_os = "macos")]
    {
        use PredefinedMenuItem as Item;
        let own = Submenu::with_items(
            app,
            &app.package_info().name,
            true,
            &[
                &Item::about(app, None, None)?,
                &line()?,
                &settings,
                &line()?,
                &Item::hide(app, None)?,
                &Item::hide_others(app, None)?,
                &line()?,
                &quit,
            ],
        )?;
        let edit = Submenu::with_items(
            app,
            "Edit",
            true,
            &[
                &Item::undo(app, None)?,
                &Item::redo(app, None)?,
                &line()?,
                &Item::cut(app, None)?,
                &Item::copy(app, None)?,
                &Item::paste(app, None)?,
                &Item::select_all(app, None)?,
            ],
        )?;
        let window = Submenu::with_items(
            app,
            "Window",
            true,
            &[
                &Item::minimize(app, None)?,
                &Item::fullscreen(app, None)?,
                &Item::close_window(app, None)?,
            ],
        )?;
        Menu::with_items(app, &[&own, &edit, &window])
    }
}

pub fn chosen(app: &AppHandle, event: MenuEvent) {
    match (event.id().as_ref(), app.get_webview_window("main")) {
        ("settings", _) => {
            if let Ok(home) = crate::home(app) {
                let file = home.join(FILE);
                if !file.exists() {
                    let _ = fs::write(&file, NEW);
                }
                let _ = app.opener().open_path(file.to_string_lossy(), None::<&str>);
            }
        }
        ("quit", Some(window)) => {
            let _ = window.close();
        }
        ("quit", None) => app.exit(0),
        _ => (),
    }
}
