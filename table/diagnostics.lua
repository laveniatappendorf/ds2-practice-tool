-- ================================================================================ DS2 Practice Table: diagnostics
-- Source: table\diagnostics.lua (part of the core). Read-only: a text file of what the table finds in the running
-- game, for checking the addresses that come from the community table (lock-on target, the AI chain, attack ids)
-- and the repeat-attack hook site. Best written in game, locked on to an enemy that has attacked a few times.

local P = DS2PT

function P.diagnostics()
  local L = {}
  local function add(fmt, ...) L[#L + 1] = string.format(fmt, ...) end
  local function C(a)
    if not a then return "null" end
    return P.hex(a) .. " [" .. (P.className(a) or "-") .. "]"
  end
  local function n(v, fmt)
    if v == nil then return "?" end
    return string.format(fmt or "%s", v)
  end
  local function section(title, fn)
    add("")
    add("== %s", title)
    local ok, e = pcall(fn)
    if not ok then add("  (error: %s)", tostring(e)) end
  end

  add("DS2 Practice Table diagnostics, %s; table %s; Cheat Engine %s", os.date("%Y-%m-%d %H:%M:%S"), P.VERSION,
      tostring(getCEVersion and getCEVersion()))
  local st, pc, gmi = P.status()
  add("state: %s", P.STATE_TEXT[st] or tostring(st))
  if not P.base then return table.concat(L, "\n") .. "\n" end
  add("pid %d, %s base %s, image size %s; offline check: %s (%s)", P.pid, P.EXE, P.hex(P.base),
      P.hex(getModuleSize(P.EXE)), P.gate.ok and "passed" or "NOT passed", tostring(P.gate.why))

  section("classes", function()
    local ok, why = P.checkVtables()
    for _, name in ipairs({"GameManagerImp", "PlayerCtrl", "CharacterCtrl", "ChrAi"}) do
      add("  vtable %-15s exe+%s -> %s", name, P.hex(P.RVA.vt[name]), tostring(P.classOfVtable(P.base + P.RVA.vt[name])))
    end
    add("  check: %s", why)
  end)

  section("game manager and player", function()
    add("  GameManagerImp static exe+%s -> %s", P.hex(P.RVA.gmi), C(P.ptr(P.base + P.RVA.gmi)))
    add("  PlayerCtrl (GameManagerImp +D0) -> %s", C(gmi and P.ptr(gmi + P.OFF.player)))
    if not pc then add("  (not in game: no player)"); return end
    add("  player HP %s, min %s, max %s, cap %s", n(P.i32(pc + P.OFF.hp)), n(P.i32(pc + P.OFF.minHp)),
        n(P.i32(pc + P.OFF.maxHp)), n(P.i32(pc + P.OFF.capHp)))
    add("  position (+90) %s, %s, %s", n(P.f32(pc + 0x90), "%.2f"), n(P.f32(pc + 0x94), "%.2f"), n(P.f32(pc + 0x98), "%.2f"))
    local body = P.chain(pc, 0x100, 0x320, 0x20)
    add("  body [[[PlayerCtrl +100] +320] +20] -> %s; position (+1A0) %s, %s, %s", C(body),
        n(body and P.f32(body + 0x1A0), "%.2f"), n(body and P.f32(body + 0x1A4), "%.2f"), n(body and P.f32(body + 0x1A8), "%.2f"))
    local morph = P.chain(pc, 0xF8, 0xF0)
    local q = {}
    for i = 0, 3 do q[#q + 1] = n(morph and P.f32(morph + 0x30 + 4 * i), "%.3f") end
    add("  morpheme [[PlayerCtrl +F8] +F0] -> %s; facing quaternion (+30) %s", C(morph), table.concat(q, ", "))
    add("  map id %s", n(P.mapId(gmi), "%08X"))
    local ai = P.chain(pc, P.OFF.operator, 0x18, 0x20)
    add("  player +E8 -> +18 -> +20: %s", C(ai))
  end)

  section("lock-on target (lock on to an enemy before writing this file)", function()
    add("  route A: GameManagerImp +20 -> +28 -> +B0 -> +18 -> +C0")
    local a = gmi
    for _, o in ipairs({0x20, 0x28, 0xB0, 0x18, 0xC0}) do
      a = a and P.ptr(a + o)
      add("    +%X: %s", o, C(a))
    end
    local t, route = P.lockOn(gmi, pc)
    add("  lock-on target now: %s via %s", C(t), route or "none")
    if t then
      local ai = P.chrAi(t)
      local net, a50, a54 = P.attackFields(ai)
      add("  its ChrAi %s, request slot (+35C) %s, request flags (+350) %s, EnemyParam %s, HP %s / %s",
          C(ai), n(ai and P.i32(ai + P.OFF.attack)), n(ai and readInteger(ai + 0x350), "%X"),
          n(P.i32(t + P.OFF.param)), n(P.i32(t + P.OFF.hp)), n(P.i32(t + P.OFF.maxHp)))
      add("  its animation object [ChrAi +40] %s: last attack (+50) %s, last attack 50-56 (+54, add 50) %s",
          C(net), n(a50), n(a54))
    end
  end)

  section("characters (vtable search of the player's memory block)", function()
    local t0 = getTickCount()
    local list, why = P.characters(pc)
    if not list then add("  not searched: %s", tostring(why)); return end
    add("  %d found in %s..%s (%d ms)", #list, P.hex(P.alloc.lo), P.hex(P.alloc.hi), getTickCount() - t0)
    local dist = {}
    for _, c in ipairs(list) do dist[c] = P.distance(c, pc) end
    table.sort(list, function(x, y) return dist[x] < dist[y] end)
    for i = 1, math.min(25, #list) do
      local c = list[i]
      local op = P.ptr(c + P.OFF.operator)
      local o18 = op and P.ptr(op + 0x18)
      local ai = o18 and P.ptr(o18 + 0x20)
      local attack = "-"
      if ai and P.className(ai) == "ChrAi" then
        local _, a50, a54 = P.attackFields(ai)
        attack = string.format("+50 %s / +54 %s", n(a50), n(a54))
      end
      add("  %s EnemyParam %s HP %s/%s min %s dist %s | +E8 %s -> +18 %s -> +20 %s last attack %s", C(c),
          n(P.i32(c + P.OFF.param)), n(P.i32(c + P.OFF.hp)), n(P.i32(c + P.OFF.maxHp)), n(P.i32(c + P.OFF.minHp)),
          dist[c] == math.huge and "?" or string.format("%.1f", dist[c]), C(op), C(o18), C(ai), attack)
    end
  end)

  section("repeat-attack hook site (nothing is patched yet; this only looks)", function()
    local hits = P.scan(vtByteArray, P.HOOK_PATTERN, P.base + P.RVA.text, P.base + P.RVA.text + P.RVA.textSize, 1)
    local at = {}
    for _, h in ipairs(hits) do at[#at + 1] = "exe+" .. P.hex(h - P.base + P.HOOK_SITE_OFFSET) end
    add("  pattern matches: %d (%s); expected 1 at exe+%s", #hits, table.concat(at, ", "), P.hex(P.RVA.hookSite))
    local b = readBytes(P.base + P.RVA.hookSite, 9, true)
    local bytes = {}
    for i = 1, #(b or {}) do bytes[#bytes + 1] = string.format("%02X", b[i]) end
    add("  bytes there now: %s (original %s)", table.concat(bytes, " "), P.HOOK_ORIGINAL)
  end)

  section("GameManagerImp members with a class (offset: object [class])", function()
    for o = 0, 0x2400 - 8, 8 do
      local p = gmi and P.ptr(gmi + o)
      local c = p and P.className(p)
      if c then add("  +%X: %s [%s]", o, P.hex(p), c) end
    end
  end)

  section("PlayerCtrl members with a class", function()
    for o = 0, 0x800 - 8, 8 do
      local p = pc and P.ptr(pc + o)
      local c = p and P.className(p)
      if c then add("  +%X: %s [%s]", o, P.hex(p), c) end
    end
  end)

  section("recent log lines", function()
    for i = math.max(1, #P.recent - 20), #P.recent do add("  %s", P.recent[i]) end
  end)
  return table.concat(L, "\n") .. "\n"
end

function P.writeDiagnostics()
  local text = P.diagnostics()
  local path = P.dataDir() .. "\\diag-" .. os.date("%Y%m%d-%H%M%S") .. ".txt"
  local f = io.open(path, "w")
  if not f then return nil, "could not write " .. path end
  f:write(text); f:close()
  P.log("diagnostics written: " .. path)
  showMessage("Diagnostics written to:\n" .. path)
  return "written " .. path
end
