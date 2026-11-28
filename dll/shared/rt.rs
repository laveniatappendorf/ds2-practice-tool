//! Shared by the DS2 Practice Tool DLLs (probe, view): what the C runtime would have supplied, a small log writer,
//! and reads that fail instead of crashing. Included with `#[path = "../../shared/rt.rs"] mod rt;`.
//!
//! The DLLs are built without Visual Studio: no_std, no C runtime, imports made by rustc (raw-dylib).
#![allow(dead_code)]

use core::ffi::c_void;
use core::sync::atomic::{AtomicU32, Ordering::Relaxed};

pub const IMAGE_SIZE_103: u32 = 0x1D7_6000; // SOTFS 1.0.3.0 (the practice table's version check)

#[link(name = "kernel32", kind = "raw-dylib")]
extern "system" {
    pub fn GetModuleHandleA(name: *const u8) -> *mut c_void;
    pub fn GetModuleFileNameA(h: *mut c_void, buf: *mut u8, n: u32) -> u32;
    pub fn CreateFileA(name: *const u8, access: u32, share: u32, sec: *mut c_void, disp: u32, flags: u32, tmpl: *mut c_void) -> *mut c_void;
    pub fn WriteFile(h: *mut c_void, buf: *const u8, n: u32, written: *mut u32, ov: *mut c_void) -> i32;
    pub fn CloseHandle(h: *mut c_void) -> i32;
    pub fn VirtualProtect(addr: *mut c_void, size: usize, new: u32, old: *mut u32) -> i32;
    pub fn GetCurrentThreadId() -> u32;
    pub fn GetCurrentProcessId() -> u32;
    pub fn GetTickCount() -> u32;
    pub fn LoadLibraryA(name: *const u8) -> *mut c_void;
    pub fn GetProcAddress(h: *mut c_void, name: *const u8) -> *mut c_void;
    pub fn GetSystemDirectoryA(buf: *mut u8, n: u32) -> u32;
    pub fn ReadProcessMemory(process: *mut c_void, addr: *const c_void, buf: *mut c_void, n: usize, read: *mut usize) -> i32;
    pub fn CreateFileMappingA(file: *mut c_void, sec: *mut c_void, protect: u32, size_high: u32, size_low: u32, name: *const u8) -> *mut c_void;
    pub fn MapViewOfFile(mapping: *mut c_void, access: u32, off_high: u32, off_low: u32, n: usize) -> *mut c_void;
    pub fn GetLastError() -> u32;
}

// ---- what the C runtime would have supplied ----------------------------------------------------------------------
#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}

#[no_mangle]
pub static _fltused: i32 = 0;

/// Never called: nothing unwinds (panic = abort); core's unwind tables only name it.
#[no_mangle]
pub extern "C" fn __CxxFrameHandler3() -> i32 {
    1
}

// String instructions, so the compiler can't turn these back into calls to themselves.
#[no_mangle]
pub unsafe extern "C" fn memcpy(d: *mut u8, s: *const u8, n: usize) -> *mut u8 {
    core::arch::asm!("rep movsb", inout("rcx") n => _, inout("rdi") d => _, inout("rsi") s => _, options(nostack, preserves_flags));
    d
}

#[no_mangle]
pub unsafe extern "C" fn memmove(d: *mut u8, s: *const u8, n: usize) -> *mut u8 {
    if (d as usize) <= (s as usize) || (d as usize) >= (s as usize).wrapping_add(n) {
        core::arch::asm!("rep movsb", inout("rcx") n => _, inout("rdi") d => _, inout("rsi") s => _, options(nostack, preserves_flags));
    } else if n != 0 {
        core::arch::asm!("std", "rep movsb", "cld", inout("rcx") n => _, inout("rdi") d.add(n - 1) => _, inout("rsi") s.add(n - 1) => _, options(nostack));
    }
    d
}

#[no_mangle]
pub unsafe extern "C" fn memset(d: *mut u8, c: i32, n: usize) -> *mut u8 {
    core::arch::asm!("rep stosb", inout("rcx") n => _, inout("rdi") d => _, in("al") c as u8, options(nostack, preserves_flags));
    d
}

#[no_mangle]
pub unsafe extern "C" fn memcmp(a: *const u8, b: *const u8, n: usize) -> i32 {
    let mut i = 0;
    while i < n {
        let (x, y) = (core::ptr::read_volatile(a.add(i)), core::ptr::read_volatile(b.add(i)));
        if x != y {
            return x as i32 - y as i32;
        }
        i += 1;
    }
    0
}

// ---- reads that fail instead of crashing ---------------------------------------------------------------------------
/// Read `n` bytes of our own process through the kernel: a bad address gives false, not an access violation.
pub unsafe fn read(addr: usize, buf: *mut u8, n: usize) -> bool {
    if addr < 0x1_0000 || addr > 0x7FFF_FFFF_FFFF {
        return false;
    }
    let mut got = 0usize;
    // pseudo handle -1 = this process
    ReadProcessMemory(usize::MAX as *mut c_void, addr as *const c_void, buf as *mut c_void, n, &mut got) != 0 && got == n
}

pub unsafe fn rd_usize(addr: usize) -> Option<usize> {
    let mut v = 0usize;
    if read(addr, &mut v as *mut usize as *mut u8, 8) { Some(v) } else { None }
}

/// A pointer read that must itself look like a user-space pointer.
pub unsafe fn rd_ptr(addr: usize) -> Option<usize> {
    match rd_usize(addr) {
        Some(v) if v >= 0x1_0000 && v <= 0x7FFF_FFFF_FFFF => Some(v),
        _ => None,
    }
}

pub unsafe fn rd_f32x3(addr: usize) -> Option<[f32; 3]> {
    let mut v = [0f32; 3];
    if read(addr, v.as_mut_ptr() as *mut u8, 12) { Some(v) } else { None }
}

// ---- log -----------------------------------------------------------------------------------------------------------
static mut LOG_PATH: [u8; 320] = [0; 320];
static LOG_READY: AtomicU32 = AtomicU32::new(0);

pub struct Line {
    b: [u8; 240],
    n: usize,
}

impl Line {
    pub fn new() -> Line {
        Line { b: [0; 240], n: 0 }
    }
    fn push(&mut self, c: u8) {
        if self.n < self.b.len() - 2 {
            self.b[self.n] = c;
            self.n += 1;
        }
    }
    pub fn s(mut self, t: &str) -> Line {
        for &c in t.as_bytes() {
            self.push(c);
        }
        self
    }
    pub fn hex(mut self, v: u64) -> Line {
        let mut started = false;
        let mut i = 16;
        while i > 0 {
            i -= 1;
            let d = ((v >> (i * 4)) & 0xF) as u8;
            if d != 0 || started || i == 0 {
                started = true;
                self.push(if d < 10 { b'0' + d } else { b'A' + d - 10 });
            }
        }
        self
    }
    pub fn dec(mut self, mut v: u64) -> Line {
        let mut t = [0u8; 20];
        let mut k = 0;
        loop {
            t[k] = b'0' + (v % 10) as u8;
            v /= 10;
            k += 1;
            if v == 0 {
                break;
            }
        }
        while k > 0 {
            k -= 1;
            self.push(t[k]);
        }
        self
    }
    /// A float to two decimals (positions in metres).
    pub fn f2(mut self, v: f32) -> Line {
        if !(v > -1.0e9 && v < 1.0e9) {
            return self.s("?");
        }
        let neg = v < 0.0;
        let a = if neg { -v } else { v };
        let cents = (a * 100.0 + 0.5) as u64;
        if neg {
            self.push(b'-');
        }
        self = self.dec(cents / 100);
        self.push(b'.');
        self.push(b'0' + ((cents / 10) % 10) as u8);
        self.push(b'0' + (cents % 10) as u8);
        self
    }
    /// A float to three decimals (shape sizes and gaps, millimetres).
    pub fn f3(mut self, v: f32) -> Line {
        if !(v > -1.0e9 && v < 1.0e9) {
            return self.s("?");
        }
        let neg = v < 0.0;
        let a = if neg { -v } else { v };
        let milli = (a * 1000.0 + 0.5) as u64;
        if neg && milli != 0 {
            self.push(b'-');
        }
        self = self.dec(milli / 1000);
        self.push(b'.');
        self.push(b'0' + ((milli / 100) % 10) as u8);
        self.push(b'0' + ((milli / 10) % 10) as u8);
        self.push(b'0' + (milli % 10) as u8);
        self
    }
    /// A position, "(x y z)" to three decimals.
    pub fn v3(self, v: [f32; 3]) -> Line {
        self.s("(").f3(v[0]).s(" ").f3(v[1]).s(" ").f3(v[2]).s(")")
    }
    /// A signed whole number.
    pub fn int(self, v: i64) -> Line {
        if v < 0 { self.s("-").dec(v.unsigned_abs()) } else { self.dec(v as u64) }
    }
    /// Append the line to the log file (opened and closed each time: a handful of lines per run).
    pub unsafe fn write(mut self) {
        if LOG_READY.load(Relaxed) == 0 {
            return;
        }
        self.b[self.n] = b'\r';
        self.b[self.n + 1] = b'\n';
        let path = core::ptr::addr_of!(LOG_PATH) as *const u8;
        // FILE_APPEND_DATA, share read + write, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL
        let h = CreateFileA(path, 4, 3, core::ptr::null_mut(), 4, 0x80, core::ptr::null_mut());
        if h as isize != -1 && !h.is_null() {
            let mut w = 0u32;
            WriteFile(h, self.b.as_ptr(), (self.n + 2) as u32, &mut w, core::ptr::null_mut());
            CloseHandle(h);
        }
    }
}

/// The log sits next to the DLL: <dll path without .dll>.log
pub unsafe fn init_log(module: *mut c_void) {
    let p = core::ptr::addr_of_mut!(LOG_PATH) as *mut u8;
    let n = GetModuleFileNameA(module, p, 300) as usize;
    if n == 0 || n >= 300 {
        return;
    }
    let mut dot = n;
    let mut i = n;
    while i > 0 {
        i -= 1;
        let c = *p.add(i);
        if c == b'.' {
            dot = i;
            break;
        }
        if c == b'\\' || c == b'/' {
            break;
        }
    }
    let ext = b".log\0";
    let mut k = 0;
    while k < ext.len() {
        *p.add(dot + k) = ext[k];
        k += 1;
    }
    LOG_READY.store(1, Relaxed);
}

/// The exe's image size from its PE header (e_lfanew at +3C, SizeOfImage at PE +50); 0 when unreadable.
pub unsafe fn image_size(base: usize) -> u32 {
    let mut lfanew = 0u32;
    if !read(base + 0x3C, &mut lfanew as *mut u32 as *mut u8, 4) {
        return 0;
    }
    let mut size = 0u32;
    if !read(base + lfanew as usize + 0x50, &mut size as *mut u32 as *mut u8, 4) {
        return 0;
    }
    size
}

// ---- dinput8 shape, so Mod Engine can chain-load the DLL (or it can sit in the dinput8.dll slot itself) --------------
static REAL_CREATE: core::sync::atomic::AtomicUsize = core::sync::atomic::AtomicUsize::new(0);
static CREATE_CALLS: AtomicU32 = AtomicU32::new(0);

#[no_mangle]
pub unsafe extern "system" fn DirectInput8Create(inst: *mut c_void, version: u32, riid: *const c_void, out: *mut *mut c_void, outer: *mut c_void) -> i32 {
    if CREATE_CALLS.fetch_add(1, Relaxed) == 0 {
        Line::new().s("DirectInput8Create called: loaded as dinput8.dll or chain-loaded by Mod Engine").write();
    }
    let mut f = REAL_CREATE.load(Relaxed);
    if f == 0 {
        let mut path = [0u8; 300];
        let n = GetSystemDirectoryA(path.as_mut_ptr(), 260) as usize;
        let tail = b"/dinput8.dll\0";
        let mut i = 0;
        while i < tail.len() {
            path[n + i] = tail[i];
            i += 1;
        }
        let h = LoadLibraryA(path.as_ptr());
        if !h.is_null() {
            f = GetProcAddress(h, b"DirectInput8Create\0".as_ptr()) as usize;
            REAL_CREATE.store(f, Relaxed);
        }
        Line::new().s("system dinput8.dll at ").hex(h as u64).s(", DirectInput8Create at ").hex(f as u64).write();
    }
    if f == 0 {
        return 0x8000_4005u32 as i32; // E_FAIL
    }
    let real: unsafe extern "system" fn(*mut c_void, u32, *const c_void, *mut *mut c_void, *mut c_void) -> i32 = core::mem::transmute(f);
    real(inst, version, riid, out, outer)
}

// ---- small typed reads and maths (no C runtime, so no libm) ----------------------------------------------------------
/// Read any plain value; None when the address is bad.
pub unsafe fn rd<T: Copy>(addr: usize) -> Option<T> {
    let mut v = core::mem::MaybeUninit::<T>::zeroed();
    if read(addr, v.as_mut_ptr() as *mut u8, core::mem::size_of::<T>()) { Some(v.assume_init()) } else { None }
}

pub fn sqrt(x: f32) -> f32 {
    use core::arch::x86_64::{_mm_cvtss_f32, _mm_set_ss, _mm_sqrt_ss};
    unsafe { _mm_cvtss_f32(_mm_sqrt_ss(_mm_set_ss(x))) }
}
