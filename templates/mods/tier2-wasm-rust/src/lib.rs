//! Clean-room MIT Tier 2 Wasm plugin skeleton using `d2r-mod-sdk`.
//!
//! Build for the Rust stack host:
//!   cargo build --release --target wasm32-unknown-unknown
//!
//! Run pure host unit tests without game files:
//!   cargo test

#![cfg_attr(target_arch = "wasm32", no_std)]

extern crate alloc;

use alloc::format;
use alloc::string::String;

/// Pure logic kept target-independent so `cargo test` runs on the host.
pub fn format_area_banner(area_id: u32, difficulty: u8) -> String {
    let diff_name = match difficulty {
        0 => "Normal",
        1 => "Nightmare",
        2 => "Hell",
        _ => "Unknown",
    };
    format!("Area {area_id} ({diff_name})")
}

#[cfg(target_arch = "wasm32")]
mod wasm_entry {
    use d2r_mod_sdk::{export_wasm_mod, HookPhase, ModApp};

    const CB_HUD_TICK: u32 = 1;
    const CB_WORLD_LEAVE: u32 = 2;

    fn setup(app: &mut ModApp) {
        // Keep init light to stay comfortably under wasmi init_fuel (10M UPSTREAM / 100M FORK).
        app.register_hook("hud.tick", HookPhase::After, 0, CB_HUD_TICK);
        app.register_hook("lifecycle.world_leave", HookPhase::After, 0, CB_WORLD_LEAVE);
        app.log_info("example-wasm-mod initialized");
    }

    fn teardown(app: &mut ModApp) {
        // Always release HUD layers/panels on disable or world leave.
        app.log_info("example-wasm-mod shut down");
    }

    export_wasm_mod!(setup, teardown);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formats_known_and_unknown_difficulties() {
        assert_eq!(format_area_banner(1, 0), "Area 1 (Normal)");
        assert_eq!(format_area_banner(83, 2), "Area 83 (Hell)");
        assert_eq!(format_area_banner(99, 9), "Area 99 (Unknown)");
    }
}
