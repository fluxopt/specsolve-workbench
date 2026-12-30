//! The page as it prints, as a PDF. Each system has its own way to it, and none of them asks how to print.

use std::path::Path;
use std::sync::mpsc::{Sender, channel};

use tauri::WebviewWindow;

/// A sheet of paper in pixels of the page, with the same margin on every side.
#[derive(Clone, Copy, serde::Deserialize)]
pub struct Sheet {
    width: f64,
    height: f64,
    margin: f64,
}

/// Points of a page of print in a pixel of a page of the web.
#[cfg(unix)]
const POINTS: f64 = 0.75;

/// Print the page to *path*. It waits for the print, so it is not for the thread of the window.
pub fn write(window: &WebviewWindow, path: &Path, sheet: Sheet) -> Result<(), String> {
    let (say, said) = channel();
    let path = path.to_owned();
    let asked = window.with_webview(move |view| print(&view, &path, sheet, say));
    asked.map_err(|error| error.to_string())?;
    said.recv().unwrap_or_else(|_| Err("it was not printed".into()))
}

type Said = Sender<Result<(), String>>;

/// Print to the printer that GTK has for files, whose name it translates.
#[cfg(target_os = "linux")]
fn print(view: &tauri::webview::PlatformWebview, path: &Path, sheet: Sheet, say: Said) {
    use gtk::{PageSetup, PaperSize, PrintSettings, Unit};
    use webkit2gtk::{PrintOperation, PrintOperationExt};

    let settings = PrintSettings::new();
    settings.set_printer(&glib::dgettext(Some("gtk30"), "Print to File"));
    settings.set(gtk::PRINT_SETTINGS_OUTPUT_FILE_FORMAT, Some("pdf"));
    match glib::filename_to_uri(path, None) {
        Ok(uri) => settings.set(gtk::PRINT_SETTINGS_OUTPUT_URI, Some(&uri)),
        Err(error) => return drop(say.send(Err(error.to_string()))),
    }
    let (width, height, margin) = (sheet.width * POINTS, sheet.height * POINTS, sheet.margin * POINTS);
    let paper = PageSetup::new();
    paper.set_paper_size(&PaperSize::new_custom("board", "Board", width, height, Unit::Points));
    paper.set_top_margin(margin, Unit::Points);
    paper.set_bottom_margin(margin, Unit::Points);
    paper.set_left_margin(margin, Unit::Points);
    paper.set_right_margin(margin, Unit::Points);
    let operation = PrintOperation::builder()
        .web_view(&view.inner())
        .print_settings(&settings)
        .page_setup(&paper)
        .build();
    let failed = say.clone();
    operation.connect_failed(move |_, error| drop(failed.send(Err(error.to_string()))));
    operation.connect_finished(move |_| drop(say.send(Ok(()))));
    operation.print();
}

/// Print as if to paper, with a file in the place of a printer. The operation wants a window to be a sheet of, or it
/// prints blank pages.
#[cfg(target_os = "macos")]
fn print(view: &tauri::webview::PlatformWebview, path: &Path, sheet: Sheet, say: Said) {
    use objc2::{MainThreadMarker, runtime::ProtocolObject, sel};
    use objc2_app_kit::{NSPrintInfo, NSPrintJobSavingURL, NSPrintSaveJob, NSWindow};
    use objc2_foundation::{NSPoint, NSRect, NSSize, NSString, NSURL};
    use objc2_web_kit::WKWebView;

    let main = MainThreadMarker::new().expect("a web view is asked on the thread of its window");
    // SAFETY: These are the web view and the window of `view`, which outlives this function.
    let (page, window) = unsafe {
        (
            &*view.inner().cast::<WKWebView>(),
            &*view.ns_window().cast::<NSWindow>(),
        )
    };
    let (width, height, margin) = (sheet.width * POINTS, sheet.height * POINTS, sheet.margin * POINTS);
    let url = NSURL::fileURLWithPath(&NSString::from_str(&path.to_string_lossy()));
    let info = NSPrintInfo::new();
    info.setPaperSize(NSSize::new(width, height));
    info.setTopMargin(margin);
    info.setBottomMargin(margin);
    info.setLeftMargin(margin);
    info.setRightMargin(margin);
    let done = Done::new(main, say);
    // SAFETY: The value is of the type that the key is for, and `done` has the method that is named, with its arguments.
    unsafe {
        info.setJobDisposition(NSPrintSaveJob);
        info.dictionary()
            .setObject_forKey(&url, ProtocolObject::from_ref(NSPrintJobSavingURL));
        let operation = page.printOperationWithPrintInfo(&info);
        operation.setShowsPrintPanel(false);
        operation.setShowsProgressPanel(false);
        if let Some(printed) = operation.view() {
            printed.setFrame(NSRect::new(NSPoint::new(0.0, 0.0), NSSize::new(width, height)));
        }
        let told = Some(sel!(printed:success:context:));
        operation.runOperationModalForWindow_delegate_didRunSelector_contextInfo(
            window,
            Some(&done),
            told,
            std::ptr::null_mut(),
        );
    }
    // The operation does not keep whom it tells. `printed` lets go of it.
    let _ = objc2::rc::Retained::into_raw(done);
}

#[cfg(target_os = "macos")]
use done::Done;

#[cfg(target_os = "macos")]
mod done {
    use std::ffi::c_void;

    use objc2::rc::Retained;
    use objc2::{DefinedClass, MainThreadMarker, MainThreadOnly, define_class, msg_send};
    use objc2_app_kit::NSPrintOperation;
    use objc2_foundation::NSObject;

    use super::Said;

    define_class!(
        /// Whom an operation tells that it has ended.
        // SAFETY: NSObject has no rules for what is derived from it, and this has no `Drop`.
        #[unsafe(super(NSObject))]
        #[thread_kind = MainThreadOnly]
        #[ivars = Said]
        pub struct Done;

        impl Done {
            #[unsafe(method(printed:success:context:))]
            fn printed(&self, _: &NSPrintOperation, success: bool, _: *mut c_void) {
                let said = if success { Ok(()) } else { Err("macOS did not print it".into()) };
                let _ = self.ivars().send(said);
                // SAFETY: `print` left one reference for this, which is called once.
                let _ = Retained::autorelease_ptr(unsafe { Retained::from_raw(std::ptr::from_ref(self).cast_mut()) }.unwrap());
            }
        }
    );

    impl Done {
        pub fn new(main: MainThreadMarker, say: Said) -> Retained<Self> {
            let this = Self::alloc(main).set_ivars(say);
            // SAFETY: `init` of NSObject takes nothing.
            unsafe { msg_send![super(this), init] }
        }
    }
}

#[cfg(windows)]
fn print(view: &tauri::webview::PlatformWebview, path: &Path, sheet: Sheet, say: Said) {
    use webview2_com::Microsoft::Web::WebView2::Win32::{ICoreWebView2_7, ICoreWebView2Environment6};
    use webview2_com::PrintToPdfCompletedHandler;
    use windows::core::{HSTRING, Interface, Result};

    /// Inches of a page of print in a pixel of a page of the web.
    const INCHES: f64 = 1.0 / 96.0;
    let asked = say.clone();
    // SAFETY: These are calls of COM with values that live as long as each call, on the thread of the web view.
    let start = || -> Result<()> {
        unsafe {
            let settings = view
                .environment()
                .cast::<ICoreWebView2Environment6>()?
                .CreatePrintSettings()?;
            settings.SetPageWidth(sheet.width * INCHES)?;
            settings.SetPageHeight(sheet.height * INCHES)?;
            settings.SetMarginTop(sheet.margin * INCHES)?;
            settings.SetMarginBottom(sheet.margin * INCHES)?;
            settings.SetMarginLeft(sheet.margin * INCHES)?;
            settings.SetMarginRight(sheet.margin * INCHES)?;
            settings.SetShouldPrintBackgrounds(true)?;
            settings.SetShouldPrintHeaderAndFooter(false)?;
            let done = PrintToPdfCompletedHandler::create(Box::new(move |result, written| {
                let said = match result {
                    Err(error) => Err(error.message()),
                    Ok(()) if !written => Err("Windows did not write it".into()),
                    Ok(()) => Ok(()),
                };
                let _ = asked.send(said);
                Ok(())
            }));
            let page = view.controller().CoreWebView2()?.cast::<ICoreWebView2_7>()?;
            page.PrintToPdf(&HSTRING::from(path), &settings, &done)
        }
    };
    if let Err(error) = start() {
        let _ = say.send(Err(error.message()));
    }
}
