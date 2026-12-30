//! The system's own windows: for a folder, for a file, and for a question.
//!
//! Each of these waits for somebody, so none is for the thread of the window.

use std::path::PathBuf;

use tauri::{AppHandle, Manager, WebviewWindow};

const LEAVE: &str = "Leave without saving?";
const UNSAVED: &str = "What you changed on this page is in no file yet.";

pub fn folder(window: &WebviewWindow, title: String) -> Option<PathBuf> {
    system::folder(window, title)
}

/// Ask where a file goes that would be called *name*, from the folder for downloads on.
pub fn place(window: &WebviewWindow, name: String) -> Option<PathBuf> {
    system::place(window, name, window.path().download_dir().ok())
}

/// Whether somebody says to leave. A question that is closed or answered with the return key is a no.
pub fn whether_to_leave(window: &WebviewWindow) -> bool {
    system::whether(window, LEAVE, UNSAVED, "Stay", "Leave")
}

/// Say that something went wrong, and wait until it is read.
pub fn say(app: &AppHandle, title: &'static str, text: String) {
    system::say(app, title, text);
}

/// GTK itself. Libraries for all systems run it on a thread of their own, and it is for one thread alone.
#[cfg(target_os = "linux")]
mod system {
    use std::path::PathBuf;
    use std::sync::mpsc::{Sender, channel};

    use gtk::prelude::*;
    use gtk::{ButtonsType, FileChooserAction, FileChooserNative, MessageDialog, MessageType, ResponseType};
    use tauri::{AppHandle, Manager, WebviewWindow};

    /// Have *show* show something on the thread of the window, and wait for what it sends.
    fn answer<T: Send + 'static>(app: &AppHandle, show: impl FnOnce(Sender<T>) + Send + 'static) -> Option<T> {
        let (say, said) = channel();
        app.run_on_main_thread(move || show(say)).ok()?;
        said.recv().ok()
    }

    fn choose(
        window: &WebviewWindow,
        title: String,
        action: FileChooserAction,
        set: impl FnOnce(&FileChooserNative) + Send + 'static,
    ) -> Option<PathBuf> {
        let parent = window.clone();
        answer(window.app_handle(), move |say| {
            let dialog = FileChooserNative::new(Some(&title), parent.gtk_window().ok().as_ref(), action, None, None);
            set(&dialog);
            let kept = dialog.clone();
            dialog.connect_response(move |_, response| {
                let chosen = (response == ResponseType::Accept).then(|| kept.filename()).flatten();
                let _ = say.send(chosen);
                kept.destroy();
            });
            dialog.show();
        })?
    }

    pub fn folder(window: &WebviewWindow, title: String) -> Option<PathBuf> {
        choose(window, title, FileChooserAction::SelectFolder, |_| ())
    }

    pub fn place(window: &WebviewWindow, name: String, from: Option<PathBuf>) -> Option<PathBuf> {
        choose(window, "Save the file".into(), FileChooserAction::Save, move |dialog| {
            dialog.set_do_overwrite_confirmation(true);
            dialog.set_current_name(&name);
            if let Some(from) = from {
                dialog.set_current_folder(from);
            }
        })
    }

    fn message(window: Option<WebviewWindow>, kind: MessageType, title: &str, text: &str) -> MessageDialog {
        let dialog = MessageDialog::builder()
            .modal(true)
            .message_type(kind)
            .title(title)
            .text(title);
        let dialog = dialog.secondary_text(text).buttons(ButtonsType::None).build();
        dialog.set_transient_for(window.and_then(|window| window.gtk_window().ok()).as_ref());
        dialog
    }

    fn show(dialog: &MessageDialog, say: Sender<bool>) {
        dialog.connect_response(move |dialog, response| {
            let _ = say.send(response == ResponseType::Accept);
            dialog.close();
        });
        dialog.show_all();
    }

    pub fn whether(
        window: &WebviewWindow,
        title: &'static str,
        text: &'static str,
        no: &'static str,
        yes: &'static str,
    ) -> bool {
        let parent = window.clone();
        let said = answer(window.app_handle(), move |say| {
            let dialog = message(Some(parent), MessageType::Warning, title, text);
            dialog.add_button(no, ResponseType::Reject);
            dialog.add_button(yes, ResponseType::Accept);
            dialog.set_default_response(ResponseType::Reject);
            show(&dialog, say);
        });
        said == Some(true)
    }

    pub fn say(app: &AppHandle, title: &'static str, text: String) {
        let parent = app.get_webview_window("main");
        answer(app, move |say| {
            let dialog = message(parent, MessageType::Error, title, &text);
            dialog.add_button("OK", ResponseType::Accept);
            show(&dialog, say);
        });
    }
}

#[cfg(not(target_os = "linux"))]
mod system {
    use std::path::PathBuf;

    use rfd::{FileDialog, MessageButtons, MessageDialog, MessageDialogResult, MessageLevel};
    use tauri::{AppHandle, WebviewWindow};

    pub fn folder(window: &WebviewWindow, title: String) -> Option<PathBuf> {
        FileDialog::new()
            .set_parent(window)
            .set_title(title)
            .set_can_create_directories(true)
            .pick_folder()
    }

    pub fn place(window: &WebviewWindow, name: String, from: Option<PathBuf>) -> Option<PathBuf> {
        let mut asked = FileDialog::new().set_parent(window).set_file_name(name);
        if let Some(from) = from {
            asked = asked.set_directory(from);
        }
        asked.save_file()
    }

    pub fn whether(window: &WebviewWindow, title: &str, text: &str, no: &str, yes: &str) -> bool {
        let asked = MessageDialog::new()
            .set_parent(window)
            .set_level(MessageLevel::Warning)
            .set_title(title);
        let buttons = MessageButtons::OkCancelCustom(no.into(), yes.into());
        let said = asked.set_description(text).set_buttons(buttons).show();
        said == MessageDialogResult::Custom(yes.into())
    }

    pub fn say(_: &AppHandle, title: &str, text: String) {
        MessageDialog::new()
            .set_level(MessageLevel::Error)
            .set_title(title)
            .set_description(text)
            .show();
    }
}
