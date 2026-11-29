#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::{LogicalSize, Manager, PhysicalPosition, WebviewWindow};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

/// Reinforce native Windows HWND_TOPMOST so the timer stays above fullscreen video players where permitted.
#[cfg(target_os = "windows")]
fn enforce_win32_topmost(window: &WebviewWindow, topmost: bool) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        SetWindowPos, HWND_NOTOPMOST, HWND_TOPMOST, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE,
    };
    if let Ok(hwnd) = window.hwnd() {
        let insert_after = if topmost { HWND_TOPMOST } else { HWND_NOTOPMOST };
        unsafe {
            SetWindowPos(
                hwnd.0 as isize,
                insert_after,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            );
        }
    }
}

#[cfg(not(target_os = "windows"))]
fn enforce_win32_topmost(_window: &WebviewWindow, _topmost: bool) {}

#[tauri::command]
fn set_always_on_top(window: WebviewWindow, enabled: bool) -> Result<(), String> {
    window.set_always_on_top(enabled).map_err(|e| e.to_string())?;
    enforce_win32_topmost(&window, enabled);
    Ok(())
}

#[tauri::command]
fn set_click_through(window: WebviewWindow, ignore: bool) -> Result<(), String> {
    window.set_ignore_cursor_events(ignore).map_err(|e| e.to_string())
}

#[tauri::command]
fn toggle_mini_mode(window: WebviewWindow, mini: bool) -> Result<(), String> {
    let size = if mini {
        LogicalSize::new(150.0, 50.0)
    } else {
        LogicalSize::new(280.0, 90.0)
    };
    window.set_size(size).map_err(|e| e.to_string())
}

#[tauri::command]
fn restore_window_position(window: WebviewWindow, x: i32, y: i32) -> Result<(), String> {
    window
        .set_position(PhysicalPosition::new(x, y))
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn hide_timer(window: WebviewWindow) -> Result<(), String> {
    window.hide().map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_notification::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        if let Some(win) = app.get_webview_window("floating-timer") {
                            let visible = win.is_visible().unwrap_or(true);
                            if visible {
                                let _ = win.hide();
                            } else {
                                let _ = win.show();
                                let _ = win.set_always_on_top(true);
                                enforce_win32_topmost(&win, true);
                            }
                        }
                    }
                })
                .build(),
        )
        .setup(|app| {
            // Register Ctrl+Shift+T global shortcut to show/hide Floating Timer from any app
            let shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyT);
            app.global_shortcut().register(shortcut)?;

            if let Some(win) = app.get_webview_window("floating-timer") {
                let _ = win.set_always_on_top(true);
                enforce_win32_topmost(&win, true);
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            set_always_on_top,
            set_click_through,
            toggle_mini_mode,
            restore_window_position,
            hide_timer
        ])
        .run(tauri::generate_context!())
        .expect("error while running STUDY OS Floating Timer");
}
