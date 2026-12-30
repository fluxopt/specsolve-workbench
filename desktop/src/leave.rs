//! What is not saved is asked for before the page goes, however it goes.

use std::sync::{Mutex, mpsc};
use std::thread;
use std::time::Duration;

use tauri::{AppHandle, Manager, Url, WebviewWindow, WindowEvent};

use crate::ask;

/// Ask the page as a browser does before it leaves one. It is `true` where the page says to ask somebody.
const UNSAVED: &str = "!window.dispatchEvent(new Event('beforeunload', { cancelable: true }))";
/// How long the page has to answer. One that hangs may have something that is not saved.
const PATIENCE: Duration = Duration::from_secs(3);
/// Held while somebody is asked, who is asked once however often they close the window.
static ASKING: Mutex<()> = Mutex::new(());
/// The page that is shown, and none on the way to one.
static SHOWN: Mutex<Option<Url>> = Mutex::new(None);

fn unsaved(window: &WebviewWindow) -> bool {
    let (say, said) = mpsc::channel();
    let asked = window.eval_with_callback(UNSAVED, move |answer| {
        let _ = say.send(answer != "false");
    });
    asked.is_ok() && said.recv_timeout(PATIENCE).unwrap_or(true)
}

/// Whether the page may go, which somebody is asked where something is not saved. Not for the thread of the window.
fn may_go(window: &WebviewWindow) -> bool {
    let Ok(_one) = ASKING.try_lock() else {
        return false;
    };
    !unsaved(window) || ask::whether_to_leave(window)
}

/// A window that is closed goes without its page being asked, so this asks it.
pub fn ask_before_closing(window: &WebviewWindow) {
    let closing = window.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            api.prevent_close();
            let window = closing.clone();
            thread::spawn(move || {
                if may_go(&window) {
                    let _ = window.destroy();
                }
            });
        }
    });
}

/// Whether the page may go to *url* now.
///
/// WebKit on macOS leaves a page that says to ask, and asks nobody, so there somebody is asked here and the page goes
/// once they have said so. Elsewhere the web view asks on its own.
pub fn to(app: &AppHandle, url: &Url) -> bool {
    let another = SHOWN.lock().unwrap().as_ref().is_some_and(|shown| *shown != whole(url));
    if !(cfg!(target_os = "macos") && another) {
        return true;
    }
    if let Some(window) = app.get_webview_window("main") {
        let url = url.clone();
        thread::spawn(move || {
            if may_go(&window) {
                SHOWN.lock().unwrap().take();
                let _ = window.navigate(url);
            }
        });
    }
    false
}

/// The page at *url* is there. What it takes to get to it, such as being sent on by the server, is not to leave a page.
pub fn arrived(url: &Url) {
    SHOWN.lock().unwrap().replace(whole(url));
}

/// The address of a page without the place in it.
fn whole(url: &Url) -> Url {
    let mut page = url.clone();
    page.set_fragment(None);
    page
}
