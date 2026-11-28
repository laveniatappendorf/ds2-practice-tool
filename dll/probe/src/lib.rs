//! DS2 Practice Tool: probe DLL (10 Nov 2026). Research only: it draws nothing and changes no game value.
//!
//! What it answers (see ..\..\DLL-PLAN.md, tests L1 / L2):
//!   1. Does a DLL of ours load into SOTFS 1.0.3.0, injected by the tool or chain-loaded by Mod Engine?
//!   2. Does the scene draw callback DebugManager draws from (ModelTestSceneImpl, exe+30CB60, reached through the
//!      vtable slot at exe+10DED80) run in a normal boot, with which pass numbers, on which thread, and with which
//!      draw context class?
//!
//! How: swaps that one vtable slot for a pass-through that counts calls, then calls the game's own function with the
//! same arguments. A log is written next to the DLL (same name, .log). Any other exe or game version: no hook.
#![no_std]
#![allow(non_snake_case)]

#[path = "../../shared/rt.rs"]
mod rt;

use core::ffi::c_void;
use core::sync::atomic::{AtomicU32, AtomicUsize, Ordering::Relaxed};
use rt::Line;

const SLOT_RVA: usize = 0x10D_ED80; // vtable slot of ModelTestSceneImpl holding the scene draw callback
const DRAW_RVA: usize = 0x30_CB60; // the callback itself: (this, scene info, pass number*)
const CTX_OFFSET: usize = 0x3F0; // scene info +3F0 = the draw context handed to the passes

static EXE_BASE: AtomicUsize = AtomicUsize::new(0);
static ORIGINAL: AtomicUsize = AtomicUsize::new(0);
static CALLS: AtomicU32 = AtomicU32::new(0);
static PASS_CALLS: [AtomicU32; 8] = [
    AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0),
    AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0),
];

type DrawFn = unsafe extern "system" fn(usize, usize, usize);

unsafe extern "system" fn draw_hook(this: usize, info: usize, pass_ptr: usize) {
    let n = CALLS.fetch_add(1, Relaxed) + 1;
    let pass = if pass_ptr != 0 { *(pass_ptr as *const u64) } else { 99 };
    let slot = if pass < 7 { pass as usize } else { 7 };
    if PASS_CALLS[slot].fetch_add(1, Relaxed) == 0 {
        let base = EXE_BASE.load(Relaxed) as u64;
        let ctx = if info != 0 { *((info + CTX_OFFSET) as *const u64) } else { 0 };
        let vt = if ctx != 0 { *(ctx as *const u64) } else { 0 };
        Line::new().s("draw callback: first call for pass ").dec(pass).s(" (call ").dec(n as u64).s("), thread ")
            .dec(rt::GetCurrentThreadId() as u64).s(", this ").hex(this as u64).s(", context ").hex(ctx)
            .s(", context vtable exe+").hex(vt.wrapping_sub(base)).write();
    }
    if n == 600 || n == 6000 || n == 60000 {
        let mut l = Line::new().s("draw callback: ").dec(n as u64).s(" calls at tick ").dec(rt::GetTickCount() as u64).s("; per pass 0-6, other:");
        for c in PASS_CALLS.iter() {
            l = l.s(" ").dec(c.load(Relaxed) as u64);
        }
        l.write();
    }
    let orig: DrawFn = core::mem::transmute(ORIGINAL.load(Relaxed));
    orig(this, info, pass_ptr);
}

/// Offline test hook (tools\probe_test.py): run the same install against a fake image built by the test.
#[no_mangle]
pub unsafe extern "system" fn ProbeSelfTest(fake_base: usize) {
    Line::new().s("self test against a fake image at ").hex(fake_base as u64).write();
    install_at(fake_base);
}

unsafe fn install_at(base: usize) {
    if base == 0 {
        Line::new().s("no exe module: nothing done").write();
        return;
    }
    let image = rt::image_size(base);
    Line::new().s("exe base ").hex(base as u64).s(", image size ").hex(image as u64).write();
    if image != rt::IMAGE_SIZE_103 {
        Line::new().s("not SOTFS 1.0.3.0 (expected image size 1D76000): no hook").write();
        return;
    }
    let other = rt::GetModuleHandleA(b"dinput8.dll\0".as_ptr());
    Line::new().s("a dinput8.dll is loaded at ").hex(other as u64).s(" (0 = none yet)").write();
    EXE_BASE.store(base, Relaxed);
    let slot = (base + SLOT_RVA) as *mut usize;
    let have = *slot;
    if have != base + DRAW_RVA {
        Line::new().s("vtable slot exe+10DED80 holds exe+").hex((have.wrapping_sub(base)) as u64)
            .s(", expected exe+30CB60: no hook").write();
        return;
    }
    ORIGINAL.store(have, Relaxed);
    let mut old = 0u32;
    if rt::VirtualProtect(slot as *mut c_void, 8, 4, &mut old) == 0 {
        Line::new().s("VirtualProtect failed: no hook").write();
        return;
    }
    *slot = draw_hook as usize;
    let mut back = 0u32;
    rt::VirtualProtect(slot as *mut c_void, 8, old, &mut back);
    Line::new().s("hook in place: vtable slot exe+10DED80 -> probe, original exe+30CB60 kept (old protection ")
        .hex(old as u64).s(")").write();
}

#[no_mangle]
pub unsafe extern "system" fn DllMain(module: *mut c_void, reason: u32, _reserved: *mut c_void) -> i32 {
    if reason == 1 {
        rt::init_log(module);
        Line::new().s("---- ds2pt_probe 0.1 loaded at ").hex(module as u64).s(", tick ").dec(rt::GetTickCount() as u64)
            .s(", thread ").dec(rt::GetCurrentThreadId() as u64).write();
        install_at(rt::GetModuleHandleA(core::ptr::null()) as usize);
    }
    1
}
