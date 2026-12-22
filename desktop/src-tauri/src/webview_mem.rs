//! Windows WebView2 memory target control (`ICoreWebView2_19::SetMemoryUsageTargetLevel`).
//!
//! Switches WebView2 to `LOW` immediately when minimized, or after a short idle debounce when
//! unfocused or parked in mini-player mode, and restores `NORMAL` on focus/restore/full-mode.
//! Never suspends audio playback.

use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, WebviewWindow, Window, WindowEvent};
use webview2_com_sys::Microsoft::Web::WebView2::Win32::{
    COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL,
    ICoreWebView2_19,
};
use windows_core::Interface;

const UNFOCUSED_IDLE_DELAY: Duration = Duration::from_secs(10);
const MINI_IDLE_DELAY: Duration = Duration::from_secs(15);

#[derive(Default)]
struct MemPolicyState {
    minimized: bool,
    focused: bool,
    in_mini: bool,
    low_active: bool,
    generation: u64,
}

#[derive(Default)]
pub struct WebviewMemoryState(Mutex<MemPolicyState>);

fn decide_target_low(minimized: bool, focused: bool, in_mini: bool, idle_elapsed: bool) -> bool {
    if minimized {
        return true;
    }
    if !focused && idle_elapsed {
        return true;
    }
    if in_mini && idle_elapsed {
        return true;
    }
    false
}

fn apply_memory_target(window: &WebviewWindow, low: bool) {
    let level = if low {
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW
    } else {
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL
    };
    let _ = window.with_webview(move |webview| unsafe {
        let controller = webview.controller();
        let Ok(core) = controller.CoreWebView2() else {
            return;
        };
        let Ok(core19) = core.cast::<ICoreWebView2_19>() else {
            return;
        };
        let _ = core19.SetMemoryUsageTargetLevel(level);
    });
}

fn set_low_if_changed(window: &WebviewWindow, low: bool) {
    let changed = {
        let state = window.state::<WebviewMemoryState>();
        let Ok(mut guard) = state.0.lock() else {
            return;
        };
        if guard.low_active == low {
            false
        } else {
            guard.low_active = low;
            true
        }
    };
    if changed {
        apply_memory_target(window, low);
    }
}

fn schedule_low_check(window: &WebviewWindow, expected_gen: u64, delay: Duration) {
    let handle = window.clone();
    std::thread::spawn(move || {
        std::thread::sleep(delay);
        let should_apply = {
            let state = handle.state::<WebviewMemoryState>();
            let Ok(mut guard) = state.0.lock() else {
                return;
            };
            if guard.generation != expected_gen {
                return;
            }
            let want_low = decide_target_low(guard.minimized, guard.focused, guard.in_mini, true);
            if want_low && !guard.low_active {
                guard.low_active = true;
                true
            } else {
                false
            }
        };
        if should_apply {
            apply_memory_target(&handle, true);
        }
    });
}

pub fn handle_window_event(window: &Window, event: &WindowEvent) {
    let Some(wv) = window.app_handle().get_webview_window(window.label()) else {
        return;
    };
    match event {
        WindowEvent::Resized(_) => {
            let minimized = window.is_minimized().unwrap_or(false);
            let action = {
                let state = wv.state::<WebviewMemoryState>();
                let Ok(mut guard) = state.0.lock() else {
                    return;
                };
                if guard.minimized == minimized {
                    return;
                }
                guard.minimized = minimized;
                guard.generation += 1;
                if minimized {
                    if !guard.low_active {
                        guard.low_active = true;
                        Some(true)
                    } else {
                        None
                    }
                } else if guard.focused && !guard.in_mini {
                    if guard.low_active {
                        guard.low_active = false;
                        Some(false)
                    } else {
                        None
                    }
                } else {
                    None
                }
            };
            if let Some(low) = action {
                apply_memory_target(&wv, low);
            }
        }
        WindowEvent::Focused(focused) => {
            let (epoch, restore_normal, schedule_unfocused) = {
                let state = wv.state::<WebviewMemoryState>();
                let Ok(mut guard) = state.0.lock() else {
                    return;
                };
                guard.focused = *focused;
                guard.generation += 1;
                let g = guard.generation;
                if *focused && !guard.minimized && !guard.in_mini {
                    let was_low = guard.low_active;
                    guard.low_active = false;
                    (g, was_low, false)
                } else if !*focused && !guard.minimized {
                    (g, false, true)
                } else {
                    (g, false, false)
                }
            };
            if restore_normal {
                apply_memory_target(&wv, false);
            } else if schedule_unfocused {
                schedule_low_check(&wv, epoch, UNFOCUSED_IDLE_DELAY);
            }
        }
        _ => {}
    }
}

pub fn on_mini_mode_changed(window: &WebviewWindow, in_mini: bool) {
    let (epoch, restore_normal, schedule_mini) = {
        let state = window.state::<WebviewMemoryState>();
        let Ok(mut guard) = state.0.lock() else {
            return;
        };
        guard.in_mini = in_mini;
        guard.generation += 1;
        let g = guard.generation;
        if !in_mini && !guard.minimized {
            let was_low = guard.low_active;
            guard.low_active = false;
            (g, was_low, false)
        } else if in_mini {
            (g, false, true)
        } else {
            (g, false, false)
        }
    };
    if restore_normal {
        apply_memory_target(window, false);
    } else if schedule_mini {
        schedule_low_check(window, epoch, MINI_IDLE_DELAY);
    } else {
        set_low_if_changed(window, true);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn memory_policy_transitions_match_expected_states() {
        // Minimized always forces LOW immediately
        assert!(decide_target_low(true, true, false, false));
        assert!(decide_target_low(true, false, true, false));

        // Focused full window stays NORMAL
        assert!(!decide_target_low(false, true, false, false));
        assert!(!decide_target_low(false, true, false, true));

        // Unfocused waits for idle debounce before dropping to LOW
        assert!(!decide_target_low(false, false, false, false));
        assert!(decide_target_low(false, false, false, true));

        // Mini mode stays NORMAL during interaction and drops to LOW when idle
        assert!(!decide_target_low(false, true, true, false));
        assert!(decide_target_low(false, true, true, true));
    }
}
