//! DS2 Practice Tool: view DLL 0.13.0. Draws live attack hitboxes and character hurtboxes in the game's 3D scene, holds
//! or slows the game step, writes one frame's shapes to the log on request, and takes commands from the window. 0.12:
//! also draws one line of text the window asks for (the target's move name), see label.rs.
//! It writes no game value and patches no game code (pointers in the exe's read-only data are swapped for
//! pass-throughs: the scene draw callback, the in-game step, the scene update).
//!
//! Hook: the vtable slot exe+10DED80 (-> exe+30CB60, the scene draw callback). Live (L1, D1, D2, 11 Nov): the four
//! passes each run once a frame on pool threads with their own DrawDeferredContext; pass 1 draws in the 3D scene.
//! Drawing happens after the game's own callback, in one chosen pass:
//!   helper = game ctor exe+B40490(helper, context)      sets the debug shader and an identity world matrix
//!   context vtable +A8 (state, value)                   the four states the game's own grid routine sets
//!   context vtable +40 (1 = line list, vertex count, vertices, 0x20)   vertex = 4 floats position + 4 floats colour
//!                                                       (the deferred context copies them; the count is 16-bit)
//! The game's draw memory (0.11): every deferred draw is copied into one 2.75 MB heap shared with the game's own
//! drawing; when a copy fails the game crashes (0.10's thick lines did, D4b). So on DrawDeferredContext the DLL
//! records the draw itself with checked copies, and takes at most 640 KB a frame (0.11.2; see "the game's draw
//! memory" below for why the heap's own "in use" figure is not used as a limit).
//!
//! What is read (all with reads that fail instead of crashing):
//!   attack hitboxes  DamageManager [[exe+16148F0] + 10], vector +10 / +18 of 0x128-byte records, PXBullet* at +08,
//!                    damage id at +1C. Bullet: +20 target position, +30 target rotation (quaternion);
//!                    PXBulletRigidBody (exe+11E4668): Havok body [+108] (or [+110]); PXBulletPhantom (exe+11E34D8):
//!                    phantom [+F0]. Shape = [body + 20]: type byte +10 (0 sphere, 3 box, 4 capsule), radius +20,
//!                    capsule ends +30 / +40 (box: half extents +30) in the body's own space.
//!   hurtboxes        two models. HIT MODEL (every character): CharacterRigidBody (exe+10E0798) at [[CharacterCtrl +
//!                    E0] + 1B8] (EnemyActionCtrl) or + 1F8 (PlayerActionCtrl); 11 slots of 0x80 bytes from +60, an
//!                    hkpRigidBody at slot +20, collision layer 3; if byte +5E0 is set, a pointer array at +5E8 +60 /
//!                    +68 instead (DebugManager's hit-model drawer, DLL+183E0; found live 11 Nov).
//!                    RAGDOLL (player and human-shaped NPCs only): hkaRagdollInstance [[CharacterCtrl + 100] + 458]:
//!                    bodies +10, count +18 (18 bodies, layer 5). Each body's rotation columns +170 / +180 / +190,
//!                    position +1A0, shape as above.
//!                    THE HIT MODEL IS THE HURTBOX: in the game's collision filter (PXGroupFilter, 64 x 64 layer
//!                    table at filter +48, read live 11 Nov) the attack hitbox layer 26 collides with layer 3 (hit
//!                    model) and not with layer 5 (ragdoll). So only the hit model is drawn unless ViewParts asks.
//!   characters       the player [GameManagerImp + D0]; everyone else from CharacterManager [GameManagerImp + 18],
//!                    pointer array +10 / +18 (read from the exe 11 Nov; classes checked by vtable at run time).
//!   i-frames         [PlayerCtrl + B8] + 5F0, the roll counter (not 0 = protected this frame)
//!   frame counter    GameManagerImp + 104: +1 per display frame (it keeps counting while the game step is held,
//!                    seen live 11 Nov), so it shows that each draw is a new frame, not that the game stepped
//!
//! Two layers (DS2 Scholar PCindings\phantom-hitboxes-pc.md, live 6 and 11 Nov). Both a normal hitbox and a hit
//! model part are keyframed Havok bodies, and a keyframed body sits where the animation put it ONE FRAME AGO
//! (hitboxes: every frame, 6 Nov; hit model: it trails the pose by one frame, 11 Nov). So:
//!   contact  (default) everything where the physics has it now: normal hitboxes at their Havok body, phantom
//!            hitboxes at their target (they test at once), hit models at their bodies. The pair is consistent: a
//!            normal hitbox touching a hit model here is the contact behind damage on this frame. On screen both
//!            trail the character models by one frame.
//!   drawn    DebugManager's picture: hitboxes at this frame's target (where the weapon is on screen), hit models
//!            still at their bodies (one frame behind). A red overlap here is one frame early for the hitbox only.
//!
//! Keys (only while the game is the foreground window):
//!   F11          off -> attack hitboxes -> + player hurtbox -> + all hurtboxes -> off (starts off)
//!   Shift + F11  layer: contact <-> drawn (starts on contact)
//!   Ctrl + F11   next draw pass: 1 (default) -> 0 -> 2 -> 3 -> 1
//!   F1 / Pause       pause / resume the game (the in-game step is not run; camera and front end still are)
//!   F2 / Page Down   one game frame on (pauses first if running)
//!   F3 / Page Up     slow motion: 50 -> 25 -> 12 % -> full speed (the frame's dt is scaled, so it stays smooth;
//!                    frame counts are NOT those of normal play then: use pause + one frame on for exact frames)
//!   F10          write every shape of the next drawn frame to the log (both layers for hitboxes, every character's
//!                hit model, and the gap from each hitbox to each nearby character's nearest part), shown or not;
//!                its header carries the game step count (0.11.1), so dumps can be lined up frame by frame
//!                (tools\dump_read.py reads them)
//! While the window (the WPF app) is connected and says it reads the keyboard, these keys are left to it (it sends
//! the same actions through the link, and they can be rebound there); if its heartbeat stops, the keys come back.
//!
//! The link (for the window): a 4 KB shared memory block "Local\DS2PT_View_<game pid>", made when the DLL loads.
//!   +000 magic "DS2V", +004 layout 1, +008 DLL version (0x000900 = 0.9.0), +00C status (STATUS_* below), +010 pid
//!   window -> DLL:  +040 heartbeat (the window's GetTickCount), +044 1 = the window reads the keyboard,
//!                   +048 commands written, +04C commands done (the DLL's), +050 16 command slots of 4 u32
//!                   (id, a, b, c); the DLL runs them once a frame (draw pass 0), so a command waits at most a frame
//!   DLL -> window:  +200 onwards, rewritten every frame (STATE_* below)
//! Commands: 1 control(mode, pass) 2 layer(l) 3 parts(mask) 4 time(paused, hold, advance) 5 speed(%) 6 dump
//!           7 next mode 8 other layer 9 next pass 10 pause / resume 11 frames on(n) 12 next speed
//!           13 lines(1 thin, 2 medium, 3 thick, 0 next) (0.10; state +260)
//! State +264 to +27C (0.11): draw memory capacity and use (KB), ours last frame (KB), shapes thinned / left out last
//! frame, frames cut short, draw copies refused (since loading).
//! The label (0.12, label.rs): window -> DLL +400 to +49F (text and how to draw it), DLL -> window +280 to +28C.
//! Colours: red = normal hitbox, yellow = phantom hitbox (multi-hit / expanding), cyan = the player's hit model,
//! green = other characters' hit models, blue = ragdolls, white = the player's models while roll i-frames are on,
//! orange = a character's hit model while it can be counter-hit (0.13; white wins on the player),
//! magenta cross = a shape that is not a sphere, capsule or box. Everything is logged next to the DLL (ds2pt_view.log).
#![no_std]
#![allow(non_snake_case)]

#[path = "../../shared/rt.rs"]
mod rt;
mod font;
mod label;

use core::ffi::c_void;
use core::ptr::{addr_of, addr_of_mut};
use core::sync::atomic::{AtomicU32, AtomicUsize, Ordering::Relaxed};
use rt::Line;

const SLOT_RVA: usize = 0x10D_ED80; // vtable slot of ModelTestSceneImpl holding the scene draw callback
const DRAW_RVA: usize = 0x30_CB60; // the callback: (this, scene info, pass number*)
const CTX_OFFSET: usize = 0x3F0; // scene info +3F0 = the draw context
const HELPER_CTOR_RVA: usize = 0xB4_0490; // (helper, context)
const DRAW_GLOBAL_RVA: usize = 0x167_51F8; // the helper ctor reads [[this] + 68]
const GMI_RVA: usize = 0x161_48F0; // GameManagerImp
const VT_SET_STATE: usize = 0xA8;
const VT_DRAW: usize = 0x40;
/// Draw context classes we accept: DrawContext, DrawDeferredContext, DrawNativeDeferredContext (not DrawNullContext).
const CONTEXT_VTABLES: [usize; 3] = [0x11D_A738, 0x11D_B4B8, 0x11D_B7E8];
/// The states the game's own grid routine (exe+30CDC0) sets before drawing.
const STATES: [(u32, u32); 4] = [(0x19, 0), (6, 1), (7, 3), (8, 1)];
const PASS_ORDER: [u32; 4] = [1, 0, 2, 3];

// Time control (read from the exe and from DebugManager's own pause, 11 Nov): GameManagerImp's update (vtable slot 3)
// calls table[state](GameManagerImp, dt*) from a table of 32 step functions at exe+10C49E0. In game the state is 30
// (read live 11 Nov; entry 28, tried first, is never called in normal play), so entry 30 is the in-game step. Its
// body is obfuscated; DebugManager hooks the same function further in (exe+1BEC2B7). DebugManager pauses by not running that step and still updating the camera and the front end.
const STEP_SLOT_RVA: usize = 0x10C_4AD0; // table entry 30
const STEP_RVA: usize = 0x1B_F810; // the in-game step: (GameManagerImp, dt*)
const CAMERA_UPDATE_RVA: usize = 0x49_2880; // (CameraManager = [GameManagerImp + 20], dt*)
const FE_UPDATE_RVA: usize = 0x50_1C20; // (front end = [GameManagerImp + 22E0], dt by value)
// Smooth slow motion (DebugManager's Game Speed, detour DLL+34460): the scene's update (class ModelTestScene, vtable
// slot 2 at exe+10DEC88 -> exe+30C0D0, (this, dt by value)) gets the frame's dt; scaling it there slows the whole game
// in smaller steps. If that slot turns out not to be called, the in-game step's dt is scaled instead.
const SCENE_UPDATE_SLOT_RVA: usize = 0x10D_EC88;
const SCENE_UPDATE_RVA: usize = 0x30_C0D0;
const SPEEDS: [u32; 4] = [100, 50, 25, 12]; // per cent of full speed, in the order the slow key steps through

const VT_BULLET_RIGID: usize = 0x11E_4668; // PXBulletRigidBody
const VT_BULLET_PHANTOM: usize = 0x11E_34D8; // PXBulletPhantom
const VT_CHARACTER: usize = 0x10D_F218; // CharacterCtrl
const VT_PLAYER: usize = 0x10E_4BB8; // PlayerCtrl
const VT_HIT_MODEL: usize = 0x10E_0798; // CharacterRigidBody: a character's hit model (DebugManager's name for it)
const VT_HK_RIGID_BODY: usize = 0x112_6578; // hkpRigidBody
const ACTION_OFFSETS: [usize; 2] = [0x1B8, 0x1F8]; // where EnemyActionCtrl / PlayerActionCtrl keep the hit model
const RECORD: usize = 0x128; // one DamageManager record
const MAX_RECORDS: usize = 1024; // more than this = a torn read of the vector, skip the frame
const MAX_CHARACTERS: usize = 1024;
const MAX_HIT: usize = 160;
const MAX_HURT: usize = 1024;
const SHAPE_VERTS: usize = 136; // the most one shape needs (a capsule)
// One draw call (0.11: was 32,640). The game's count is 16-bit; small draws (128 KB) also let the memory check below
// stop close to its line. A thick capsule (1224 vertices) still fits.
const VERT_CAP: usize = 4096;
const NEAR: f32 = 50.0; // other characters further than this from the player are not drawn (metres)

// ---- the game's draw memory (0.11, after the thick-line crashes of 11 Nov, test D4b) -------------------------------------
// Every DrawDeferredContext records into ONE heap, "DrawCmdBuffer", 0x2C0000 bytes (2.75 MB), made at start-up
// (exe+AEEAD3: KatanaMainApp [exe+16751F8] + 48 = a holder; exe+B4DC60 carves the heap out of heap 3). A draw call
// (exe+B47000) copies its vertices into that heap (exe+B551B0; 8 KB and over straight from the heap). When the heap is
// full the copy comes back as 0, the game records the draw anyway, and it crashes when the frame is played back
// (memcpy from 0 at exe+1C31725, called from exe+96A161). D4b: three crashes, each 0.3 to 3 s after "thick" with
// everyone's hurtboxes (up to 4.2 MB a frame: more than the whole heap); the draw that failed was ours (31,248
// vertices). So 0.11 (1) read the heap's capacity and use before every draw and always left KEEP_FREE (1 MB) for the
// game, (2) takes at most FRAME_BYTES_MAX a frame, and (3) for DrawDeferredContext records the draw itself with the
// game's own two allocators, checking each, so a failed copy never reaches the game's playback.
// 0.11.2 (13 Nov, D4b second run: hurtboxes mostly not drawn, a flicker now and then): (1) is gone. The heap's "in use"
// figure (+40) rises to the WHOLE heap (2,883,056 of 2,883,552 bytes) on every frame of normal play and falls back to
// about 2.3 MB (read-only probe, 615,347 samples over 179 frames): it counts space handed out in chunks, not space
// filled, so it says nothing about room, and the 1 MB rule stopped almost every frame. What stays: (3), the checked
// copies (a refused copy skips our draw and ends our frame; it never reaches playback), and (2) at 640 KB a frame =
// the most 0.6 to 0.9 drew live without trouble (145 hit-model bodies thin, D3b; 0.10 crashed at 4.2 MB a frame).
// The heap's figures are still read and shown to the window, for information only.
const VT_DEFERRED: usize = 0x11D_B4B8; // DrawDeferredContext (its vtable +40 is exe+B47000)
const DEFERRED_DRAW_RVA: usize = 0xB4_7000; // (context, primitive, count, vertices, stride)
const VERTEX_ALLOC_RVA: usize = 0xB5_51B0; // (context + 2C0, bytes, alignment 10) -> copy of the vertices, or 0
const RECORD_ALLOC_RVA: usize = 0xB5_5580; // (context + 260, command 1F, 0, payload 10, alignment 8) -> record, or 0
/// exe+B47000 as shipped in 1.0.3.0 (187 bytes, its calls are relative): we copy what it does only if it is this code.
const DEFERRED_DRAW_CODE: [u8; 187] = hex187(
    b"48895c240848896c2410488974241857415641574883ec304d8bf9418bf88bda488bf141b9100000004533c0b21f4881c160020000\
48c744242008000000e83de500008b6c2470488d8ec002000066893841b8100000004c8bf08858020faffd4863ff488bd7e845e1000048\
8bd84885c0740e4c8bc7498bd7488bc8e84f610e0033c049895e08488b5c245041886e03488b6c2458488986400600004889864806000048\
898628060000488b742460b0014883c430415f415e5fc3",
);
const fn hex187(s: &[u8]) -> [u8; 187] {
    const fn nib(c: u8) -> u8 {
        if c >= b'a' { c - b'a' + 10 } else { c - b'0' }
    }
    assert!(s.len() == 374);
    let mut out = [0u8; 187];
    let mut i = 0;
    while i < 187 {
        out[i] = nib(s[2 * i]) << 4 | nib(s[2 * i + 1]);
        i += 1;
    }
    out
}
const CTX_HEAP_HOLDER: usize = 0x260; // DrawDeferredContext + 260 = the holder it was made with (exe+B55470)
const APP_HEAP_HOLDER: usize = 0x48; // KatanaMainApp + 48 = the same holder, for the other context classes
const VT_DRAW_HEAP: usize = 0x10E_4538; // [holder] = DLKRD::HeapAllocator<DLDynamicHeap<...>>; its + 8 = the heap
const HEAP_CAPACITY: usize = 0x460; // heap + 28 + 438 (allocator vtable +20 -> exe+378030 -> exe+857050)
const HEAP_USED: usize = 0x40; // heap + 28 + 18 (allocator vtable +28 -> exe+377F00 -> exe+857060)
const FRAME_BYTES_MAX: usize = 640 << 10; // our share of one frame (640 KB = 20,480 vertices = 150 thin capsules; 0.11.2)
const FRAME_BYTES_UNKNOWN: usize = 512 << 10; // if the heap can't be read (not seen; another build?)

const MODE_OFF: u32 = 0;
const MODE_HIT: u32 = 1;
const MODE_HIT_HURT: u32 = 2;
const MODE_ALL: u32 = 3;
const MODE_BOX: u32 = 9; // D1's test box, reachable through ViewControl only
const LAYER_DRAWN: u32 = 0;
const LAYER_CONTACT: u32 = 1;

// ---- the link with the window (layout described at the top) ----
const VERSION: u32 = 0x00_0D_00; // 0.13.0
const LINK_SIZE: usize = 0x1000;
const LINK_MAGIC: u32 = 0x5632_5344; // "DS2V"
const LINK_LAYOUT: u32 = 1;
const L_MAGIC: usize = 0x00;
const L_LAYOUT: usize = 0x04;
const L_VERSION: usize = 0x08;
const L_STATUS: usize = 0x0C;
const L_PID: usize = 0x10;
const L_HEARTBEAT: usize = 0x40;
const L_APP_KEYS: usize = 0x44;
const L_CMD_WRITE: usize = 0x48;
const L_CMD_READ: usize = 0x4C;
const L_RING: usize = 0x50;
const RING_SLOTS: u32 = 16;
const HEARTBEAT_MS: u32 = 1500; // the window counts as gone when its heartbeat is older than this
const STATE_SEQ: usize = 0x200;
const STATE_MODE: usize = 0x204;
const STATE_LAYER: usize = 0x208;
const STATE_PARTS: usize = 0x20C;
const STATE_PASS: usize = 0x210;
const STATE_PAUSED: usize = 0x214;
const STATE_HOLD: usize = 0x218;
const STATE_SPEED: usize = 0x21C;
const STATE_ADVANCE: usize = 0x220;
const STATE_TIME_OK: usize = 0x224; // the step hook is in place
const STATE_SCENE_HOOK: usize = 0x228; // the scene update hook has been called (smooth slow motion's route)
const STATE_KEYS: usize = 0x22C; // 0 the DLL reads the keys, 1 the window does
const STATE_DRAWS: usize = 0x230;
const STATE_NORMAL: usize = 0x234;
const STATE_PHANTOM: usize = 0x238;
const STATE_CHARACTERS: usize = 0x23C;
const STATE_BODIES: usize = 0x240;
const STATE_FRAME: usize = 0x244; // GameManagerImp +104 (display frames)
const STATE_HELD: usize = 0x248;
const STATE_DUMPS: usize = 0x24C;
const STATE_PLAYER_HP: usize = 0x250;
const STATE_IFRAMES: usize = 0x254;
const STATE_CALLS: usize = 0x258;
const STATE_COMMANDS: usize = 0x25C;
const STATE_LINES: usize = 0x260; // line thickness 1 to 3 (0.10; a 0.9 DLL leaves 0 here)
// 0.11, the game's draw memory (a 0.10 DLL leaves 0 here):
const STATE_HEAP_KB: usize = 0x264; // its capacity in KB (0 = not read)
const STATE_HEAP_USED_KB: usize = 0x268; // in use when the last drawn frame started, KB
const STATE_OURS_KB: usize = 0x26C; // what the last drawn frame took, KB
const STATE_THINNED: usize = 0x270; // shapes drawn thin instead of thick in the last drawn frame (no room)
const STATE_LEFT_OUT: usize = 0x274; // shapes not drawn at all in the last drawn frame (no room)
const STATE_SHORT: usize = 0x278; // frames cut short since loading (memory below the line, or a copy failed)
const STATE_FAILED: usize = 0x27C; // draw copies the game could not make since loading (the 0.10 crash; should stay 0)
// Thicker lines (0.10): DirectX 11 draws lines one pixel wide, so a thicker line is the same line drawn again, offset
// a little to each side (four copies per step: +-u, +-v square to the line). The offset grows with the shape's
// distance from the player, a stand-in for the camera's (about 4.5 m behind), so it stays about one pixel per step.
// Medium costs 5 times the vertices, thick 9: the game's draw memory is the limit (see "the game's draw memory"
// above; 0.10 assumed there was none and crashed the game). Each shape is drawn thick only while the frame stays
// within its allowance with room left for the shapes still to come at thin; then thin; past the allowance, not at all.
const LINES_PIXEL: f32 = 0.0008; // metres of offset per metre of distance, per step
const LINES_CAMERA: f32 = 4.5;
const STATUS_LOADED: u32 = 0; // the DLL is in, nothing hooked yet
const STATUS_HOOKED: u32 = 1; // views and time control
const STATUS_VIEWS_ONLY: u32 = 2; // views, no time control (the step entry held something else)
const STATUS_WRONG_EXE: u32 = 3;
const STATUS_SLOT_TAKEN: u32 = 4;
const STATUS_PROTECT_FAILED: u32 = 5;
const STATUS_NO_EXE: u32 = 6;

const RED: [f32; 4] = [1.0, 0.15, 0.1, 1.0];
const YELLOW: [f32; 4] = [1.0, 0.85, 0.0, 1.0];
const CYAN: [f32; 4] = [0.2, 0.85, 1.0, 1.0];
const WHITE: [f32; 4] = [1.0, 1.0, 1.0, 1.0];
const BLUE: [f32; 4] = [0.45, 0.5, 1.0, 1.0];
const LIME: [f32; 4] = [0.3, 1.0, 0.4, 1.0];
const MAGENTA: [f32; 4] = [1.0, 0.0, 1.0, 1.0];
const GREEN: [f32; 4] = [0.0, 1.0, 0.0, 1.0];
const ORANGE: [f32; 4] = [1.0, 0.5, 0.0, 1.0];

/// 0.13: the character can be counter-hit this frame. The same test as CalcHpDamage (exe 140138d50): status
/// [chr+0xB8]+0x630 != 0 (raised while [chr+0xC0]+0x54 is, i.e. inside a morpheme event 120 `AttackDuration` window,
/// 140368e70 / 1403a7ce0), or [chr+0xC0]+0xF4 bit 0x20 (TimeAct 111600, the player's attacks).
/// Research\DS2 Scholar PC\findings\counter-window-enemies-pc.md.
unsafe fn counter_open(chr: usize) -> bool {
    let state = rt::rd_ptr(chr + 0xB8).and_then(|f| rt::rd::<i32>(f + 0x630)).unwrap_or(0);
    let flag = rt::rd_ptr(chr + 0xC0).and_then(|f| rt::rd::<u8>(f + 0xF4)).unwrap_or(0);
    (state > 0 && state < 1000) || (flag & 0x20) != 0
}

/// cos and sin of k x 22.5 degrees (no libm in this build)
const COS: [f32; 17] = [
    1.0, 0.923_879_5, 0.707_106_8, 0.382_683_4, 0.0, -0.382_683_4, -0.707_106_8, -0.923_879_5, -1.0, -0.923_879_5,
    -0.707_106_8, -0.382_683_4, 0.0, 0.382_683_4, 0.707_106_8, 0.923_879_5, 1.0,
];
const SIN: [f32; 17] = [
    0.0, 0.382_683_4, 0.707_106_8, 0.923_879_5, 1.0, 0.923_879_5, 0.707_106_8, 0.382_683_4, 0.0, -0.382_683_4,
    -0.707_106_8, -0.923_879_5, -1.0, -0.923_879_5, -0.707_106_8, -0.382_683_4, 0.0,
];

#[link(name = "user32", kind = "raw-dylib")]
extern "system" {
    fn GetAsyncKeyState(key: i32) -> i16;
    fn GetForegroundWindow() -> *mut c_void;
    fn GetWindowThreadProcessId(window: *mut c_void, pid: *mut u32) -> u32;
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Vertex {
    pos: [f32; 4],
    col: [f32; 4],
}

/// The game's draw helper (it writes +00 context, +10..+4F a matrix with aligned moves, +50 a shader id).
#[repr(C, align(16))]
struct Helper([u8; 0x80]);

type V3 = [f32; 3];

/// A body's place in the world: three rotation columns and a position.
#[derive(Clone, Copy)]
struct Frame {
    x: V3,
    y: V3,
    z: V3,
    pos: V3,
}

/// One shape in its body's own space plus where the body is.
/// kind: 0 sphere, 4 capsule (ends a, b), 3 box (half extents a), anything else a small cross.
/// For the dump: hitboxes keep both places (`contact` = where the physics has it, `drawn` = its target; `have` bit 0 /
/// bit 1 = that one could be read), `tag` = damage id, `owner` = record index; character bodies: `tag` = part
/// (slot or list index, ragdoll parts from 100), `owner` = the character. `filter` = the body's collision filter
/// info (+4C: layer = low 6 bits, group = high 16 bits).
#[derive(Clone, Copy)]
struct Shape {
    kind: u8,
    r: f32,
    a: V3,
    b: V3,
    at: Frame,
    col: [f32; 4],
    contact: Frame,
    drawn: Frame,
    have: u8,
    phantom: bool,
    tag: u32,
    owner: usize,
    filter: u32,
}

const NO_FRAME: Frame = Frame { x: [0.0; 3], y: [0.0; 3], z: [0.0; 3], pos: [0.0; 3] };
const NO_SHAPE: Shape = Shape {
    kind: 0,
    r: 0.0,
    a: [0.0; 3],
    b: [0.0; 3],
    at: NO_FRAME,
    col: [0.0; 4],
    contact: NO_FRAME,
    drawn: NO_FRAME,
    have: 0,
    phantom: false,
    tag: 0,
    owner: 0,
    filter: 0,
};

/// The first 0x50 bytes of a Havok convex shape.
#[repr(C)]
#[derive(Clone, Copy)]
struct RawShape {
    _head: [u8; 0x10],
    kind: u8,
    _pad: [u8; 0xF],
    r: f32,
    _pad2: [u8; 0xC],
    a: [f32; 4],
    b: [f32; 4],
}

static EXE_BASE: AtomicUsize = AtomicUsize::new(0);
static ORIGINAL: AtomicUsize = AtomicUsize::new(0);
static CALLS: AtomicU32 = AtomicU32::new(0);
static PASS_CALLS: [AtomicU32; 8] = [
    AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0),
    AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0), AtomicU32::new(0),
];
static MODE: AtomicU32 = AtomicU32::new(MODE_OFF);
static LAYER: AtomicU32 = AtomicU32::new(LAYER_CONTACT);
static PARTS: AtomicU32 = AtomicU32::new(1); // bit 0 hit model (the hurtbox), bit 1 ragdoll (not hit by attacks)
static PASS_INDEX: AtomicU32 = AtomicU32::new(0);
static KEY_WAS_DOWN: AtomicU32 = AtomicU32::new(0);
static TIME_KEYS_DOWN: AtomicU32 = AtomicU32::new(0); // bit 0 F1 / Pause, bit 1 F2 / Page Down, bit 2 F3 / Page Up
static STEP_ORIGINAL: AtomicUsize = AtomicUsize::new(0);
static PAUSED: AtomicU32 = AtomicU32::new(0);
static ADVANCE: AtomicU32 = AtomicU32::new(0); // game frames still to run while paused
static HOLD: AtomicU32 = AtomicU32::new(1); // run the game step once every this many display frames
static HOLD_TICK: AtomicU32 = AtomicU32::new(0);
static HELD: AtomicU32 = AtomicU32::new(0); // display frames on which the step was not run
static STEPS: AtomicU32 = AtomicU32::new(0); // game steps run through our wrapper since loading (the dump's "game step")
static HELD_NOTED: AtomicU32 = AtomicU32::new(0);
static SCENE_ORIGINAL: AtomicUsize = AtomicUsize::new(0);
static SCENE_CALLS: AtomicU32 = AtomicU32::new(0);
static SPEED: AtomicU32 = AtomicU32::new(100); // per cent
static SPEED_NOTED: AtomicU32 = AtomicU32::new(0);
static KEYS_OFF: AtomicU32 = AtomicU32::new(0); // set by the offline test: no keyboard polling
static DRAWN: AtomicU32 = AtomicU32::new(0);
static REFUSALS: AtomicU32 = AtomicU32::new(0);
static BUSY: AtomicU32 = AtomicU32::new(0); // the buffers below are in use
static LAST_HIT_COUNT: AtomicU32 = AtomicU32::new(u32::MAX);
static HIT_LINES: AtomicU32 = AtomicU32::new(0);
static LAST_HURT_KEY: AtomicU32 = AtomicU32::new(u32::MAX);
static HURT_LINES: AtomicU32 = AtomicU32::new(0);
static FORGET: AtomicU32 = AtomicU32::new(1); // drop the hurtbox history (after any switch)
static LAST_FRAME: AtomicU32 = AtomicU32::new(0);
static FRAMES_SAME: AtomicU32 = AtomicU32::new(0);
static FRAMES_STEP: AtomicU32 = AtomicU32::new(0);
static FRAMES_SKIP: AtomicU32 = AtomicU32::new(0);
static SEEN_KINDS: AtomicU32 = AtomicU32::new(0); // bit n = shape type n already logged
static ODD_CLASSES: [AtomicUsize; 4] = [AtomicUsize::new(0), AtomicUsize::new(0), AtomicUsize::new(0), AtomicUsize::new(0)];
static DUMP_KEY_DOWN: AtomicU32 = AtomicU32::new(0);
static DUMP_REQ: AtomicU32 = AtomicU32::new(0); // a dump is wanted on the next drawn frame
static DUMPS: AtomicU32 = AtomicU32::new(0);
static LINK: AtomicUsize = AtomicUsize::new(0); // the shared block's address, 0 = no link
static KEYS_OWNER: AtomicU32 = AtomicU32::new(0); // 0 the DLL reads the keys, 1 the window does
static COMMANDS: AtomicU32 = AtomicU32::new(0);
static STATUS: AtomicU32 = AtomicU32::new(STATUS_LOADED);
// the last drawn frame's counts, for the window
static LAST_NORMAL: AtomicU32 = AtomicU32::new(0);
static LAST_PHANTOM: AtomicU32 = AtomicU32::new(0);
static LAST_CHARACTERS: AtomicU32 = AtomicU32::new(0);
static LAST_BODIES: AtomicU32 = AtomicU32::new(0);

// Big buffers live here, not on the stack (a frame over 4 KB would need the C runtime's stack probe).
// Only the chosen pass uses them, once a frame, and BUSY guards against anything else.
static mut HIT: [Shape; MAX_HIT] = [NO_SHAPE; MAX_HIT];
static mut HURT: [Shape; MAX_HURT] = [NO_SHAPE; MAX_HURT];
static mut VERTS: [Vertex; VERT_CAP] = [Vertex { pos: [0.0; 4], col: [0.0; 4] }; VERT_CAP];
static mut VERT_COUNT: usize = 0;
static LINES: AtomicU32 = AtomicU32::new(1); // 1 thin, 2 medium, 3 thick
static mut LINE_STEP: f32 = 0.0; // the offset of one step for the shape being built (0 = thin)
static mut LINE_STEPS: usize = 0;
static mut FRAME_VERTS: usize = 0; // vertices built this frame
static mut FRAME_ALLOW: usize = 0; // vertices this frame may take (from the draw memory, set at the frame's start)
static mut FRAME_STOP: bool = false; // the draw memory ran short: nothing more this frame
static mut FRAME_DRAWN: usize = 0; // bytes handed to the game this frame
static mut FRAME_THINNED: u32 = 0;
static mut FRAME_LEFT_OUT: u32 = 0;
static mut PLAYER_AT: Option<V3> = None;
static DEFERRED_OK: AtomicU32 = AtomicU32::new(0); // exe+B47000 is the code we copied (checked at install)
static HEAP_KB: AtomicU32 = AtomicU32::new(0);
static HEAP_USED_KB: AtomicU32 = AtomicU32::new(0);
static OURS_KB: AtomicU32 = AtomicU32::new(0);
static THINNED: AtomicU32 = AtomicU32::new(0);
static LEFT_OUT: AtomicU32 = AtomicU32::new(0);
static SHORT: AtomicU32 = AtomicU32::new(0);
static FAILED: AtomicU32 = AtomicU32::new(0);
static HEAP_NOTES: AtomicU32 = AtomicU32::new(0); // log lines written about the draw memory (a few only)
static HEAP_MISSING: AtomicU32 = AtomicU32::new(0); // the heap could not be read (logged once per loss)

type DrawFn = unsafe extern "system" fn(usize, usize, usize);
type ContextDraw = unsafe extern "system" fn(usize, u32, u32, *const Vertex, u32);

fn draw_pass() -> u64 {
    PASS_ORDER[(PASS_INDEX.load(Relaxed) as usize) % PASS_ORDER.len()] as u64
}

fn mode_name(mode: u32) -> &'static str {
    match mode {
        MODE_OFF => "OFF",
        MODE_HIT => "attack hitboxes",
        MODE_HIT_HURT => "attack hitboxes + player hurtbox",
        MODE_ALL => "attack hitboxes + all hurtboxes",
        MODE_BOX => "test box",
        _ => "?",
    }
}

fn layer_name(layer: u32) -> &'static str {
    if layer == LAYER_CONTACT { "contact" } else { "drawn" }
}

/// After any switch: log how draws lined up with game frames so far, then start the notes again.
unsafe fn reset_notes() {
    let (same, step, skip) = (FRAMES_SAME.swap(0, Relaxed), FRAMES_STEP.swap(0, Relaxed), FRAMES_SKIP.swap(0, Relaxed));
    if same + step + skip != 0 {
        Line::new().s("draws since the last switch: ").dec(step as u64).s(" one frame on, ").dec(same as u64)
            .s(" same frame again, ").dec(skip as u64).s(" skipped a frame (the game's frame counter)").write();
    }
    DRAWN.store(0, Relaxed);
    REFUSALS.store(0, Relaxed);
    LAST_HIT_COUNT.store(u32::MAX, Relaxed);
    HIT_LINES.store(0, Relaxed);
    LAST_HURT_KEY.store(u32::MAX, Relaxed);
    HURT_LINES.store(0, Relaxed);
    FORGET.store(1, Relaxed);
    for c in [&LAST_NORMAL, &LAST_PHANTOM, &LAST_CHARACTERS, &LAST_BODIES] {
        c.store(0, Relaxed);
    }
}

/// Log why nothing is drawn, a few times only (this runs every frame).
unsafe fn refuse(why: &str, value: u64) {
    if REFUSALS.fetch_add(1, Relaxed) < 6 {
        Line::new().s("not drawing: ").s(why).s(" (").hex(value).s(")").write();
    }
}

unsafe fn key_down(key: i32) -> bool {
    (GetAsyncKeyState(key) as u16 & 0x8000) != 0
}

unsafe fn set_time(paused: bool, hold: u32) {
    PAUSED.store(paused as u32, Relaxed);
    HOLD.store(if hold == 0 { 1 } else { hold }, Relaxed);
    ADVANCE.store(0, Relaxed);
    let l = Line::new().s("time: ");
    if paused { l.s("PAUSED").write() } else if hold > 1 { l.s("each game frame held ").dec(hold as u64).s(" display frames").write() } else { l.s("running").write() }
}

unsafe fn set_speed(percent: u32) {
    let percent = if percent < 5 { 5 } else if percent > 100 { 100 } else { percent };
    SPEED.store(percent, Relaxed);
    SPEED_NOTED.store(0, Relaxed);
    Line::new().s("time: speed ").dec(percent as u64).s(" %").write();
}

fn speed_factor() -> f32 {
    SPEED.load(Relaxed) as f32 / 100.0
}

// ---- the actions behind the keys (also the window's commands 7 to 12 and 6) ------------------------------------------
fn time_ok(who: &str) -> bool {
    if STEP_ORIGINAL.load(Relaxed) != 0 {
        return true;
    }
    unsafe { Line::new().s(who).s(": time control is not available (the step hook is not in place)").write() };
    false
}

unsafe fn act_next_mode(who: &str) {
    let next = match MODE.load(Relaxed) {
        MODE_OFF => MODE_HIT,
        MODE_HIT => MODE_HIT_HURT,
        MODE_HIT_HURT => MODE_ALL,
        _ => MODE_OFF,
    };
    MODE.store(next, Relaxed);
    reset_notes();
    Line::new().s(who).s(": ").s(mode_name(next)).s(", layer ").s(layer_name(LAYER.load(Relaxed))).s(", pass ").dec(draw_pass()).write();
}

unsafe fn act_other_layer(who: &str) {
    let layer = if LAYER.load(Relaxed) == LAYER_DRAWN { LAYER_CONTACT } else { LAYER_DRAWN };
    LAYER.store(layer, Relaxed);
    reset_notes();
    Line::new().s(who).s(": layer is now ").s(layer_name(layer)).write();
}

unsafe fn act_next_pass(who: &str) {
    let i = (PASS_INDEX.load(Relaxed) + 1) % PASS_ORDER.len() as u32;
    PASS_INDEX.store(i, Relaxed);
    reset_notes();
    Line::new().s(who).s(": draw pass is now ").dec(draw_pass()).write();
}

unsafe fn act_pause(who: &str) {
    if time_ok(who) {
        set_time(PAUSED.load(Relaxed) == 0, HOLD.load(Relaxed));
    }
}

/// `n` game frames on; pauses first if the game is running.
unsafe fn act_frames(who: &str, n: u32) {
    if time_ok(who) {
        if PAUSED.swap(1, Relaxed) == 0 {
            Line::new().s("time: PAUSED (by ").s(who).s("'s frame advance)").write();
        }
        let n = if n == 0 { 1 } else if n > 600 { 600 } else { n };
        let _ = ADVANCE.fetch_update(Relaxed, Relaxed, |a| Some(if a + n > 600 { 600 } else { a + n }));
    }
}

unsafe fn act_next_speed(who: &str) {
    if time_ok(who) {
        let speed = SPEED.load(Relaxed);
        let i = SPEEDS.iter().position(|s| *s == speed).unwrap_or(0);
        set_speed(SPEEDS[(i + 1) % SPEEDS.len()]);
    }
}

unsafe fn act_dump(who: &str) {
    DUMP_REQ.store(1, Relaxed);
    Line::new().s(who).s(": shape dump asked for (written on the next drawn frame)").write();
}

/// The window has the keyboard while it says so and its heartbeat is fresh. Logs each hand-over.
unsafe fn window_has_keys() -> bool {
    let l = LINK.load(Relaxed);
    let has = l != 0 && link_get(L_APP_KEYS) == 1 && rt::GetTickCount().wrapping_sub(link_get(L_HEARTBEAT)) < HEARTBEAT_MS;
    if KEYS_OWNER.swap(has as u32, Relaxed) != has as u32 {
        Line::new().s(if has { "keys: the window reads the keyboard now (the DLL's own keys are off)" } else { "keys: back to the DLL's own keys (the window let go or its heartbeat stopped)" }).write();
    }
    has
}

unsafe fn poll_keys() {
    if KEYS_OFF.load(Relaxed) != 0 {
        return;
    }
    let down = key_down(0x7A); // F11
    let was = KEY_WAS_DOWN.swap(down as u32, Relaxed) != 0;
    // F1 or Pause, F2 or Page Down, F3 or Page Up (the F keys because not every keyboard has the others)
    let now = (key_down(0x70) || key_down(0x13)) as u32 | ((key_down(0x71) || key_down(0x22)) as u32) << 1 | ((key_down(0x72) || key_down(0x21)) as u32) << 2;
    let pressed = now & !TIME_KEYS_DOWN.swap(now, Relaxed);
    let dump_down = key_down(0x79); // F10
    let dump = dump_down && DUMP_KEY_DOWN.swap(dump_down as u32, Relaxed) == 0;
    if !dump_down {
        DUMP_KEY_DOWN.store(0, Relaxed);
    }
    // the keys are sampled above even when the window has them, so nothing fires on the hand-back
    if window_has_keys() {
        return;
    }
    if (!down || was) && pressed == 0 && !dump {
        return;
    }
    let mut pid = 0u32;
    GetWindowThreadProcessId(GetForegroundWindow(), &mut pid);
    if pid != rt::GetCurrentProcessId() {
        return;
    }
    if STEP_ORIGINAL.load(Relaxed) != 0 {
        if pressed & 1 != 0 {
            act_pause("key");
        }
        if pressed & 2 != 0 {
            act_frames("key", 1);
        }
        if pressed & 4 != 0 {
            act_next_speed("key");
        }
    }
    if dump {
        act_dump("key");
    }
    if !down || was {
        return;
    }
    if key_down(0x11) {
        act_next_pass("key"); // Ctrl + F11
    } else if key_down(0x10) {
        act_other_layer("key"); // Shift + F11
    } else {
        act_next_mode("key");
    }
}

// ---- the link ---------------------------------------------------------------------------------------------------------------
unsafe fn link_get(off: usize) -> u32 {
    let l = LINK.load(Relaxed);
    if l == 0 { 0 } else { core::ptr::read_volatile((l + off) as *const u32) }
}

unsafe fn link_set(off: usize, v: u32) {
    let l = LINK.load(Relaxed);
    if l != 0 {
        core::ptr::write_volatile((l + off) as *mut u32, v);
    }
}

unsafe fn link_atomic(off: usize) -> &'static AtomicU32 {
    &*((LINK.load(Relaxed) + off) as *const AtomicU32)
}

/// Make the shared block "Local\DS2PT_View_<pid>" (once per process; it lives as long as the process).
unsafe fn open_link() {
    if LINK.load(Relaxed) != 0 {
        return;
    }
    let mut name = [0u8; 48];
    let head = b"Local\\DS2PT_View_";
    name[..head.len()].copy_from_slice(head);
    let mut digits = [0u8; 10];
    let (mut pid, mut k) = (rt::GetCurrentProcessId(), 0);
    loop {
        digits[k] = b'0' + (pid % 10) as u8;
        pid /= 10;
        k += 1;
        if pid == 0 {
            break;
        }
    }
    let mut at = head.len();
    while k > 0 {
        k -= 1;
        name[at] = digits[k];
        at += 1;
    }
    // INVALID_HANDLE_VALUE = backed by the paging file; PAGE_READWRITE
    let h = rt::CreateFileMappingA(usize::MAX as *mut c_void, core::ptr::null_mut(), 4, 0, LINK_SIZE as u32, name.as_ptr());
    let existed = rt::GetLastError() == 183;
    if h.is_null() {
        Line::new().s("link: CreateFileMapping failed (").dec(rt::GetLastError() as u64).s("): no window link, keys only").write();
        return;
    }
    let v = rt::MapViewOfFile(h, 0xF001F, 0, 0, LINK_SIZE) as usize; // FILE_MAP_ALL_ACCESS
    if v == 0 {
        Line::new().s("link: MapViewOfFile failed (").dec(rt::GetLastError() as u64).s("): no window link, keys only").write();
        return;
    }
    if existed {
        // a block of that name was already there (another copy of this DLL?): start it clean
        core::ptr::write_bytes(v as *mut u8, 0, LINK_SIZE);
    }
    LINK.store(v, Relaxed);
    link_set(L_LAYOUT, LINK_LAYOUT);
    link_set(L_VERSION, VERSION);
    link_set(L_STATUS, STATUS.load(Relaxed));
    link_set(L_PID, rt::GetCurrentProcessId());
    link_set(L_MAGIC, LINK_MAGIC); // last: the window checks it first
    let l = Line::new().s("link: shared block ");
    let mut i = 0;
    let mut l = l;
    while name[i] != 0 {
        l = l.s(core::str::from_utf8_unchecked(&name[i..i + 1]));
        i += 1;
    }
    l.s(if existed { " (it existed: cleared)" } else { "" }).write();
}

fn set_status(s: u32) {
    STATUS.store(s, Relaxed);
    unsafe { link_set(L_STATUS, s) };
}

unsafe fn run_command(id: u32, a: u32, b: u32, c: u32) {
    match id {
        1 => ViewControl(a, b),
        2 => ViewLayer(a),
        3 => ViewParts(a),
        4 => ViewTime(a, b, c),
        5 => {
            if time_ok("window") {
                set_speed(a)
            }
        }
        6 => act_dump("window"),
        7 => act_next_mode("window"),
        8 => act_other_layer("window"),
        9 => act_next_pass("window"),
        10 => act_pause("window"),
        11 => act_frames("window", a),
        12 => act_next_speed("window"),
        13 => ViewLines(a),
        _ => Line::new().s("link: unknown command ").dec(id as u64).s(" (ignored)").write(),
    }
    COMMANDS.fetch_add(1, Relaxed);
}

/// Once a frame (draw pass 0): run the window's commands, then publish the state.
unsafe fn pump() {
    let l = LINK.load(Relaxed);
    if l == 0 {
        return;
    }
    let write = link_atomic(L_CMD_WRITE).load(core::sync::atomic::Ordering::Acquire);
    let mut read = link_atomic(L_CMD_READ).load(Relaxed);
    if write.wrapping_sub(read) > RING_SLOTS {
        Line::new().s("link: command counters out of step (written ").dec(write as u64).s(", done ").dec(read as u64).s("): skipped to the newest").write();
        read = write;
        link_atomic(L_CMD_READ).store(read, core::sync::atomic::Ordering::Release);
    }
    while read != write {
        let slot = l + L_RING + (read % RING_SLOTS) as usize * 16;
        let f = |k: usize| core::ptr::read_volatile((slot + 4 * k) as *const u32);
        let (id, a, b, c) = (f(0), f(1), f(2), f(3));
        run_command(id, a, b, c);
        read = read.wrapping_add(1);
        link_atomic(L_CMD_READ).store(read, core::sync::atomic::Ordering::Release);
    }
    window_has_keys(); // keeps the key owner current (and logged) even when the keys are not being read
    publish_state();
}

unsafe fn publish_state() {
    let base = EXE_BASE.load(Relaxed);
    let gmi = if base != 0 { rt::rd_ptr(base + GMI_RVA) } else { None };
    let player = gmi.and_then(|g| rt::rd_ptr(g + 0xD0));
    let frame = gmi.and_then(|g| rt::rd::<u32>(g + 0x104)).unwrap_or(0);
    let hp = player.and_then(|p| rt::rd::<i32>(p + 0x168)).unwrap_or(0);
    let iframes = player.and_then(|p| rt::rd_ptr(p + 0xB8)).and_then(|f| rt::rd::<i32>(f + 0x5F0)).unwrap_or(0);
    let v = [
        (STATE_MODE, MODE.load(Relaxed)),
        (STATE_LAYER, LAYER.load(Relaxed)),
        (STATE_PARTS, PARTS.load(Relaxed)),
        (STATE_PASS, draw_pass() as u32),
        (STATE_PAUSED, PAUSED.load(Relaxed)),
        (STATE_HOLD, HOLD.load(Relaxed)),
        (STATE_SPEED, SPEED.load(Relaxed)),
        (STATE_ADVANCE, ADVANCE.load(Relaxed)),
        (STATE_TIME_OK, (STEP_ORIGINAL.load(Relaxed) != 0) as u32),
        (STATE_SCENE_HOOK, (SCENE_CALLS.load(Relaxed) != 0) as u32),
        (STATE_KEYS, KEYS_OWNER.load(Relaxed)),
        (STATE_DRAWS, DRAWN.load(Relaxed)),
        (STATE_NORMAL, LAST_NORMAL.load(Relaxed)),
        (STATE_PHANTOM, LAST_PHANTOM.load(Relaxed)),
        (STATE_CHARACTERS, LAST_CHARACTERS.load(Relaxed)),
        (STATE_BODIES, LAST_BODIES.load(Relaxed)),
        (STATE_FRAME, frame),
        (STATE_HELD, HELD.load(Relaxed)),
        (STATE_DUMPS, DUMPS.load(Relaxed)),
        (STATE_PLAYER_HP, hp as u32),
        (STATE_IFRAMES, iframes as u32),
        (STATE_CALLS, CALLS.load(Relaxed)),
        (STATE_COMMANDS, COMMANDS.load(Relaxed)),
        (STATE_LINES, LINES.load(Relaxed)),
        (STATE_HEAP_KB, HEAP_KB.load(Relaxed)),
        (STATE_HEAP_USED_KB, HEAP_USED_KB.load(Relaxed)),
        (STATE_OURS_KB, OURS_KB.load(Relaxed)),
        (STATE_THINNED, THINNED.load(Relaxed)),
        (STATE_LEFT_OUT, LEFT_OUT.load(Relaxed)),
        (STATE_SHORT, SHORT.load(Relaxed)),
        (STATE_FAILED, FAILED.load(Relaxed)),
        (label::STATE_LABEL, label::STATUS.load(Relaxed)),
        (label::STATE_LABEL_FRAMES, label::FRAMES.load(Relaxed)),
        (label::STATE_LABEL_KB, label::KB.load(Relaxed)),
        (label::STATE_LABEL_STYLE, label::STYLE_USED.load(Relaxed)),
    ];
    for (off, val) in v {
        link_set(off, val);
    }
    link_set(STATE_SEQ, link_get(STATE_SEQ).wrapping_add(1));
}

// ---- small vector maths ------------------------------------------------------------------------------------------------
fn add(a: V3, b: V3) -> V3 {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}
fn sub(a: V3, b: V3) -> V3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn mul(a: V3, s: f32) -> V3 {
    [a[0] * s, a[1] * s, a[2] * s]
}
fn dot(a: V3, b: V3) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn cross(a: V3, b: V3) -> V3 {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}
/// False for NaN, infinity and anything too far away to be a real position.
fn sane(v: V3) -> bool {
    v.iter().all(|c| *c > -1.0e6 && *c < 1.0e6)
}
/// Rotate v by the quaternion (x, y, z, w).
fn rotate(q: [f32; 4], v: V3) -> V3 {
    let u = [q[0], q[1], q[2]];
    let t = mul(cross(u, v), 2.0);
    add(add(v, mul(t, q[3])), cross(u, t))
}
fn world(f: &Frame, p: V3) -> V3 {
    add(f.pos, add(add(mul(f.x, p[0]), mul(f.y, p[1])), mul(f.z, p[2])))
}

// ---- reading the game ----------------------------------------------------------------------------------------------------
/// A character's position: [[CharacterCtrl + F8] + F0] + 20 (the arena trainer's chain for the player, live-proven).
unsafe fn character_position(chr: usize) -> Option<V3> {
    let a = rt::rd_ptr(chr + 0xF8)?;
    let p = rt::rd_ptr(a + 0xF0)?;
    let v = rt::rd_f32x3(p + 0x20)?;
    if v.iter().all(|c| *c > -100000.0 && *c < 100000.0) { Some(v) } else { None }
}

unsafe fn player_position(base: usize) -> Option<V3> {
    character_position(rt::rd_ptr(rt::rd_ptr(base + GMI_RVA)? + 0xD0)?)
}

/// A Havok body's own place: rotation columns at +170 / +180 / +190, position at +1A0 (four floats each).
unsafe fn body_frame(body: usize) -> Option<Frame> {
    let m: [f32; 16] = rt::rd(body + 0x170)?;
    let f = Frame { x: [m[0], m[1], m[2]], y: [m[4], m[5], m[6]], z: [m[8], m[9], m[10]], pos: [m[12], m[13], m[14]] };
    if sane(f.pos) && sane(f.x) && sane(f.y) && sane(f.z) { Some(f) } else { None }
}

/// A body's shape in the body's own space: (type byte, radius, a, b). `whose` is only for the log.
unsafe fn read_shape(body: usize, whose: &str) -> Option<(u8, f32, V3, V3)> {
    let raw: RawShape = rt::rd(rt::rd_ptr(body + 0x20)?)?;
    if !(raw.r > 0.0 && raw.r < 200.0) && raw.kind != 3 {
        return None;
    }
    let (a, b) = ([raw.a[0], raw.a[1], raw.a[2]], [raw.b[0], raw.b[1], raw.b[2]]);
    if raw.kind < 32 && SEEN_KINDS.fetch_or(1 << raw.kind, Relaxed) & (1 << raw.kind) == 0 {
        Line::new().s("shape type ").dec(raw.kind as u64).s(" first seen on a ").s(whose).s(", radius ").f2(raw.r).write();
    }
    match raw.kind {
        4 if sane(a) && sane(b) => Some((4, raw.r, a, b)),
        3 if sane(a) && a.iter().all(|c| *c > 0.0 && *c < 200.0) => Some((3, raw.r, a, [0.0; 3])),
        3 | 4 => None,
        k => Some((k, raw.r, [0.0; 3], [0.0; 3])),
    }
}

unsafe fn push(buf: *mut Shape, cap: usize, n: &mut usize, s: Shape) {
    if *n < cap {
        buf.add(*n).write(s);
        *n += 1;
    }
}

struct Stats {
    rigid: u32,
    phantom: u32,
    odd_shape: u32,
    first_id: u32,
    characters: u32,
    listed: u32,
    odd_class: u32,
    far: u32,
    hit_bodies: u32,
    ragdoll_bodies: u32,
    dead: u32,
    out_of_world: u32,
    ragdoll_out_of_world: u32,
}

impl Stats {
    fn new() -> Stats {
        Stats { rigid: 0, phantom: 0, odd_shape: 0, first_id: 0, characters: 0, listed: 0, odd_class: 0, far: 0, hit_bodies: 0, ragdoll_bodies: 0, dead: 0, out_of_world: 0, ragdoll_out_of_world: 0 }
    }
}

/// Every live attack hitbox into HIT. None = the list could not be read.
unsafe fn collect_hitboxes(base: usize, gmi: usize, layer: u32, st: &mut Stats) -> Option<usize> {
    let dm = rt::rd_ptr(gmi + 0x10)?;
    let (beg, end) = (rt::rd_usize(dm + 0x10)?, rt::rd_usize(dm + 0x18)?);
    if beg == 0 || end <= beg {
        return if beg == end { Some(0) } else { None }; // an empty list is fine
    }
    let count = (end - beg) / RECORD;
    if (end - beg) % RECORD != 0 || count > MAX_RECORDS {
        return None;
    }
    let out = addr_of_mut!(HIT) as *mut Shape;
    let mut n = 0usize;
    let mut i = 0;
    while i < count {
        let rec = beg + i * RECORD;
        i += 1;
        let bullet = match rt::rd_ptr(rec + 8) {
            Some(b) => b,
            None => continue,
        };
        let vt = match rt::rd_usize(bullet) {
            Some(v) => v,
            None => continue,
        };
        let rigid = vt == base + VT_BULLET_RIGID;
        let body = if rigid {
            rt::rd_ptr(bullet + 0x108).or(rt::rd_ptr(bullet + 0x110))
        } else if vt == base + VT_BULLET_PHANTOM {
            rt::rd_ptr(bullet + 0xF0)
        } else {
            continue;
        };
        let body = match body {
            Some(b) => b,
            None => continue,
        };
        // drawn layer, and phantoms always: the bullet's target. Contact layer: a normal hitbox's Havok body,
        // which is still at last frame's target (live 6 Nov). Both are kept for the dump.
        let target = match (rt::rd::<V3>(bullet + 0x20), rt::rd::<[f32; 4]>(bullet + 0x30)) {
            (Some(pos), Some(q)) => {
                let norm = q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3];
                if sane(pos) && norm > 0.9 && norm < 1.1 {
                    Some(Frame { x: rotate(q, [1.0, 0.0, 0.0]), y: rotate(q, [0.0, 1.0, 0.0]), z: rotate(q, [0.0, 0.0, 1.0]), pos })
                } else {
                    None
                }
            }
            _ => None,
        };
        let contact = if rigid { body_frame(body) } else { target };
        let at = if layer == LAYER_CONTACT { contact } else { target };
        let (at, (kind, r, a, b)) = match (at, read_shape(body, "hitbox")) {
            (Some(f), Some(s)) => (f, s),
            _ => continue,
        };
        let have = contact.is_some() as u8 | (target.is_some() as u8) << 1;
        let (contact, drawn) = (contact.unwrap_or(at), target.unwrap_or(at));
        let (tag, filter) = (rt::rd::<u32>(rec + 0x1C).unwrap_or(0), rt::rd::<u32>(body + 0x4C).unwrap_or(0));
        if rigid { st.rigid += 1 } else { st.phantom += 1 }
        if st.first_id == 0 {
            st.first_id = rt::rd::<u32>(rec + 0x1C).unwrap_or(0);
        }
        let known = kind == 0 || kind == 3 || kind == 4;
        if !known {
            st.odd_shape += 1;
        }
        let col = if !known { MAGENTA } else if rigid { RED } else { YELLOW };
        push(out, MAX_HIT, &mut n, Shape { kind, r, a, b, at, col, contact, drawn, have, phantom: !rigid, tag, owner: i - 1, filter });
    }
    Some(n)
}

/// A character's hit model: the CharacterRigidBody its action controller points at ([CharacterCtrl + E0] + 1B8 for
/// EnemyActionCtrl, + 1F8 for PlayerActionCtrl; read from the running game 11 Nov), accepted only if it is of that
/// class and names this character as its owner.
unsafe fn hit_model(base: usize, chr: usize) -> Option<usize> {
    let action = rt::rd_ptr(chr + 0xE0)?;
    for off in ACTION_OFFSETS {
        if let Some(h) = rt::rd_ptr(action + off) {
            if let Some(head) = rt::rd::<[usize; 2]>(h) {
                if head[0] == base + VT_HIT_MODEL && head[1] == chr {
                    return Some(h);
                }
            }
        }
    }
    None
}

/// A hit model's body pointers (0 where a slot is empty): 11 slots of 0x80 bytes from +60 with the Havok body at slot
/// +20, or, when byte +5E0 is set, a pointer array at +5E8 +60 / +68. Returns how many were filled in.
unsafe fn hit_model_bodies(h: usize, bodies: &mut [usize; 64]) -> usize {
    let mut count = 0usize;
    if rt::rd::<u8>(h + 0x5E0).unwrap_or(0) == 0 {
        while count < 11 {
            bodies[count] = rt::rd_ptr(h + 0x80 + count * 0x80).unwrap_or(0);
            count += 1;
        }
    } else if let (Some(beg), Some(end)) = (rt::rd_usize(h + 0x5E8 + 0x60), rt::rd_usize(h + 0x5E8 + 0x68)) {
        if beg != 0 && end > beg && (end - beg) % 8 == 0 && (end - beg) / 8 <= 64 {
            while count < (end - beg) / 8 {
                bodies[count] = rt::rd_ptr(beg + 8 * count).unwrap_or(0);
                count += 1;
            }
        }
    }
    count
}

/// One Havok body into HURT; its world position, or None if it could not be read.
unsafe fn push_body(body: usize, col: [f32; 4], whose: &str, chr: usize, part: u32, n: &mut usize) -> Option<V3> {
    let (at, (kind, r, a, b)) = match (body_frame(body), read_shape(body, whose)) {
        (Some(f), Some(s)) => (f, s),
        _ => return None,
    };
    let col = if kind == 0 || kind == 3 || kind == 4 { col } else { MAGENTA };
    let filter = rt::rd::<u32>(body + 0x4C).unwrap_or(0);
    push(addr_of_mut!(HURT) as *mut Shape, MAX_HURT, n, Shape { kind, r, a, b, at, col, contact: at, drawn: at, have: 3, phantom: false, tag: part, owner: chr, filter });
    Some(at.pos)
}

/// One character's hurtboxes into HURT: the hit model (11 bodies on collision layer 3; every character has one) and
/// the ragdoll (the player and human-shaped NPCs only). `centre` = skip the character if it is far from there.
unsafe fn collect_character(base: usize, chr: usize, hit_col: [f32; 4], ragdoll_col: [f32; 4], centre: Option<V3>, n: &mut usize, st: &mut Stats) {
    let start = *n;
    let parts = PARTS.load(Relaxed);
    // a dead character keeps its hit model object, frozen where it died (seen live 11 Nov): leave it out
    if let Some(hp) = rt::rd::<i32>(chr + 0x168) {
        if hp <= 0 {
            st.dead += 1;
            return;
        }
    }
    let mut placed = false; // the first body tells us where the character is
    let mut far = false;
    let (mut hit_mine, mut ragdoll_mine) = (0u32, 0u32);
    let see = |pos: Option<V3>, placed: &mut bool, far: &mut bool| {
        if let (Some(p), Some(c), false) = (pos, centre, *placed) {
            let d = sub(p, c);
            *far = dot(d, d) > NEAR * NEAR;
        }
        if pos.is_some() {
            *placed = true;
        }
    };
    if parts & 1 != 0 {
        if let Some(h) = hit_model(base, chr) {
            let mut bodies = [0usize; 64];
            let count = hit_model_bodies(h, &mut bodies);
            let mut i = 0;
            while i < count && !far {
                let body = bodies[i];
                i += 1;
                // an hkpRigidBody (vtable +00) that is in a physics world (+10): one taken out of the world can't be hit
                match rt::rd::<[usize; 3]>(body) {
                    Some(head) if body != 0 && head[0] == base + VT_HK_RIGID_BODY => {
                        if head[2] == 0 {
                            st.out_of_world += 1;
                            continue;
                        }
                    }
                    _ => continue,
                }
                let before = *n;
                see(push_body(body, hit_col, "hit model", chr, (i - 1) as u32, n), &mut placed, &mut far);
                hit_mine += (*n - before) as u32;
            }
        }
    }
    if parts & 2 != 0 && !far {
        let ragdoll = rt::rd_ptr(chr + 0x100).and_then(|physics| rt::rd_ptr(physics + 0x458));
        if let Some((bodies, count)) = ragdoll.and_then(|r| Some((rt::rd_ptr(r + 0x10)?, rt::rd::<i32>(r + 0x18)?))) {
            if count > 0 && count <= 64 {
                let mut i = 0;
                while i < count as usize && !far {
                    let body = rt::rd_ptr(bodies + 8 * i);
                    i += 1;
                    if let Some(body) = body {
                        // not filtered, only counted: whether ragdoll bodies sit in a world bears on which model takes hits
                        if rt::rd_usize(body + 0x10) == Some(0) {
                            st.ragdoll_out_of_world += 1;
                        }
                        let before = *n;
                        see(push_body(body, ragdoll_col, "ragdoll", chr, 100 + (i - 1) as u32, n), &mut placed, &mut far);
                        ragdoll_mine += (*n - before) as u32;
                    }
                }
            }
        }
    }
    if far {
        *n = start; // take this character's bodies out again
        st.far += 1;
    } else if *n > start {
        st.characters += 1;
        st.hit_bodies += hit_mine;
        st.ragdoll_bodies += ragdoll_mine;
    }
}

/// A class in the character list that is neither CharacterCtrl nor PlayerCtrl: log it once (four at most).
unsafe fn note_odd_class(rva: usize) {
    for slot in ODD_CLASSES.iter() {
        let have = slot.load(Relaxed);
        if have == rva {
            return;
        }
        if have == 0 {
            slot.store(rva, Relaxed);
            Line::new().s("character list: an entry of another class, vtable exe+").hex(rva as u64).s(" (not drawn)").write();
            return;
        }
    }
}

/// The player's hurtboxes, and with `all` everyone near them from the game's character list. Returns the shape count.
unsafe fn collect_hurtboxes(base: usize, gmi: usize, all: bool, st: &mut Stats) -> usize {
    let mut n = 0usize;
    let player = rt::rd_ptr(gmi + 0xD0);
    let mut centre = None;
    if let Some(p) = player {
        // the roll's i-frame counter: not 0 = protected this frame
        let iframes = rt::rd_ptr(p + 0xB8).and_then(|flags| rt::rd::<i32>(flags + 0x5F0)).unwrap_or(0);
        let safe = iframes > 0 && iframes < 100000;
        let hit = if safe { WHITE } else if counter_open(p) { ORANGE } else { CYAN };
        collect_character(base, p, hit, if safe { WHITE } else { BLUE }, None, &mut n, st);
        centre = character_position(p);
    }
    if !all {
        return n;
    }
    let list = rt::rd_ptr(gmi + 0x18).and_then(|cm| Some((rt::rd_usize(cm + 0x10)?, rt::rd_usize(cm + 0x18)?)));
    let (beg, end) = match list {
        Some((b, e)) if b != 0 && e > b && (e - b) % 8 == 0 && (e - b) / 8 <= MAX_CHARACTERS => (b, e),
        _ => return n,
    };
    let mut at = beg;
    while at < end {
        let chr = rt::rd_ptr(at);
        at += 8;
        let chr = match chr {
            Some(c) if Some(c) != player => c,
            _ => continue,
        };
        let vt = match rt::rd_usize(chr) {
            Some(v) => v,
            None => continue,
        };
        if vt != base + VT_CHARACTER && vt != base + VT_PLAYER {
            st.odd_class += 1;
            note_odd_class(vt.wrapping_sub(base));
            continue;
        }
        st.listed += 1;
        collect_character(base, chr, if counter_open(chr) { ORANGE } else { LIME }, BLUE, centre, &mut n, st);
    }
    n
}

// ---- building the lines ------------------------------------------------------------------------------------------------
unsafe fn one_line(a: V3, b: V3, col: [f32; 4]) {
    let n = VERT_COUNT;
    if n + 2 <= VERT_CAP {
        let v = addr_of_mut!(VERTS) as *mut Vertex;
        // w = 0, as DebugManager's line drawer leaves it
        v.add(n).write(Vertex { pos: [a[0], a[1], a[2], 0.0], col });
        v.add(n + 1).write(Vertex { pos: [b[0], b[1], b[2], 0.0], col });
        VERT_COUNT = n + 2;
    }
}

/// One line, plus its offset copies when the shape is drawn thick (LINE_STEPS steps of LINE_STEP, four copies each).
unsafe fn line(a: V3, b: V3, col: [f32; 4]) {
    one_line(a, b, col);
    if LINE_STEPS == 0 {
        return;
    }
    let d = sub(b, a);
    let len2 = dot(d, d);
    if !(len2 > 1.0e-12) {
        return;
    }
    let d = mul(d, 1.0 / rt::sqrt(len2));
    let helper: V3 = if d[1] > 0.9 || d[1] < -0.9 { [1.0, 0.0, 0.0] } else { [0.0, 1.0, 0.0] };
    let u = cross(d, helper);
    let u = mul(u, 1.0 / rt::sqrt(dot(u, u)));
    let v = cross(d, u);
    let mut k = 1;
    while k <= LINE_STEPS {
        let s = LINE_STEP * k as f32;
        for off in [mul(u, s), mul(u, -s), mul(v, s), mul(v, -s)] {
            one_line(add(a, off), add(b, off), col);
        }
        k += 1;
    }
}

/// How many times each line of a shape is drawn at the chosen thickness.
fn line_copies(steps: usize) -> usize {
    1 + 4 * steps
}

/// Line thickness without the keyboard: 1 thin (as before 0.10), 2 medium, 3 thick; 0 = the next one.
#[no_mangle]
pub unsafe extern "system" fn ViewLines(n: u32) {
    let now = LINES.load(Relaxed);
    let n = if n == 0 { now % 3 + 1 } else if n > 3 { 3 } else { n };
    LINES.store(n, Relaxed);
    Line::new().s("control: lines ").s(match n { 1 => "thin", 2 => "medium", _ => "thick" }).write();
}

/// `segments` sixteenths of a circle around c, starting at +u and turning towards +v (both unit length).
unsafe fn arc(c: V3, u: V3, v: V3, r: f32, segments: usize, col: [f32; 4]) {
    let mut k = 0;
    while k < segments {
        let p = add(c, add(mul(u, r * COS[k]), mul(v, r * SIN[k])));
        let q = add(c, add(mul(u, r * COS[k + 1]), mul(v, r * SIN[k + 1])));
        line(p, q, col);
        k += 1;
    }
}

unsafe fn sphere(c: V3, r: f32, col: [f32; 4]) {
    let (x, y, z) = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]);
    arc(c, x, y, r, 16, col);
    arc(c, x, z, r, 16, col);
    arc(c, y, z, r, 16, col);
}

/// 12 edges of a box: corner(i) gives corner i, bit 0 = +x, bit 1 = +y, bit 2 = +z.
unsafe fn box_edges(corner: impl Fn(usize) -> V3, col: [f32; 4]) {
    const EDGES: [(usize, usize); 12] = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)];
    for (a, b) in EDGES {
        line(corner(a), corner(b), col);
    }
}

fn signed(i: usize, half: V3) -> V3 {
    [
        if i & 1 != 0 { half[0] } else { -half[0] },
        if i & 2 != 0 { half[1] } else { -half[1] },
        if i & 4 != 0 { half[2] } else { -half[2] },
    ]
}

/// Add one shape's wireframe to VERTS (at most SHAPE_VERTS vertices).
unsafe fn build(s: &Shape) {
    match s.kind {
        0 => sphere(s.at.pos, s.r, s.col),
        3 => box_edges(|i| world(&s.at, signed(i, s.a)), s.col),
        4 => {
            let (a, b) = (world(&s.at, s.a), world(&s.at, s.b));
            let d = sub(b, a);
            let len = rt::sqrt(dot(d, d));
            if !(len > 1.0e-4) {
                return sphere(a, s.r, s.col);
            }
            let d = mul(d, 1.0 / len);
            // two unit vectors square to the axis
            let helper: V3 = if d[1] > 0.99 || d[1] < -0.99 { [1.0, 0.0, 0.0] } else { [0.0, 1.0, 0.0] };
            let u = cross(d, helper);
            let u = mul(u, 1.0 / rt::sqrt(dot(u, u)));
            let v = cross(d, u);
            arc(a, u, v, s.r, 16, s.col);
            arc(b, u, v, s.r, 16, s.col);
            let mut k = 0;
            while k < 16 {
                let off = add(mul(u, s.r * COS[k]), mul(v, s.r * SIN[k]));
                line(add(a, off), add(b, off), s.col);
                k += 4;
            }
            let back = mul(d, -1.0);
            arc(b, u, d, s.r, 8, s.col);
            arc(b, v, d, s.r, 8, s.col);
            arc(a, u, back, s.r, 8, s.col);
            arc(a, v, back, s.r, 8, s.col);
        }
        _ => {
            let (c, h) = (s.at.pos, 0.15);
            line(sub(c, [h, 0.0, 0.0]), add(c, [h, 0.0, 0.0]), s.col);
            line(sub(c, [0.0, h, 0.0]), add(c, [0.0, h, 0.0]), s.col);
            line(sub(c, [0.0, 0.0, h]), add(c, [0.0, 0.0, h]), s.col);
        }
    }
}

// ---- the shape dump (F10, command 6, ViewDump) -------------------------------------------------------------------------------
fn clamp01(v: f32) -> f32 {
    if v < 0.0 { 0.0 } else if v > 1.0 { 1.0 } else { v }
}

/// Closest distance between the segments p1-q1 and p2-q2 (Ericson, Real-Time Collision Detection, 5.1.9).
fn seg_dist(p1: V3, q1: V3, p2: V3, q2: V3) -> f32 {
    let (d1, d2, r) = (sub(q1, p1), sub(q2, p2), sub(p1, p2));
    let (a, e, f) = (dot(d1, d1), dot(d2, d2), dot(d2, r));
    const EPS: f32 = 1.0e-8;
    let (s, t);
    if a <= EPS && e <= EPS {
        return rt::sqrt(dot(r, r));
    }
    if a <= EPS {
        s = 0.0;
        t = clamp01(f / e);
    } else {
        let c = dot(d1, r);
        if e <= EPS {
            t = 0.0;
            s = clamp01(-c / a);
        } else {
            let b = dot(d1, d2);
            let denom = a * e - b * b;
            let s0 = if denom > EPS { clamp01((b * f - c * e) / denom) } else { 0.0 };
            let t0 = (b * s0 + f) / e;
            if t0 < 0.0 {
                t = 0.0;
                s = clamp01(-c / a);
            } else if t0 > 1.0 {
                t = 1.0;
                s = clamp01((b - c) / a);
            } else {
                t = t0;
                s = s0;
            }
        }
    }
    let d = sub(add(p1, mul(d1, s)), add(p2, mul(d2, t)));
    rt::sqrt(dot(d, d))
}

/// A sphere or capsule as a segment and radius in the world (a sphere is a segment of no length); None for others.
fn as_segment(s: &Shape, f: &Frame) -> Option<(V3, V3, f32)> {
    match s.kind {
        0 => Some((f.pos, f.pos, s.r)),
        4 => Some((world(f, s.a), world(f, s.b), s.r)),
        _ => None,
    }
}

fn shape_text(l: Line, s: &Shape, f: &Frame) -> Line {
    match s.kind {
        0 => l.s("sphere r ").f3(s.r).s(" at ").v3(f.pos),
        4 => l.s("capsule r ").f3(s.r).s(" a ").v3(world(f, s.a)).s(" b ").v3(world(f, s.b)),
        3 => l.s("box half ").v3(s.a).s(" at ").v3(f.pos),
        k => l.s("shape type ").dec(k as u64).s(" at ").v3(f.pos),
    }
}

/// Every hitbox (both places), every nearby character's hit model, and each hitbox's gap to each character's nearest
/// part, written to the log. Uses the same readers as the drawing, so it lists what the view draws.
unsafe fn write_dump(base: usize) {
    let number = DUMPS.fetch_add(1, Relaxed) as u64 + 1;
    let gmi = match rt::rd_ptr(base + GMI_RVA) {
        Some(g) => g,
        None => return Line::new().s("==== shape dump ").dec(number).s(": no game manager (title screen or loading), nothing to list").write(),
    };
    let mut st = Stats::new();
    let n_hit = collect_hitboxes(base, gmi, LAYER.load(Relaxed), &mut st).unwrap_or(0);
    let n_hurt = collect_hurtboxes(base, gmi, true, &mut st);
    let frame = rt::rd::<u32>(gmi + 0x104).unwrap_or(0);
    // the game step count tells dumps of one paused frame apart from dumps a frame (or more) apart (0.11.1, for P1)
    let l = Line::new().s("==== shape dump ").dec(number).s(": display frame ").dec(frame as u64);
    let l = if STEP_ORIGINAL.load(Relaxed) != 0 { l.s(", game step ").dec(STEPS.load(Relaxed) as u64) } else { l.s(", game step unknown") };
    l.s(", time ")
        .s(if PAUSED.load(Relaxed) != 0 { "PAUSED" } else { "running" }).s(", speed ").dec(SPEED.load(Relaxed) as u64).s(" %; ")
        .dec(n_hit as u64).s(" hitboxes, ").dec(st.characters as u64).s(" characters within 50 m, ").dec(n_hurt as u64).s(" bodies").write();
    Line::new().s("contact = where the physics has it this frame; drawn = a normal hitbox's target (the weapon on screen); gap = surface to surface, below 0 = overlapping").write();
    let hits = addr_of!(HIT) as *const Shape;
    let hurt = addr_of!(HURT) as *const Shape;
    let mut i = 0;
    while i < n_hit {
        let s = &*hits.add(i);
        i += 1;
        Line::new().s("hitbox H").dec(i as u64).s(": damage id ").dec(s.tag as u64).s(if s.phantom { ", phantom" } else { ", normal" })
            .s(", layer ").dec((s.filter & 0x3F) as u64).s(" group ").dec((s.filter >> 16) as u64).s(", record ").dec(s.owner as u64).write();
        shape_text(Line::new().s(if s.have & 1 != 0 { "  contact " } else { "  contact (unreadable, drawn shown) " }), s, &s.contact).write();
        if !s.phantom {
            shape_text(Line::new().s(if s.have & 2 != 0 { "  drawn   " } else { "  drawn (unreadable, contact shown) " }), s, &s.drawn).write();
        }
    }
    let player = rt::rd_ptr(gmi + 0xD0).unwrap_or(0);
    let (mut owner, mut k) = (0usize, 0u64);
    let mut j = 0;
    while j < n_hurt {
        let s = &*hurt.add(j);
        j += 1;
        if s.owner != owner {
            owner = s.owner;
            k += 1;
            let i32_at = |off: usize| rt::rd::<i32>(owner + off).unwrap_or(0) as i64;
            let mut l = Line::new().s("character C").dec(k).s(": ");
            l = if owner == player { l.s("the player") } else { l.s("param ").int(i32_at(0x28)) };
            l = l.s(if counter_open(owner) { " (counter window open)" } else { "" });
            l = l.s(" at ").hex(owner as u64).s(", HP ").int(i32_at(0x168)).s(" / ").int(i32_at(0x170)).s(" (min ").int(i32_at(0x16C)).s(")");
            if owner == player {
                let iframes = rt::rd_ptr(owner + 0xB8).and_then(|f| rt::rd::<i32>(f + 0x5F0)).unwrap_or(0);
                l = l.s(", roll i-frame counter ").int(iframes as i64);
            }
            l.write();
        }
        let l = Line::new().s("  C").dec(k).s(if s.tag >= 100 { " ragdoll " } else { " part " }).dec((if s.tag >= 100 { s.tag - 100 } else { s.tag }) as u64)
            .s(": layer ").dec((s.filter & 0x3F) as u64).s(" group ").dec((s.filter >> 16) as u64).s(", ");
        shape_text(l, s, &s.at).write();
    }
    if n_hit > 0 && n_hurt > 0 {
        Line::new().s("gaps from each hitbox (contact place) to each character's nearest hit-model part, within 2 m:").write();
    }
    let mut i = 0;
    while i < n_hit && n_hurt > 0 {
        let h = &*hits.add(i);
        i += 1;
        let mut l = Line::new().s("  H").dec(i as u64).s(" (").dec(h.tag as u64).s("):");
        let (p1, q1, r1) = match as_segment(h, &h.contact) {
            Some(x) => x,
            None => {
                l.s(" not measured (not a sphere or capsule)").write();
                continue;
            }
        };
        let (mut j, mut k, mut listed) = (0usize, 0u64, 0);
        while j < n_hurt {
            let o = (*hurt.add(j)).owner;
            k += 1;
            let (mut best, mut part) = (f32::MAX, 0u32);
            while j < n_hurt && (*hurt.add(j)).owner == o {
                let b = &*hurt.add(j);
                j += 1;
                if b.tag >= 100 {
                    continue; // ragdoll: attacks pass through it
                }
                if let Some((p2, q2, r2)) = as_segment(b, &b.at) {
                    let gap = seg_dist(p1, q1, p2, q2) - r1 - r2;
                    if gap < best {
                        best = gap;
                        part = b.tag;
                    }
                }
            }
            if best < 2.0 && listed < 6 {
                l = l.s(" C").dec(k).s(" part ").dec(part as u64).s(" ").f3(best).s(" m").s(if best <= 0.0 { " TOUCH;" } else { ";" });
                listed += 1;
            }
        }
        if listed == 0 {
            l = l.s(" nobody within 2 m");
        }
        l.write();
    }
    Line::new().s("==== end of shape dump ").dec(number).write();
}

// ---- the game's draw memory ------------------------------------------------------------------------------------------
/// (capacity, in use) of the heap a context records into: the context's own holder for a DrawDeferredContext,
/// KatanaMainApp's otherwise (the same one in 1.0.3.0). None if anything on the way is not what we expect.
unsafe fn draw_heap(base: usize, ctx: usize) -> Option<(usize, usize)> {
    let holder = if ctx != 0 && rt::rd_usize(ctx) == Some(base + VT_DEFERRED) {
        rt::rd_ptr(ctx + CTX_HEAP_HOLDER)?
    } else {
        rt::rd_ptr(rt::rd_ptr(base + DRAW_GLOBAL_RVA)? + APP_HEAP_HOLDER)?
    };
    let allocator = rt::rd_ptr(holder)?;
    if rt::rd_usize(allocator)? != base + VT_DRAW_HEAP {
        return None;
    }
    let heap = rt::rd_ptr(allocator + 8)?;
    let cap = rt::rd_usize(heap + HEAP_CAPACITY)?;
    let used = rt::rd_usize(heap + HEAP_USED)?;
    if cap == 0 || cap > 1 << 30 || used > cap {
        return None;
    }
    Some((cap, used))
}

/// A few log lines about the draw memory, not one a frame.
fn heap_note() -> bool {
    HEAP_NOTES.fetch_add(1, Relaxed) < 12
}

/// What exe+B47000 does (copy the vertices into the context's memory, then record "draw these"), with the two checks
/// it lacks: no record is made unless the copy succeeded, and nothing is written if the record could not be made.
/// False = the game's memory said no (the vertex copy, if made, is freed with the frame's other recordings).
unsafe fn deferred_draw(base: usize, ctx: usize, count: usize) -> bool {
    type VertexAlloc = unsafe extern "system" fn(usize, usize, u32) -> usize;
    type RecordAlloc = unsafe extern "system" fn(usize, u32, usize, u32, usize) -> usize;
    let stride = core::mem::size_of::<Vertex>();
    let bytes = count * stride;
    let valloc: VertexAlloc = core::mem::transmute(base + VERTEX_ALLOC_RVA);
    let mem = valloc(ctx + 0x2C0, bytes, 0x10);
    if mem == 0 {
        return false;
    }
    let ralloc: RecordAlloc = core::mem::transmute(base + RECORD_ALLOC_RVA);
    let rec = ralloc(ctx + CTX_HEAP_HOLDER, 0x1F, 0, 0x10, 8);
    if rec == 0 {
        return false;
    }
    core::ptr::copy_nonoverlapping(addr_of!(VERTS) as *const u8, mem as *mut u8, bytes);
    (rec as *mut u16).write_unaligned(count as u16);
    ((rec + 2) as *mut u8).write(1); // line list
    ((rec + 3) as *mut u8).write(stride as u8);
    ((rec + 8) as *mut usize).write_unaligned(mem);
    for off in [0x640usize, 0x648, 0x628] {
        ((ctx + off) as *mut usize).write_unaligned(0); // as exe+B47000 does after every draw
    }
    true
}

/// The last drawn frame's figures, for the window (state +26C to +274).
fn frame_stats(drawn_bytes: usize, thinned: u32, left_out: u32) {
    OURS_KB.store(((drawn_bytes + 1023) >> 10) as u32, Relaxed);
    THINNED.store(thinned, Relaxed);
    LEFT_OUT.store(left_out, Relaxed);
}

/// Called before the frame's first shape: how many vertices this frame may take. A fixed share (0.11.2): the heap's
/// figures are read for the window only (its "in use" reads full every frame in normal play, see above).
unsafe fn frame_allowance(base: usize, ctx: usize) -> usize {
    let bytes = match draw_heap(base, ctx) {
        Some((cap, used)) => {
            HEAP_MISSING.store(0, Relaxed);
            HEAP_KB.store((cap >> 10) as u32, Relaxed);
            HEAP_USED_KB.store((used >> 10) as u32, Relaxed);
            FRAME_BYTES_MAX
        }
        None => {
            HEAP_KB.store(0, Relaxed);
            HEAP_USED_KB.store(0, Relaxed);
            if HEAP_MISSING.swap(1, Relaxed) == 0 && heap_note() {
                Line::new().s("draw memory: the DrawCmdBuffer heap could not be read; taking at most ").dec((FRAME_BYTES_UNKNOWN >> 10) as u64).s(" KB a frame").write();
            }
            FRAME_BYTES_UNKNOWN
        }
    };
    bytes / core::mem::size_of::<Vertex>()
}

// ---- drawing -------------------------------------------------------------------------------------------------------------
/// Hand the buffered vertices to the game. On DrawDeferredContext the copy is checked: if the game's draw memory
/// refuses it, nothing is recorded and the rest of our frame is left out.
unsafe fn flush(ctx: usize, draw: ContextDraw) {
    if VERT_COUNT == 0 {
        return;
    }
    let count = VERT_COUNT;
    VERT_COUNT = 0;
    if FRAME_STOP {
        return;
    }
    let base = EXE_BASE.load(Relaxed);
    let vt = rt::rd_usize(ctx).unwrap_or(0);
    let ours = DEFERRED_OK.load(Relaxed) != 0 && vt == base + VT_DEFERRED && rt::rd_usize(vt + VT_DRAW) == Some(base + DEFERRED_DRAW_RVA);
    if ours {
        if !deferred_draw(base, ctx, count) {
            FRAME_STOP = true;
            SHORT.fetch_add(1, Relaxed);
            if FAILED.fetch_add(1, Relaxed) < 12 {
                Line::new().s("draw memory: the game could not take a draw of ").dec(count as u64).s(" vertices; nothing recorded for it, the rest of this frame is left out").write();
            }
            return;
        }
    } else {
        draw(ctx, 1, count as u32, addr_of!(VERTS) as *const Vertex, core::mem::size_of::<Vertex>() as u32);
    }
    FRAME_DRAWN += count * core::mem::size_of::<Vertex>();
}

/// Draw `n` shapes. `later` = how many shapes will be drawn after these in this frame: room is kept for them, at
/// least thin (thick too while it lasts, so the hitboxes, drawn last, keep their thickness before the hurtboxes do).
unsafe fn draw_shapes(ctx: usize, draw: ContextDraw, shapes: *const Shape, n: usize, later: usize) {
    let steps = LINES.load(Relaxed).saturating_sub(1) as usize;
    let thick = SHAPE_VERTS * line_copies(steps);
    let mut i = 0;
    while i < n {
        let s = &*shapes.add(i);
        i += 1;
        if FRAME_STOP {
            FRAME_LEFT_OUT += 1;
            continue;
        }
        let after = n - i; // shapes still to come in this call
        let keep_thick = after * SHAPE_VERTS + later * thick;
        LINE_STEPS = if steps > 0 && FRAME_VERTS + thick + keep_thick <= FRAME_ALLOW {
            steps
        } else if FRAME_VERTS + SHAPE_VERTS + later * SHAPE_VERTS <= FRAME_ALLOW {
            if steps > 0 {
                FRAME_THINNED += 1;
            }
            0
        } else {
            FRAME_LEFT_OUT += 1;
            continue;
        };
        if LINE_STEPS > 0 {
            let dist = match PLAYER_AT {
                Some(p) => {
                    let d = sub(s.at.pos, p);
                    rt::sqrt(dot(d, d))
                }
                None => 0.0,
            };
            LINE_STEP = LINES_PIXEL * (dist.min(200.0) + LINES_CAMERA);
        }
        let need = SHAPE_VERTS * line_copies(LINE_STEPS);
        if VERT_COUNT + need > VERT_CAP {
            flush(ctx, draw);
            if FRAME_STOP {
                if LINE_STEPS == 0 && steps > 0 {
                    FRAME_THINNED -= 1;
                }
                FRAME_LEFT_OUT += 1;
                continue;
            }
        }
        let before = VERT_COUNT;
        build(s);
        FRAME_VERTS += VERT_COUNT - before;
    }
    LINE_STEPS = 0;
}

/// Count how this draw lines up with the game's frame counter (logged at every switch).
unsafe fn note_frame(gmi: usize) {
    let frame = rt::rd::<u32>(gmi + 0x104).unwrap_or(0);
    let last = LAST_FRAME.swap(frame, Relaxed);
    if FORGET.swap(0, Relaxed) == 0 {
        match frame.wrapping_sub(last) {
            0 => FRAMES_SAME.fetch_add(1, Relaxed),
            1 => FRAMES_STEP.fetch_add(1, Relaxed),
            _ => FRAMES_SKIP.fetch_add(1, Relaxed),
        };
    }
}

unsafe fn draw_scene(info: usize, mode: u32, want_label: bool) {
    let base = EXE_BASE.load(Relaxed);
    if DUMP_REQ.swap(0, Relaxed) != 0 {
        write_dump(base); // before the context checks: a dump is wanted even if nothing can be drawn
    }
    if mode == MODE_OFF && !want_label {
        return;
    }
    let ctx = match rt::rd_ptr(info + CTX_OFFSET) {
        Some(c) => c,
        None => return refuse("no draw context in the scene info", info as u64),
    };
    let vt = match rt::rd_ptr(ctx) {
        Some(v) => v,
        None => return refuse("draw context has no vtable", ctx as u64),
    };
    if !CONTEXT_VTABLES.iter().any(|r| base + r == vt) {
        return refuse("draw context is not a class we know, vtable exe+", vt.wrapping_sub(base) as u64);
    }
    // the helper ctor dereferences [[exe+16751F8] + 68]
    let global = rt::rd_ptr(base + DRAW_GLOBAL_RVA).and_then(|g| rt::rd_ptr(g + 0x68));
    if global.is_none() {
        return refuse("the game's debug draw object is not there, exe+", DRAW_GLOBAL_RVA as u64);
    }
    let (set_state, draw) = match (rt::rd_ptr(vt + VT_SET_STATE), rt::rd_ptr(vt + VT_DRAW)) {
        (Some(s), Some(d)) => (s, d),
        _ => return refuse("draw context vtable unreadable", vt as u64),
    };

    // what to draw, before the context is touched. The label (0.12) is planned first; while one is drawn, a frame
    // whose shapes can't be read still draws the label
    let layer = LAYER.load(Relaxed);
    let mut st = Stats::new();
    let mut box_at = [0f32; 3];
    let (mut n_hit, mut n_hurt) = (0usize, 0usize);
    let hurt = addr_of!(HURT) as *const Shape;
    let plan = if want_label { label::prepare(base, ctx) } else { None };
    let mut shapes = mode != MODE_OFF;
    let mut gmi = 0usize;
    if mode == MODE_BOX {
        match player_position(base) {
            Some(p) => box_at = p,
            None if plan.is_some() => shapes = false,
            None => return refuse("no player position (title screen or loading)", 0),
        }
    } else if shapes {
        let g = rt::rd_ptr(base + GMI_RVA);
        match (g, g.and_then(|g| collect_hitboxes(base, g, layer, &mut st))) {
            (Some(g), Some(n)) => (gmi, n_hit) = (g, n),
            _ if plan.is_some() => shapes = false,
            _ => return refuse("the hitbox list could not be read (title screen or loading)", 0),
        }
    }
    if shapes && mode != MODE_BOX {
        let hits = st.rigid + st.phantom;
        if LAST_HIT_COUNT.swap(hits, Relaxed) != hits && HIT_LINES.fetch_add(1, Relaxed) < 40 {
            Line::new().s("attack hitboxes: ").dec(hits as u64).s(" (normal ").dec(st.rigid as u64).s(", phantom ").dec(st.phantom as u64)
                .s(", other shape ").dec(st.odd_shape as u64).s("), first damage id ").dec(st.first_id as u64).write();
        }
        if mode == MODE_HIT_HURT || mode == MODE_ALL {
            n_hurt = collect_hurtboxes(base, gmi, mode == MODE_ALL, &mut st);
            note_frame(gmi);
            let key = st.characters * 1000 + st.listed + st.dead * 1_000_000 + (st.ragdoll_out_of_world != 0) as u32 * 500;
            if LAST_HURT_KEY.swap(key, Relaxed) != key && HURT_LINES.fetch_add(1, Relaxed) < 30 {
                Line::new().s("hurtboxes: ").dec(st.characters as u64).s(" characters (hit model ").dec(st.hit_bodies as u64)
                    .s(" bodies, ragdoll ").dec(st.ragdoll_bodies as u64).s(" bodies); game list ")
                    .dec(st.listed as u64).s(" characters (").dec(st.far as u64).s(" too far, ").dec(st.odd_class as u64).s(" of another class), ").dec(st.dead as u64).s(" dead left out; bodies out of the physics world: hit model ")
                    .dec(st.out_of_world as u64).s(" (left out), ragdoll ").dec(st.ragdoll_out_of_world as u64).s(" (drawn)").write();
            }
        }
        LAST_NORMAL.store(st.rigid, Relaxed);
        LAST_PHANTOM.store(st.phantom, Relaxed);
        LAST_CHARACTERS.store(st.characters, Relaxed);
        LAST_BODIES.store(st.hit_bodies + st.ragdoll_bodies, Relaxed);
    }
    if plan.is_none() && (!shapes || (mode != MODE_BOX && n_hit + n_hurt == 0)) {
        frame_stats(0, 0, 0);
        return;
    }

    // the game's draw memory decides how much this frame may draw (0.11)
    FRAME_ALLOW = frame_allowance(base, ctx);
    FRAME_STOP = false;
    FRAME_THINNED = 0;
    FRAME_LEFT_OUT = 0;
    if FRAME_ALLOW < SHAPE_VERTS.max(24) {
        // not even one shape: leave the context alone this frame
        SHORT.fetch_add(1, Relaxed);
        if heap_note() {
            Line::new().s("draw memory short at the frame's start (").dec(HEAP_USED_KB.load(Relaxed) as u64).s(" of ")
                .dec(HEAP_KB.load(Relaxed) as u64).s(" KB in use): nothing drawn this frame").write();
        }
        frame_stats(0, 0, (n_hit + n_hurt) as u32);
        return;
    }

    let mut helper = Helper([0; 0x80]);
    let ctor: unsafe extern "system" fn(*mut Helper, usize) -> *mut Helper = core::mem::transmute(base + HELPER_CTOR_RVA);
    ctor(&mut helper, ctx);
    let set_state: unsafe extern "system" fn(usize, u32, u32) = core::mem::transmute(set_state);
    for (state, value) in STATES {
        set_state(ctx, state, value);
    }
    let draw: ContextDraw = core::mem::transmute(draw);
    VERT_COUNT = 0;
    FRAME_VERTS = 0;
    FRAME_DRAWN = 0;
    LINE_STEPS = 0;
    if let Some(p) = &plan {
        label::build(ctx, draw, p); // first: the shapes take what room is left
    }
    if !shapes {
        // the label only
    } else if mode == MODE_BOX {
        // a player-sized box standing on the position
        let c = [box_at[0], box_at[1] + 0.9, box_at[2]];
        box_edges(|i| add(c, signed(i, [0.4, 0.9, 0.4])), GREEN);
    } else {
        PLAYER_AT = player_position(base);
        // hurtboxes first, then the hitboxes, which room is kept for (they matter most)
        draw_shapes(ctx, draw, hurt, n_hurt, n_hit);
        draw_shapes(ctx, draw, addr_of!(HIT) as *const Shape, n_hit, 0);
    }
    flush(ctx, draw);
    frame_stats(FRAME_DRAWN, FRAME_THINNED, FRAME_LEFT_OUT);

    if DRAWN.fetch_add(1, Relaxed) == 0 {
        let l = Line::new().s("first draw (").s(mode_name(mode)).s("): pass ").dec(draw_pass()).s(", thread ")
            .dec(rt::GetCurrentThreadId() as u64).s(", context vtable exe+").hex((vt - base) as u64);
        if mode == MODE_BOX {
            l.s(", player at ").f2(box_at[0]).s(" ").f2(box_at[1]).s(" ").f2(box_at[2]).write();
        } else {
            l.s(", layer ").s(layer_name(layer)).s(", shapes ").dec((n_hit + n_hurt) as u64).write();
        }
    }
}

unsafe extern "system" fn draw_hook(this: usize, info: usize, pass_ptr: usize) {
    let n = CALLS.fetch_add(1, Relaxed) + 1;
    let pass = if pass_ptr != 0 { *(pass_ptr as *const u64) } else { 99 };
    let slot = if pass < 7 { pass as usize } else { 7 };
    if PASS_CALLS[slot].fetch_add(1, Relaxed) == 0 {
        let base = EXE_BASE.load(Relaxed) as u64;
        let ctx = if info != 0 { *((info + CTX_OFFSET) as *const u64) } else { 0 };
        let vt = if ctx != 0 { *(ctx as *const u64) } else { 0 };
        Line::new().s("draw callback: first call for pass ").dec(pass).s(" (call ").dec(n as u64).s("), thread ")
            .dec(rt::GetCurrentThreadId() as u64).s(", context vtable exe+").hex(vt.wrapping_sub(base)).write();
    }
    if n == 600 || n == 6000 || n == 60000 {
        let mut l = Line::new().s("draw callback: ").dec(n as u64).s(" calls; per pass 0-6, other:");
        for c in PASS_CALLS.iter() {
            l = l.s(" ").dec(c.load(Relaxed) as u64);
        }
        l.write();
    }
    let orig: DrawFn = core::mem::transmute(ORIGINAL.load(Relaxed));
    orig(this, info, pass_ptr);

    // L1 (11 Nov): the passes run on pool threads each frame, so read the keyboard and the link in one of them only
    if pass == 0 {
        poll_keys();
        pump();
    }
    let mode = MODE.load(Relaxed);
    let want_label = pass == draw_pass() && label::wanted();
    if pass == draw_pass() && !want_label {
        label::off();
    }
    if (mode != MODE_OFF || want_label || DUMP_REQ.load(Relaxed) != 0) && pass == draw_pass() && info != 0 && BUSY.swap(1, Relaxed) == 0 {
        draw_scene(info, mode, want_label);
        BUSY.store(0, Relaxed);
    }
}

/// Write every shape of the next drawn frame to the log (as F10).
#[no_mangle]
pub unsafe extern "system" fn ViewDump() {
    act_dump("control");
}

/// Run the window's waiting commands and publish the state now (the DLL does this itself once a frame in draw pass 0;
/// exported for the offline tests).
#[no_mangle]
pub unsafe extern "system" fn ViewPump() {
    pump();
}

/// Pick what is drawn and in which pass without the keyboard (the window will use this; so does the offline test).
/// `mode`: 0 off, 1 attack hitboxes, 2 + player hurtbox, 3 + all hurtboxes, 9 the test box. `pass` is 0-3; any other
/// value keeps the current one.
#[no_mangle]
pub unsafe extern "system" fn ViewControl(mode: u32, pass: u32) {
    if let Some(i) = PASS_ORDER.iter().position(|p| *p == pass) {
        PASS_INDEX.store(i as u32, Relaxed);
    }
    let mode = if matches!(mode, MODE_OFF | MODE_HIT | MODE_HIT_HURT | MODE_ALL | MODE_BOX) { mode } else { MODE_OFF };
    MODE.store(mode, Relaxed);
    reset_notes();
    Line::new().s("control: ").s(mode_name(mode)).s(", layer ").s(layer_name(LAYER.load(Relaxed))).s(", pass ").dec(draw_pass()).write();
}

/// Which character models are drawn: bit 0 the hit model (the default: it is what attacks collide with), bit 1 the
/// ragdoll as well (attacks pass through it; kept for study).
#[no_mangle]
pub unsafe extern "system" fn ViewParts(mask: u32) {
    PARTS.store(mask & 3, Relaxed);
    reset_notes();
    Line::new().s("control: hurtbox models ").dec((mask & 3) as u64).s(" (1 hit model, 2 ragdoll, 3 both)").write();
}

/// Pick the layer: 0 drawn (where things are moving to, as on screen), 1 contact (what this frame's physics tested).
#[no_mangle]
pub unsafe extern "system" fn ViewLayer(layer: u32) {
    let layer = if layer == LAYER_CONTACT { LAYER_CONTACT } else { LAYER_DRAWN };
    LAYER.store(layer, Relaxed);
    reset_notes();
    Line::new().s("control: layer is now ").s(layer_name(layer)).write();
}

/// The in-game step, wrapped: run it, or hold this display frame (paused, or slow motion between game frames).
/// On a held frame the camera and the front end are still updated, the way DebugManager's pause does it.
unsafe extern "system" fn step_hook(gmi: usize, dt: *const f32) {
    let run = if PAUSED.load(Relaxed) != 0 {
        // one game frame per request
        ADVANCE.fetch_update(Relaxed, Relaxed, |n| if n > 0 { Some(n - 1) } else { None }).is_ok()
    } else {
        let hold = HOLD.load(Relaxed);
        hold <= 1 || HOLD_TICK.fetch_add(1, Relaxed) % hold == 0
    };
    if run {
        STEPS.fetch_add(1, Relaxed);
        let orig: unsafe extern "system" fn(usize, *const f32) = core::mem::transmute(STEP_ORIGINAL.load(Relaxed));
        // slow motion is normally applied one level up, in the scene update; only if that hook is not being called
        // is the step's own dt scaled here
        if SPEED.load(Relaxed) != 100 && SCENE_CALLS.load(Relaxed) == 0 && !dt.is_null() {
            let scaled = *dt * speed_factor();
            if SPEED_NOTED.swap(1, Relaxed) == 0 {
                Line::new().s("time: slow motion through the in-game step (the scene update hook is not being called)").write();
            }
            return orig(gmi, &scaled);
        }
        return orig(gmi, dt);
    }
    HELD.fetch_add(1, Relaxed);
    if dt.is_null() {
        return;
    }
    let base = EXE_BASE.load(Relaxed);
    if let Some(camera) = rt::rd_ptr(gmi + 0x20) {
        let update: unsafe extern "system" fn(usize, *const f32) = core::mem::transmute(base + CAMERA_UPDATE_RVA);
        update(camera, dt);
    }
    if let Some(front_end) = rt::rd_ptr(gmi + 0x22E0) {
        let update: unsafe extern "system" fn(usize, f32) = core::mem::transmute(base + FE_UPDATE_RVA);
        update(front_end, *dt);
    }
    if HELD_NOTED.swap(1, Relaxed) == 0 {
        Line::new().s("time: first held frame done (camera and front end updated, game step skipped), thread ")
            .dec(rt::GetCurrentThreadId() as u64).write();
    }
}

/// The scene's update, wrapped: the whole frame's dt is scaled for slow motion (smaller steps, so it stays smooth).
unsafe extern "system" fn scene_update_hook(this: usize, dt: f32) -> usize {
    SCENE_CALLS.fetch_add(1, Relaxed);
    let orig: unsafe extern "system" fn(usize, f32) -> usize = core::mem::transmute(SCENE_ORIGINAL.load(Relaxed));
    if SPEED.load(Relaxed) == 100 {
        return orig(this, dt);
    }
    if SPEED_NOTED.swap(1, Relaxed) == 0 {
        Line::new().s("time: slow motion through the scene update, dt ").f2(dt * 1000.0).s(" ms -> ").f2(dt * speed_factor() * 1000.0).s(" ms").write();
    }
    orig(this, dt * speed_factor())
}

/// Smooth slow motion without the keyboard: per cent of full speed, 5 to 100.
#[no_mangle]
pub unsafe extern "system" fn ViewSpeed(percent: u32) {
    set_speed(percent);
}

/// Time control without the keyboard. `paused` 0 / 1; `hold` 1 = full speed, N = each game frame held N display
/// frames; `advance` = game frames to run now while paused.
#[no_mangle]
pub unsafe extern "system" fn ViewTime(paused: u32, hold: u32, advance: u32) {
    if STEP_ORIGINAL.load(Relaxed) == 0 {
        Line::new().s("control: time control is not available (the step hook is not in place)").write();
        return;
    }
    set_time(paused != 0, if hold > 64 { 64 } else { hold });
    ADVANCE.store(if advance > 600 { 600 } else { advance }, Relaxed);
}

/// Swap one pointer in the exe's read-only data. False if it does not hold what we expect.
unsafe fn swap_slot(slot: *mut usize, expect: usize, new: usize) -> bool {
    if *slot != expect {
        return false;
    }
    let mut old = 0u32;
    if rt::VirtualProtect(slot as *mut c_void, 8, 4, &mut old) == 0 {
        return false;
    }
    *slot = new;
    let mut back = 0u32;
    rt::VirtualProtect(slot as *mut c_void, 8, old, &mut back);
    true
}

/// Offline test hook (tools\view_test.py): install against a fake image, keyboard polling off.
#[no_mangle]
pub unsafe extern "system" fn ViewSelfTest(fake_base: usize) {
    KEYS_OFF.store(1, Relaxed);
    Line::new().s("self test against a fake image at ").hex(fake_base as u64).write();
    install_at(fake_base);
}

/// Install, then publish the state once, so the window reads real values before the first frame.
unsafe fn install_at(base: usize) {
    install(base);
    publish_state();
}

unsafe fn install(base: usize) {
    set_status(STATUS_LOADED);
    EXE_BASE.store(0, Relaxed);
    MODE.store(MODE_OFF, Relaxed);
    if base == 0 {
        set_status(STATUS_NO_EXE);
        Line::new().s("no exe module: nothing done").write();
        return;
    }
    let image = rt::image_size(base);
    Line::new().s("exe base ").hex(base as u64).s(", image size ").hex(image as u64).write();
    if image != rt::IMAGE_SIZE_103 {
        set_status(STATUS_WRONG_EXE);
        Line::new().s("not SOTFS 1.0.3.0 (expected image size 1D76000): no hook").write();
        return;
    }
    EXE_BASE.store(base, Relaxed);
    let slot = (base + SLOT_RVA) as *mut usize;
    let have = *slot;
    if have != base + DRAW_RVA {
        set_status(STATUS_SLOT_TAKEN);
        Line::new().s("vtable slot exe+10DED80 holds exe+").hex((have.wrapping_sub(base)) as u64)
            .s(", expected exe+30CB60 (is the probe or another tool loaded?): no hook").write();
        return;
    }
    ORIGINAL.store(have, Relaxed);
    if !swap_slot(slot, base + DRAW_RVA, draw_hook as usize) {
        set_status(STATUS_PROTECT_FAILED);
        Line::new().s("VirtualProtect failed: no hook").write();
        return;
    }
    Line::new().s("hook in place (all off). F11 = attack hitboxes -> + player hurtbox -> + all hurtboxes -> off; Shift + F11 = layer drawn / contact; Ctrl + F11 = draw pass (now ")
        .dec(draw_pass()).s("); F10 = write this frame's shapes to the log").write();
    // the game's draw memory: our own checked copy of exe+B47000, only if the code there is what we copied
    for a in [&HEAP_KB, &HEAP_USED_KB, &OURS_KB, &THINNED, &LEFT_OUT, &SHORT, &FAILED, &HEAP_NOTES, &HEAP_MISSING] {
        a.store(0, Relaxed);
    }
    let same = rt::rd::<[u8; 187]>(base + DEFERRED_DRAW_RVA).map_or(false, |b| b == DEFERRED_DRAW_CODE);
    DEFERRED_OK.store(same as u32, Relaxed);
    match draw_heap(base, 0) {
        Some((cap, used)) => Line::new().s("draw memory: DrawCmdBuffer ").dec((cap >> 10) as u64).s(" KB, ").dec((used >> 10) as u64)
            .s(" KB handed out (information only: it reads full every frame in play); we take at most ").dec((FRAME_BYTES_MAX >> 10) as u64)
            .s(" KB a frame; deferred draws ").s(if same { "recorded by us with checked copies" } else { "left to the game (exe+B47000 is not the code we know)" }).write(),
        None => Line::new().s("draw memory: the game's DrawCmdBuffer heap was not found; we take at most ").dec((FRAME_BYTES_UNKNOWN >> 10) as u64)
            .s(" KB a frame; deferred draws ").s(if same { "recorded by us with checked copies" } else { "left to the game" }).write(),
    }

    // time control: the in-game step's entry in GameManagerImp's step table
    PAUSED.store(0, Relaxed);
    HOLD.store(1, Relaxed);
    ADVANCE.store(0, Relaxed);
    STEP_ORIGINAL.store(0, Relaxed);
    SPEED.store(100, Relaxed);
    PARTS.store(1, Relaxed);
    LAYER.store(LAYER_CONTACT, Relaxed);
    SCENE_CALLS.store(0, Relaxed);
    SCENE_ORIGINAL.store(base + SCENE_UPDATE_RVA, Relaxed);
    if !swap_slot((base + SCENE_UPDATE_SLOT_RVA) as *mut usize, base + SCENE_UPDATE_RVA, scene_update_hook as usize) {
        SCENE_ORIGINAL.store(0, Relaxed);
        Line::new().s("scene update slot exe+10DEC88 does not hold exe+30C0D0: slow motion will scale the in-game step instead").write();
    }
    let step = (base + STEP_SLOT_RVA) as *mut usize;
    STEP_ORIGINAL.store(base + STEP_RVA, Relaxed); // before the swap: the game may call through it at once
    if swap_slot(step, base + STEP_RVA, step_hook as usize) {
        set_status(STATUS_HOOKED);
        Line::new().s("time control in place (running). F1 (or Pause) = pause / resume; F2 (or Page Down) = one game frame on; F3 (or Page Up) = slow motion 50 -> 25 -> 12 % -> full").write();
    } else {
        set_status(STATUS_VIEWS_ONLY);
        STEP_ORIGINAL.store(0, Relaxed);
        Line::new().s("step table entry exe+10C4AD0 holds exe+").hex((*step).wrapping_sub(base) as u64)
            .s(", expected exe+1BF810: no time control (the views still work)").write();
    }
}

#[no_mangle]
pub unsafe extern "system" fn DllMain(module: *mut c_void, reason: u32, _reserved: *mut c_void) -> i32 {
    if reason == 1 {
        rt::init_log(module);
        Line::new().s("---- ds2pt_view 0.13.0 (hitboxes, hurtboxes, two layers, time control, shape dump, window link, line thickness, 640 KB a frame, on-screen label, counter window colour) loaded at ").hex(module as u64).s(", thread ")
            .dec(rt::GetCurrentThreadId() as u64).write();
        open_link();
        install_at(rt::GetModuleHandleA(core::ptr::null()) as usize);
    }
    1
}
