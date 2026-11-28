//! On-screen labels (0.12, 28 Nov 2026): one line of text, such as "Move 9 - Hop away and lunge", drawn with the same
//! line-list call as the hitboxes. The author picked style C from the mock-ups (tools\mock_move_label.py): white letters
//! with a black edge. The letters are Hershey Simplex strokes (font.rs, made by tools\make_stroke_font.py).
//!
//! The window decides the text (the target's last attack and the name you gave it) and writes it into the link block
//! (layout below); the DLL draws whatever is there, every frame, while the window's heartbeat is fresh.
//!
//! Facing the camera (read from the exe 28 Nov, static, not live-checked yet). The scene callback exe+30CB60 gives each
//! pass's draw context the frame's camera: exe+B11840(context, camera) with camera = CameraManager [GameManagerImp +
//! 20] + 50 + 90 * [CameraManager + 48]; exe+B11840 keeps the pointer at context + 250 and builds the context's view
//! matrix (exe+AE7C10 = the inverse of the camera's first 64 bytes) and projection (exe+AE7AB0 -> exe+1A90, which is
//! DirectXMath's XMMatrixPerspectiveFovLH: field of view +50, near +54, far +58, size in pixels +5C / +60 (ints), +70
//! a flag that takes another path). So the camera's first 64 bytes are its world matrix in DirectXMath's layout:
//! row 0 = the screen's right, row 1 = its up, row 2 = the look direction, row 3 = the camera's position. Cross-check:
//! camera record 2's row 3 is CameraManager + 1A0, which the window already reads live as the camera position.
//! Text laid out along rows 0 and 1 is flat to the screen, and its size in pixels can be held fixed:
//!     one pixel at depth z = 2 z tan(fov / 2) / height
//!
//! Thick letters with 1-pixel lines, cheaply: each stroke is drawn again shifted by whole pixels across its minor axis
//! (up / down for a stroke that runs more across than up, left / right otherwise): white at -1, 0, +1; the black edge
//! at -3, -2, +2, +3, lengthened 2 pixels at each end and set a hair further from the camera, so white wins where they
//! meet whatever the depth test does. 7 lines a stroke instead of the mock-up's 49, and by eye the same (28 Nov,
//! 3x zoom). If the frame has no room for that, the label steps down to white thick, then thin.
//!
//! Link, window -> DLL (added in 0.12 at +400; older DLLs ignore it):
//!   +400 sequence: the window makes it odd while it writes the rest, even when done
//!   +404 show (1) / hide (0)
//!   +408 the character to stand above (CharacterCtrl*, 8 bytes; place 0)
//!   +410 capital height in thousandths of the screen height (0 = 19: 27 pixels at 1440)
//!   +414 style: 0 white with a black edge, 1 white thick, 2 white thin
//!   +418 place: 0 above the character's hit model, 1 top of the screen
//!   +420 the text: 128 bytes, ASCII, ends at the first 0 (anything outside 32 to 126 is drawn as '?')
//! DLL -> window: +280 label status (LABEL_* below), +284 frames drawn since loading, +288 KB last frame, +28C the style
//! it was drawn in.
use super::*;
use crate::font;

pub const L_LABEL_SEQ: usize = 0x400;
pub const L_LABEL_SHOW: usize = 0x404;
pub const L_LABEL_CHR: usize = 0x408;
pub const L_LABEL_SIZE: usize = 0x410;
pub const L_LABEL_STYLE: usize = 0x414;
pub const L_LABEL_PLACE: usize = 0x418;
pub const L_LABEL_TEXT: usize = 0x420;
pub const TEXT_MAX: usize = 128;
pub const STATE_LABEL: usize = 0x280;
pub const STATE_LABEL_FRAMES: usize = 0x284;
pub const STATE_LABEL_KB: usize = 0x288;
pub const STATE_LABEL_STYLE: usize = 0x28C;

pub const LABEL_OFF: u32 = 0;
pub const LABEL_DRAWN: u32 = 1;
pub const LABEL_NO_CAMERA: u32 = 2; // the camera record is missing or failed its checks
pub const LABEL_NO_CHARACTER: u32 = 3; // not a character, dead, or no hit model to stand on
pub const LABEL_BEHIND: u32 = 4; // the spot is behind the camera (or nearer than its near plane)
pub const LABEL_NO_ROOM: u32 = 5; // the frame's draw allowance has no room even for thin letters
pub const LABEL_NO_TEXT: u32 = 6; // empty text

pub const STYLE_EDGE: u32 = 0;
pub const STYLE_THICK: u32 = 1;
pub const STYLE_THIN: u32 = 2;

const CAMERA_OFFSET: usize = 0x250; // draw context + 250 = the frame's camera record (exe+B11840)
const SIZE_DEFAULT: u32 = 19;
const LIFT_PX: f32 = 14.0; // gap between the top of the character and the text's baseline
const TOP_MARGIN: f32 = 0.07; // place 1: the capitals' top sits this far below the screen's top (share of its height)
const LABEL_VERTS_MAX: usize = 12_288; // 384 KB: the rest of the frame's 640 KB stays for the shapes
const BLACK: [f32; 4] = [0.0, 0.0, 0.0, 1.0];

pub static STATUS: AtomicU32 = AtomicU32::new(LABEL_OFF);
pub static FRAMES: AtomicU32 = AtomicU32::new(0);
pub static KB: AtomicU32 = AtomicU32::new(0);
pub static STYLE_USED: AtomicU32 = AtomicU32::new(0);
static NOTES: AtomicU32 = AtomicU32::new(0); // log lines about refusals (a few only)
static TEXT_NOTES: AtomicU32 = AtomicU32::new(0);
static FIRST_NOTED: AtomicU32 = AtomicU32::new(0);
static LAST_STATUS: AtomicU32 = AtomicU32::new(u32::MAX);
static LAST_WHY: AtomicUsize = AtomicUsize::new(0); // the last camera refusal logged (its text's address)

// the last text read whole from the link (a torn read keeps this one); used only inside the draw (BUSY held)
static mut TEXT: [u8; TEXT_MAX] = [0; TEXT_MAX];
static mut TEXT_LEN: usize = 0;
static mut TEXT_SEQ: u32 = u32::MAX;

/// The window wants a label and is still there (heartbeat fresh): a closed window leaves no label frozen on screen.
pub unsafe fn wanted() -> bool {
    LINK.load(Relaxed) != 0 && link_get(L_LABEL_SHOW) != 0 && rt::GetTickCount().wrapping_sub(link_get(L_HEARTBEAT)) < HEARTBEAT_MS
}

fn absf(x: f32) -> f32 {
    if x < 0.0 { -x } else { x }
}

/// sin and cos by their series, good to about 1e-6 for |x| up to 1.4 (no libm in this DLL).
fn sin_cos(x: f32) -> (f32, f32) {
    let x2 = x * x;
    let s = x * (1.0 - x2 / 6.0 * (1.0 - x2 / 20.0 * (1.0 - x2 / 42.0 * (1.0 - x2 / 72.0 * (1.0 - x2 / 110.0)))));
    let c = 1.0 - x2 / 2.0 * (1.0 - x2 / 12.0 * (1.0 - x2 / 30.0 * (1.0 - x2 / 56.0 * (1.0 - x2 / 90.0 * (1.0 - x2 / 132.0)))));
    (s, c)
}

/// The frame's camera, from the record the draw context was given.
pub struct Cam {
    pub r: V3,
    pub u: V3,
    pub f: V3,
    pub pos: V3,
    pub fov: f32,
    pub tan_half: f32,
    pub near: f32,
    pub w: u32,
    pub h: u32,
    pub det: f32,
    pub record: usize,
}

unsafe fn camera(ctx: usize) -> Result<Cam, &'static str> {
    let rec = rt::rd_ptr(ctx + CAMERA_OFFSET).ok_or("no camera record at draw context + 250")?;
    let m: [f32; 16] = rt::rd(rec).ok_or("camera matrix unreadable")?;
    let (r, u, f, pos) = ([m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]], [m[12], m[13], m[14]]);
    let (fov, near) = (rt::rd::<f32>(rec + 0x50).unwrap_or(0.0), rt::rd::<f32>(rec + 0x54).unwrap_or(0.0));
    let (w, h) = (rt::rd::<u32>(rec + 0x5C).unwrap_or(0), rt::rd::<u32>(rec + 0x60).unwrap_or(0));
    let other_path = rt::rd::<u8>(rec + 0x70).unwrap_or(1);
    if !(sane(r) && sane(u) && sane(f) && sane(pos)) {
        return Err("camera matrix not finite");
    }
    for v in [r, u, f] {
        if absf(dot(v, v) - 1.0) > 0.04 {
            return Err("camera axes are not unit length");
        }
    }
    if absf(dot(r, u)) > 0.03 || absf(dot(r, f)) > 0.03 || absf(dot(u, f)) > 0.03 {
        return Err("camera axes are not square to each other");
    }
    if !(fov > 0.1 && fov < 2.6) {
        return Err("camera field of view out of range");
    }
    if !(near > 0.0005 && near < 10.0) {
        return Err("camera near plane out of range");
    }
    if !(h >= 120 && h <= 16384 && w >= 120 && w <= 32768) {
        return Err("camera size in pixels out of range");
    }
    if other_path != 0 {
        return Err("camera +70 set (not the plain perspective path)");
    }
    let (s, c) = sin_cos(fov * 0.5);
    Ok(Cam { r, u, f, pos, fov, tan_half: s / c, near, w, h, det: dot(cross(r, u), f), record: rec })
}

/// The top of a character's hit model (the highest point of its bodies) and that body's x / z: where a label stands.
unsafe fn character_top(base: usize, chr: usize) -> Option<V3> {
    let vt = rt::rd_usize(chr)?;
    if vt != base + VT_CHARACTER && vt != base + VT_PLAYER {
        return None;
    }
    if rt::rd::<i32>(chr + 0x168)? <= 0 {
        return None;
    }
    let h = hit_model(base, chr)?;
    let mut bodies = [0usize; 64];
    let count = hit_model_bodies(h, &mut bodies);
    let mut best: Option<V3> = None;
    let mut i = 0;
    while i < count {
        let body = bodies[i];
        i += 1;
        match rt::rd::<[usize; 3]>(body) {
            Some(head) if body != 0 && head[0] == base + VT_HK_RIGID_BODY && head[2] != 0 => {}
            _ => continue,
        }
        let (at, (kind, r, a, b)) = match (body_frame(body), read_shape(body, "label's character")) {
            (Some(f), Some(s)) => (f, s),
            _ => continue,
        };
        let top = match kind {
            0 => at.pos[1] + r,
            4 => world(&at, a)[1].max(world(&at, b)[1]) + r,
            3 => at.pos[1] + absf(at.x[1]) * a[0] + absf(at.y[1]) * a[1] + absf(at.z[1]) * a[2],
            _ => at.pos[1],
        };
        if best.map_or(true, |p| top > p[1]) {
            best = Some([at.pos[0], top, at.pos[2]]);
        }
    }
    best
}

/// Copy the text out of the link if the window is not halfway through writing it. False = no text.
unsafe fn read_text() -> bool {
    let s1 = link_get(L_LABEL_SEQ);
    if s1 & 1 == 0 && s1 != TEXT_SEQ {
        let l = LINK.load(Relaxed);
        let mut buf = [0u8; TEXT_MAX];
        let mut n = 0;
        while n < TEXT_MAX {
            let c = core::ptr::read_volatile((l + L_LABEL_TEXT + n) as *const u8);
            if c == 0 {
                break;
            }
            buf[n] = if (font::FIRST..=font::LAST).contains(&c) { c } else { b'?' };
            n += 1;
        }
        if link_get(L_LABEL_SEQ) == s1 {
            let t = addr_of_mut!(TEXT) as *mut u8;
            let same = n == TEXT_LEN && core::slice::from_raw_parts(t, n) == &buf[..n];
            core::ptr::copy_nonoverlapping(buf.as_ptr(), t, TEXT_MAX);
            TEXT_LEN = n;
            TEXT_SEQ = s1;
            if !same && TEXT_NOTES.fetch_add(1, Relaxed) < 40 {
                Line::new().s("label text: \"").s(core::str::from_utf8_unchecked(&buf[..n.min(150)])).s("\"").write();
            }
        }
    }
    TEXT_LEN > 0
}

fn glyph(c: u8) -> font::Glyph {
    font::GLYPHS[(c.clamp(font::FIRST, font::LAST) - font::FIRST) as usize]
}

/// Call f(x0, y0, x1, y1) for every stroke segment of the text, in font units (y up from the baseline, x from the
/// text's left edge). Returns the text's width in font units.
fn segments(text: &[u8], mut f: impl FnMut(f32, f32, f32, f32)) -> f32 {
    let mut pen = 0.0f32;
    for &c in text {
        let g = glyph(c);
        let mut prev: Option<(f32, f32)> = None;
        let mut k = g.start as usize;
        while k < (g.start + g.count) as usize {
            let (x, y) = (font::POINTS[2 * k], font::POINTS[2 * k + 1]);
            k += 1;
            if x == font::PEN_UP {
                prev = None;
                continue;
            }
            let p = (pen + x as f32, y as f32);
            if let Some(q) = prev {
                f(q.0, q.1, p.0, p.1);
            }
            prev = Some(p);
        }
        pen += g.advance as f32;
    }
    pen
}

fn copies(style: u32) -> usize {
    match style {
        STYLE_EDGE => 7,
        STYLE_THICK => 3,
        _ => 1,
    }
}

/// Everything needed to lay the label out in the world: `origin` = the baseline's left end, `px_r` / `px_u` = one
/// pixel along the screen's right / up, `back` = the black edge's push away from the camera.
pub struct Plan {
    origin: V3,
    px_r: V3,
    px_u: V3,
    back: V3,
    unit_px: f32,
    style: u32,
    segs: usize,
}

fn note_status(s: u32) {
    STATUS.store(s, Relaxed);
    if LAST_STATUS.swap(s, Relaxed) != s && NOTES.fetch_add(1, Relaxed) < 30 {
        let what = match s {
            LABEL_OFF => "off",
            LABEL_DRAWN => "drawn",
            LABEL_NO_CAMERA => "not drawn: no usable camera",
            LABEL_NO_CHARACTER => "not drawn: the character is gone, dead or has no hit model",
            LABEL_BEHIND => "not drawn: its spot is behind the camera",
            LABEL_NO_ROOM => "not drawn: no room in this frame's draw allowance",
            _ => "not drawn: no text",
        };
        unsafe { Line::new().s("label: ").s(what).write() };
    }
}

/// Called when the label is not wanted this frame (window hid it or went away).
pub fn off() {
    if STATUS.load(Relaxed) != LABEL_OFF {
        note_status(LABEL_OFF);
        KB.store(0, Relaxed);
    }
}

/// Before the context is touched: can the label be drawn this frame, and where? None = not this frame (status set).
pub unsafe fn prepare(base: usize, ctx: usize) -> Option<Plan> {
    if !read_text() {
        note_status(LABEL_NO_TEXT);
        return None;
    }
    let cam = match camera(ctx) {
        Ok(c) => c,
        Err(why) => {
            // each new reason once (not once a frame)
            if LAST_WHY.swap(why.as_ptr() as usize, Relaxed) != why.as_ptr() as usize && NOTES.fetch_add(1, Relaxed) < 30 {
                Line::new().s("label: camera refused: ").s(why).write();
            }
            note_status(LABEL_NO_CAMERA);
            return None;
        }
    };
    LAST_WHY.store(0, Relaxed);
    let size = match link_get(L_LABEL_SIZE) {
        0 => SIZE_DEFAULT,
        s => s.clamp(6, 80),
    };
    let cap_px = cam.h as f32 * size as f32 / 1000.0;
    let unit_px = cap_px / font::CAP;
    let text = core::slice::from_raw_parts(addr_of!(TEXT) as *const u8, TEXT_LEN);
    let mut segs = 0usize;
    let width_px = segments(text, |_, _, _, _| segs += 1) * unit_px;

    let (anchor, depth, baseline_px) = if link_get(L_LABEL_PLACE) == 1 {
        // top of the screen: a spot straight ahead, close enough that little can come between it and the camera
        let d = (cam.near * 4.0).max(0.6);
        let half_px = cam.h as f32 * 0.5;
        (add(cam.pos, mul(cam.f, d)), d, half_px - cam.h as f32 * TOP_MARGIN - cap_px)
    } else {
        let chr = (link_get(L_LABEL_CHR) as usize) | (link_get(L_LABEL_CHR + 4) as usize) << 32;
        let top = match character_top(base, chr) {
            Some(t) => t,
            None => {
                note_status(LABEL_NO_CHARACTER);
                return None;
            }
        };
        let z = dot(sub(top, cam.pos), cam.f);
        (top, z, LIFT_PX)
    };
    if !(depth > cam.near * 1.5) {
        note_status(LABEL_BEHIND);
        return None;
    }
    let wpp = 2.0 * depth * cam.tan_half / cam.h as f32; // metres per pixel at that depth
    let (px_r, px_u) = (mul(cam.r, wpp), mul(cam.u, wpp));
    let origin = add(anchor, add(mul(px_r, -width_px * 0.5), mul(px_u, baseline_px)));
    let style = link_get(L_LABEL_STYLE).min(STYLE_THIN);
    let plan = Plan { origin, px_r, px_u, back: mul(cam.f, depth * 0.003), unit_px, style, segs };
    if FIRST_NOTED.swap(1, Relaxed) == 0 {
        Line::new().s("label camera: record ").hex(cam.record as u64).s(", pos").v3(cam.pos).s(", fov ").f3(cam.fov).s(", near ").f3(cam.near)
            .s(", ").dec(cam.w as u64).s(" x ").dec(cam.h as u64).s(", det ").f3(cam.det).write();
        Line::new().s("label camera axes: right").v3(cam.r).s(", up").v3(cam.u).s(", look").v3(cam.f).write();
        Line::new().s("label first plan: anchor").v3(anchor).s(", depth ").f2(depth).s(" m, capitals ").f2(cap_px).s(" px, ")
            .dec(segs as u64).s(" strokes, style ").dec(style as u64).write();
    }
    Some(plan)
}

/// One line of the label, flushing the buffer when it is full. False = the game's memory refused a draw (stop).
unsafe fn label_line(ctx: usize, draw: ContextDraw, a: V3, b: V3, col: [f32; 4]) -> bool {
    if VERT_COUNT + 2 > VERT_CAP {
        flush(ctx, draw);
        if FRAME_STOP {
            return false;
        }
    }
    one_line(a, b, col);
    FRAME_VERTS += 2;
    true
}

/// Draw the label: black edges of every stroke first, then the white. Fits the style to the room left.
pub unsafe fn build(ctx: usize, draw: ContextDraw, p: &Plan) {
    let room = (FRAME_ALLOW.saturating_sub(FRAME_VERTS)).min(LABEL_VERTS_MAX);
    let mut style = p.style;
    while 2 * p.segs * copies(style) > room && style < STYLE_THIN {
        style += 1;
    }
    if 2 * p.segs * copies(style) > room {
        note_status(LABEL_NO_ROOM);
        KB.store(0, Relaxed);
        return;
    }
    let before = FRAME_VERTS;
    let text = core::slice::from_raw_parts(addr_of!(TEXT) as *const u8, TEXT_LEN);
    let mut ok = true;
    let at = |x: f32, y: f32, ox: f32, oy: f32| add(p.origin, add(mul(p.px_r, x * p.unit_px + ox), mul(p.px_u, y * p.unit_px + oy)));
    for pass in 0..2 {
        if pass == 0 && style != STYLE_EDGE {
            continue;
        }
        segments(text, |x0, y0, x1, y1| {
            if !ok {
                return;
            }
            // minor axis on screen (the text is flat to the screen, so font units are screen directions)
            let across = absf(x1 - x0) >= absf(y1 - y0);
            let (mx, my) = if across { (0.0, 1.0) } else { (1.0, 0.0) };
            if pass == 0 {
                // black: 2 pixels longer at each end, a hair further from the camera
                let (dx, dy) = ((x1 - x0) * p.unit_px, (y1 - y0) * p.unit_px);
                let len = rt::sqrt(dx * dx + dy * dy);
                let (ex, ey) = if len > 1.0e-4 { (dx / len * 2.0, dy / len * 2.0) } else { (0.0, 0.0) };
                for k in [-3.0f32, -2.0, 2.0, 3.0] {
                    let a = add(at(x0, y0, mx * k - ex, my * k - ey), p.back);
                    let b = add(at(x1, y1, mx * k + ex, my * k + ey), p.back);
                    ok = ok && label_line(ctx, draw, a, b, BLACK);
                }
            } else {
                let ks: &[f32] = if style == STYLE_THIN { &[0.0] } else { &[-1.0, 0.0, 1.0] };
                for &k in ks {
                    ok = ok && label_line(ctx, draw, at(x0, y0, mx * k, my * k), at(x1, y1, mx * k, my * k), WHITE);
                }
            }
        });
    }
    if !ok {
        note_status(LABEL_NO_ROOM);
        return;
    }
    KB.store((((FRAME_VERTS - before) * core::mem::size_of::<Vertex>() + 1023) >> 10) as u32, Relaxed);
    STYLE_USED.store(style, Relaxed);
    FRAMES.fetch_add(1, Relaxed);
    if style != p.style && NOTES.fetch_add(1, Relaxed) < 30 {
        Line::new().s("label: drawn in style ").dec(style as u64).s(" instead of ").dec(p.style as u64).s(" (room for ").dec(room as u64).s(" vertices)").write();
    }
    note_status(LABEL_DRAWN);
}
