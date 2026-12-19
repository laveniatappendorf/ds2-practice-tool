-- ====================================================================================== DS2 Practice Table: features
-- Source: table\features.lua (part of the core). Milestone M2: player, positions, target, all enemies, messages.
-- Every change goes through DS2PT.write / DS2PT.writeFloats (offline rule + change log). Entries in the table call
-- DS2PT.entryOn / DS2PT.entryOff with their key; the keys and what they do are in DS2PT.entries below.

local P = DS2PT
P.ID = {messages = @ID_MESSAGES@, target = @ID_TARGET@}
P.NUDGE_STEP, P.NUDGE_UP = 1.0, 1.0            -- metres per nudge
P.NUDGE_LIFT = 0.2                             -- a sideways nudge also lifts you this much (a rising floor can't swallow you)
P.MOVES_KEPT, P.FALL_DROP, P.FALL_MS = 30, 5.0, 5000   -- undo depth; the fall catch: a drop over 5 m within 5 s of a move
P.moves, P.fallGuard, P.catchFalls = {}, nil, true
P.SCAN_MS, P.ENFORCE_MS, P.CONFIRM_MS = 5000, 500, 3000
P.HISTORY = 12                                 -- attack ids kept per character
P.SCAN_CLASSES = {"CharacterCtrl", "PlayerCtrl"}
P.entries, P.on_ = {}, {}                      -- on_: key -> memory record of each toggle that is on
P.playerNoDeath, P.enemiesNoDeath, P.speech, P.flipForward, P.flipRight = false, false, false, false, false
P.scanOff, P.scanDrops, P.msBusy, P.searchOn = false, 0, false, false

-- ------------------------------------------------------------------------------------------------------- messages
function P.rec(id)
  local al = getAddressList()
  return al and al.getMemoryRecordByID(id)
end

function P.say(text, bad)                      -- the Messages row, plus speech (if on) or a beep for "not done"
  P.message = os.date("%H:%M:%S  ") .. text
  local r = P.rec(P.ID.messages)
  if r then r.Description = "Messages: " .. P.message end
  if P.speech then pcall(speak, text, false)
  elseif bad then pcall(beep) end
end

function P.refuse(memrec, label, why)          -- an entry that could not do its job: say why, untick it
  memrec.Description = string.format("%s  [%s not done: %s]", label, os.date("%H:%M:%S"), tostring(why))
  P.say("not done: " .. tostring(why), true)
  createTimer(100, function() memrec.Active = false end)
end

function P.entryOn(memrec, key, label)
  local e = P.entries[key]
  if not e then return P.refuse(memrec, label, "unknown entry '" .. key .. "' (table and code from different builds?)") end
  if e.kind == "action" then return P.action(memrec, label, e.run, e.spoken) end
  local ok, done, why = pcall(e.on)
  if ok and done then
    P.on_[key] = memrec
    memrec.Description = label .. "  [ON]"
    P.say(e.name .. ": on")
  else
    P.refuse(memrec, label, ok and why or tostring(done))
  end
end

function P.entryOff(memrec, key, label)
  local e = P.entries[key]
  if not e or e.kind ~= "toggle" or P.on_[key] ~= memrec then return end   -- one-shots and refused toggles: keep the text
  P.on_[key] = nil
  local ok, err = pcall(e.off)
  if not ok then P.log(key .. " off: " .. tostring(err)) end
  memrec.Description = label
  P.say(e.name .. ": off")
end

function P.turnOff(key)                        -- switch a toggle entry off from code (Cheat Engine then runs its disable section)
  local m = P.on_[key]
  if m then m.Active = false end
end

local function needOffline()
  if P.on and P.gate.ok then return true end
  return nil, "no changes while not offline (" .. tostring(P.gate.why) .. ")"
end

function P.inGamePc()                          -- the player's PlayerCtrl and GameManagerImp, or nil and why
  local st, pc, gmi = P.status()
  if st ~= "ingame" then return nil, P.STATE_TEXT[st] or "not in game" end
  return pc, gmi
end

function P.nameOf(c)
  local id = P.i32(c + P.OFF.param)
  local n = id and P.NAMES and P.NAMES[id]
  if n then return string.format("%s (%d)", n, id) end
  return "EnemyParam " .. tostring(id)
end

-- --------------------------------------------------------------------------------------------------------- player
function P.applyPlayerFloor(pc)                -- the arena table's "can't die": the lowest HP the player can drop to = 1
  if P.i32(pc + P.OFF.minHp) ~= 1 then P.write("i32", pc + P.OFF.minHp, 1, "player min HP (can't die)") end
end

P.register("playerNoDeath", {
  tick = function(pc) if P.playerNoDeath then P.applyPlayerFloor(pc) end end,
  release = function()
    if not P.playerNoDeath then return end
    P.playerNoDeath = false
    local pc = P.player
    if pc and P.i32(pc + P.OFF.minHp) == 1 then P.write("i32", pc + P.OFF.minHp, P.NORMAL_MIN_HP, "player min HP back") end
  end,
})

P.entries.playerNoDeath = {kind = "toggle", name = "player can't die",
  on = function()
    local ok, why = needOffline(); if not ok then return nil, why end
    P.playerNoDeath = true
    local pc = P.inGamePc()
    if pc then P.applyPlayerFloor(pc) end
    return true
  end,
  off = function()
    P.playerNoDeath = false
    local pc = P.inGamePc()
    if pc and P.i32(pc + P.OFF.minHp) == 1 then
      P.undo("player can't die", function() P.write("i32", pc + P.OFF.minHp, P.NORMAL_MIN_HP, "player min HP back") end)
    end
  end}

local function playerHp(value, label)
  local pc, why = P.inGamePc(); if not pc then return nil, why end
  local hp = value == "full" and P.i32(pc + P.OFF.capHp) or value
  local ok, err = P.write("i32", pc + P.OFF.hp, hp, label)
  if not ok then return nil, err end
  return "player HP " .. hp
end

P.entries.playerFullHp = {kind = "action", run = function() return playerHp("full", "player full HP") end}
P.entries.playerOneHp = {kind = "action", run = function() return playerHp(1, "player 1 HP") end}

-- Red Tearstone range: HP to 29 % of the lower of max HP (+170) and the cap (+174), read over a few frames, so the
-- tearstone rings' "30 % HP or below" gate passes whichever of the two the game divides by. The sources are in the
-- app's Engine.PlayerTearstoneHp (PS3 Scholar's gate divides HP by the fourth HP field; on PC the cap was seen to
-- change within a minute in one live log).
P.TEARSTONE_PERCENT = 29
P.entries.playerRedTearstone = {kind = "action", run = function()
  local pc, why = P.inGamePc(); if not pc then return nil, why end
  local low, max, cap
  for k = 1, 4 do
    if k > 1 then sleep(15) end
    max, cap = P.i32(pc + P.OFF.maxHp), P.i32(pc + P.OFF.capHp)
    for _, v in ipairs({max or 0, cap or 0}) do
      if v > 0 and (not low or v < low) then low = v end
    end
  end
  if not low then return nil, "max HP not readable" end
  local hp = math.max(1, math.floor(low * P.TEARSTONE_PERCENT / 100))
  local ok, err = P.write("i32", pc + P.OFF.hp, hp, string.format(
    "player HP %d = %d %% of %d (Red Tearstone range; max %s, cap %s)", hp, P.TEARSTONE_PERCENT, low, tostring(max), tostring(cap)))
  if not ok then return nil, err end
  return string.format("player HP %d, Red Tearstone range", hp)
end}
P.entries.playerDie = {kind = "action", run = function()
  local pc, why = P.inGamePc(); if not pc then return nil, why end
  local ok, err = needOffline(); if not ok then return nil, err end
  P.turnOff("playerNoDeath")
  if (P.i32(pc + P.OFF.minHp) or 0) > 0 then P.write("i32", pc + P.OFF.minHp, P.NORMAL_MIN_HP, "player min HP (die)") end
  ok, err = P.write("i32", pc + P.OFF.hp, 0, "player die")
  if not ok then return nil, err end
  return "player HP 0"
end}

-- ------------------------------------------------------------------------------------------------------ positions
-- the player's physics body (hkpRigidBody [[[PlayerCtrl + 100] + 320] + 20]: position +1A0, copies +1B0 / +1C0,
-- velocity +230) and facing (MorphemeChrCtrl [[PlayerCtrl + F8] + F0]: quaternion +30, copy +50); Boss Arena, live
function P.playerBody(pc)
  local b = P.chain(pc, 0x100, 0x320, 0x20)
  if b and P.className(b) == "hkpRigidBody" then return b end
  return nil
end

function P.playerMorph(pc)
  local m = P.chain(pc, 0xF8, 0xF0)
  if m and P.className(m) == "MorphemeChrCtrl" then return m end
  return nil
end

function P.pose(pc)
  local body, morph = P.playerBody(pc), P.playerMorph(pc)
  if not body then return nil, "the player's body was not found" end
  if not morph then return nil, "the player's facing was not found" end
  local pos, face = P.readFloats(body + 0x1A0, 3), P.readFloats(morph + 0x30, 4)
  if not pos or not face then return nil, "can't read the player's position" end
  return {pos = pos, face = face}
end

-- kick (default true): the Boss Arena's downward kick (0, -2, 0), which makes the map at a far spot draw at once
-- (A7); nudges, undo and the fall catch pass false and get velocity 0 instead (11 Nov, the app: six quick nudges,
-- each with the kick, sank the author half a metre and through the floor). remember (default true): keep where the player
-- stood before, for Undo last move and the fall catch.
function P.teleport(pc, pos, face, why, kick, remember)
  local body, morph = P.playerBody(pc), P.playerMorph(pc)
  if not body or not morph then return nil, "the player's body was not found" end
  local before = remember ~= false and P.pose(pc) or nil
  for _, o in ipairs({0x1A0, 0x1B0, 0x1C0}) do
    local ok, err = P.writeFloats(body + o, pos, why .. ": position", true, true)
    if not ok then return nil, err end
  end
  if kick == false then P.writeFloats(body + 0x230, {0, 0, 0}, why .. ": velocity 0", true, true)
  else P.writeFloats(body + 0x230, {0, -2, 0}, why .. ": velocity kick", true, true) end
  if face then
    P.writeFloats(morph + 0x30, face, why .. ": facing", true, true)
    P.writeFloats(morph + 0x50, face, why .. ": facing", true, true)
  end
  if before then
    P.moves[#P.moves + 1] = {pos = before.pos, face = before.face, why = why}
    if #P.moves > P.MOVES_KEPT then table.remove(P.moves, 1) end
    P.fallGuard = P.catchFalls and {before = before.pos, face = before.face, y = pos[2], t = getTickCount()} or nil
  end
  P.log(string.format("%s: player to %.2f, %.2f, %.2f%s", why, pos[1], pos[2], pos[3], face and " (with facing)" or ""))
  return true
end

-- Undo last move: back to where the player stood before the last nudge, restore or named spot (up to 30 back)
function P.undoMove()
  local pc, why = P.inGamePc(); if not pc then return nil, why end
  local ok, err = needOffline(); if not ok then return nil, err end
  local m = table.remove(P.moves)
  if not m then return nil, "nothing to undo (moves are forgotten at a loading screen)" end
  P.fallGuard = nil
  ok, why = P.teleport(pc, m.pos, m.face, "undo move", false, false)
  if not ok then P.moves[#P.moves + 1] = m; return nil, why end
  return string.format("undo: back to before %s (%d more to undo)", m.why, #P.moves)
end

-- the fall catch: within 5 s of a move, a drop of more than 5 m below where the move put the player = fell through
-- the map, so put them back where they stood before the move (that move is then undone)
function P.checkFall(pc)
  local g = P.fallGuard
  if not g then return end
  if getTickCount() - g.t > P.FALL_MS then P.fallGuard = nil; return end
  local p = P.pose(pc)
  if not p or p.pos[2] >= g.y - P.FALL_DROP then return end
  P.fallGuard = nil
  if P.teleport(pc, g.before, g.face, "fall catch", false, false) then
    table.remove(P.moves)
    P.say(string.format("fell through the map after a move (y %.1f, the move put you at %.1f): put back where you "
      .. "stood before it", p.pos[2], g.y), true)
  end
end

P.register("moves", {
  tick = function(pc) P.checkFall(pc) end,
  load = function() P.moves, P.fallGuard = {}, nil end,    -- the places belong to the map before the loading screen
})

function P.posFile() return P.dataDir() .. "\\positions.txt" end

function P.loadPositions()                     -- {slot = {name -> spot}, spot = {name -> spot}}, from positions.txt
  if P.positions then return P.positions end
  local t = {slot = {}, spot = {}}
  local f = io.open(P.posFile(), "r")
  if f then
    for line in f:lines() do
      local v = {}
      for field in (line .. "\t"):gmatch("([^\t]*)\t") do v[#v + 1] = field end
      local n = {}
      for i = 4, 10 do n[#n + 1] = tonumber(v[i] or "") end
      if #v >= 10 and t[v[1]] and #n == 7 then
        t[v[1]][v[2]] = {map = tonumber(v[3], 16), pos = {n[1], n[2], n[3]}, face = {n[4], n[5], n[6], n[7]}, saved = v[11] or ""}
      end
    end
    f:close()
  end
  P.positions = t
  return t
end

function P.savePositions()
  local t, lines = P.loadPositions(), {}
  for _, kind in ipairs({"slot", "spot"}) do
    local names = {}
    for name in pairs(t[kind]) do names[#names + 1] = name end
    table.sort(names)
    for _, name in ipairs(names) do
      local s = t[kind][name]
      lines[#lines + 1] = string.format("%s\t%s\t%s\t%.4f\t%.4f\t%.4f\t%.5f\t%.5f\t%.5f\t%.5f\t%s", kind, name,
        s.map and string.format("%08X", s.map) or "", s.pos[1], s.pos[2], s.pos[3], s.face[1], s.face[2], s.face[3],
        s.face[4], s.saved or "")
    end
  end
  local f = io.open(P.posFile(), "w")
  if not f then return nil, "could not write " .. P.posFile() end
  f:write(table.concat(lines, "\n"), "\n"); f:close()
  return true
end

function P.savePose(kind, name, label)
  local pc, gmi = P.inGamePc(); if not pc then return nil, gmi end
  local p, why = P.pose(pc); if not p then return nil, why end
  P.loadPositions()[kind][name] = {map = P.mapId(gmi), pos = p.pos, face = p.face, saved = os.date("%Y-%m-%d %H:%M")}
  local ok, err = P.savePositions(); if not ok then return nil, err end
  P.log(string.format("%s saved: %.2f, %.2f, %.2f", label, p.pos[1], p.pos[2], p.pos[3]))
  return string.format("%s saved (%.1f, %.1f, %.1f)", label, p.pos[1], p.pos[2], p.pos[3])
end

-- ask = true: the other-map question is a dialog (named spots, chosen in Cheat Engine's window); false: press the
-- hotkey again within 3 s (the game is in front, a dialog would not be seen)
function P.loadPose(kind, name, label, ask)
  local pc, gmi = P.inGamePc(); if not pc then return nil, gmi end
  local sp = P.loadPositions()[kind][name]
  if not sp then return nil, label .. ": nothing saved yet" end
  local map = P.mapId(gmi)
  if sp.map and map and sp.map ~= map then
    if ask then
      if messageDialog("DS2 Practice Table", label .. " was saved in another map. Go there anyway? (You may fall "
          .. "or land inside the scenery.)", mtWarning, mbYes, mbNo) ~= mrYes then return nil, "cancelled" end
    else
      local key = kind .. "/" .. name
      if not (P.confirm == key and getTickCount() - P.confirmT < P.CONFIRM_MS) then
        P.confirm, P.confirmT = key, getTickCount()
        return nil, label .. " was saved in another map: press again within 3 s to go anyway"
      end
    end
  end
  P.confirm = nil
  local ok, why = needOffline(); if not ok then return nil, why end
  ok, why = P.teleport(pc, sp.pos, sp.face, "restore " .. label)
  if not ok then return nil, why end
  return label .. " restored"
end

local NUDGE = {forward = {1, 0, 0}, back = {-1, 0, 0}, left = {0, -1, 0}, right = {0, 1, 0}, up = {0, 0, 1}, down = {0, 0, -1}}

function P.nudge(dir)
  local pc, why = P.inGamePc(); if not pc then return nil, why end
  local ok, err = needOffline(); if not ok then return nil, err end
  local p; p, why = P.pose(pc); if not p then return nil, why end
  local fwd, right, up = table.unpack(NUDGE[dir])
  local th = 2 * math.atan(p.face[2], p.face[4])           -- yaw from the facing quaternion (x, y, z, w)
  local fx, fz, rx, rz = math.sin(th), math.cos(th), math.cos(th), -math.sin(th)
  if P.flipForward then fx, fz = -fx, -fz end
  if P.flipRight then rx, rz = -rx, -rz end
  local s = P.NUDGE_STEP
  local lift = up == 0 and P.NUDGE_LIFT or 0               -- sideways: a little up too, so a rising floor can't swallow you
  local np = {p.pos[1] + s * (fwd * fx + right * rx), p.pos[2] + P.NUDGE_UP * up + lift, p.pos[3] + s * (fwd * fz + right * rz)}
  ok, why = P.teleport(pc, np, nil, "nudge " .. dir, false)          -- no kick (it sank the author through the floor, 11 Nov)
  if not ok then return nil, why end
  return "nudged " .. dir
end

for i = 1, 3 do
  P.entries["save" .. i] = {kind = "action", run = function() return P.savePose("slot", tostring(i), "position " .. i) end}
  P.entries["load" .. i] = {kind = "action", run = function() return P.loadPose("slot", tostring(i), "position " .. i, false) end}
end
for dir in pairs(NUDGE) do
  P.entries["nudge_" .. dir] = {kind = "action", run = function() return P.nudge(dir) end}
end
P.entries.undoMove = {kind = "action", run = function() return P.undoMove() end}

local function spotList()
  local t, names = P.loadPositions().spot, {}
  for name in pairs(t) do names[#names + 1] = name end
  table.sort(names)
  return names, t
end

local function pickSpot(caption)               -- a name from Cheat Engine's selection list, or nil and why
  local names, t = spotList()
  if #names == 0 then return nil, "no named spots yet (Save a named spot first)" end
  local sl = createStringlist()
  for _, n in ipairs(names) do sl.add(string.format("%s   (saved %s)", n, t[n].saved or "?")) end
  local i = showSelectionList("DS2 Practice Table", caption, sl)
  sl.destroy()
  if not i or i < 0 or i >= #names then return nil, "cancelled" end
  return names[i + 1]
end

P.entries.saveSpot = {kind = "action", run = function()
  local pc, why = P.inGamePc(); if not pc then return nil, why end
  local name = inputQuery("DS2 Practice Table", "Name for this spot:", "spot " .. os.date("%H.%M.%S"))
  if not name then return nil, "cancelled" end
  name = name:gsub("[%c\t]", " "):gsub("^%s+", ""):gsub("%s+$", "")
  if name == "" then return nil, "no name given" end
  return P.savePose("spot", name, "spot '" .. name .. "'")
end}
P.entries.goSpot = {kind = "action", run = function()
  local name, why = pickSpot("Go to which spot?"); if not name then return nil, why end
  return P.loadPose("spot", name, "spot '" .. name .. "'", true)
end}
P.entries.deleteSpot = {kind = "action", run = function()
  local name, why = pickSpot("Delete which spot?"); if not name then return nil, why end
  if messageDialog("DS2 Practice Table", "Delete the spot '" .. name .. "'?", mtConfirmation, mbYes, mbNo) ~= mrYes then
    return nil, "cancelled"
  end
  P.loadPositions().spot[name] = nil
  local ok, err = P.savePositions(); if not ok then return nil, err end
  return "spot '" .. name .. "' deleted"
end}
P.entries.flipForward = {kind = "toggle", name = "nudge: forward / back flipped",
  on = function() P.flipForward = true; return true end, off = function() P.flipForward = false end}
P.entries.flipRight = {kind = "toggle", name = "nudge: left / right flipped",
  on = function() P.flipRight = true; return true end, off = function() P.flipRight = false end}
P.entries.noFallCatch = {kind = "toggle", name = "fall catch off",
  on = function() P.catchFalls, P.fallGuard = false, nil; return true end, off = function() P.catchFalls = true end}
P.entries.speech = {kind = "toggle", name = "spoken feedback",
  on = function() P.speech = true; return true end, off = function() P.speech = false end}

-- ------------------------------------------------------------------------------------- characters (tracked per load)
-- min-HP rules (as the app): can't die = the lowest HP a character can drop to set to 1, freeze HP = set to the HP it
-- has; the old floor is kept per character and put back when no rule wants it any more
function P.resetLoad()                         -- a new load or process: every character object is gone (nothing written)
  P.chars, P.charSet = {}, {}
  P.hp, P.ai, P.seen, P.history = {}, {}, {}, {}
  P.lastHit, P.lastHitT, P.lastLock, P.lastLockT, P.target, P.targetSource = nil, 0, nil, 0, nil, ""
  P.mh = {orig = {}, frozen = {}, noDeath = {}, killed = {}}
  P.scanJob, P.scanAt, P.enforceAt = nil, nil, nil
  P.setTargetSymbols(nil, nil)
end

-- "ds2pt_target" (the character) / "ds2pt_target_ai" (its ChrAi) / "ds2pt_target_net" (its animation object, last
-- attack at +50 / +54): what the Values rows read through
function P.setTargetSymbols(t, ai)
  local net = ai and P.attackFields(ai)
  for name, v in pairs({ds2pt_target = t or 0, ds2pt_target_ai = ai or 0, ds2pt_target_net = net or 0}) do
    P.sym = P.sym or {}
    if P.sym[name] ~= v then
      pcall(unregisterSymbol, name)
      pcall(registerSymbol, name, v, true)
      P.sym[name] = v
    end
  end
end

function P.desiredMin(c)
  local mh = P.mh
  if mh.killed[c] then return nil end
  if mh.frozen[c] then return mh.frozen[c] end
  if mh.noDeath[c] or P.enemiesNoDeath then return 1 end
  return nil
end

function P.applyMin(c)
  local mh = P.mh
  if not P.isChr(c) then mh.orig[c] = nil; return end
  local cur, hp = P.i32(c + P.OFF.minHp), P.i32(c + P.OFF.hp)
  if cur == nil or hp == nil then return end
  local want = P.desiredMin(c)
  if want then
    if hp <= 0 or cur == want then return end
    if mh.orig[c] == nil then mh.orig[c] = cur end
    P.write("i32", c + P.OFF.minHp, want, string.format("min HP %d -> %d (%s)", cur, want, P.nameOf(c)))
  elseif mh.orig[c] ~= nil then
    local orig = mh.orig[c]
    mh.orig[c] = nil
    if cur ~= orig then P.write("i32", c + P.OFF.minHp, orig, string.format("min HP back %d -> %d (%s)", cur, orig, P.nameOf(c))) end
  end
end

function P.enforce()
  local list, seen = {}, {}
  local function add(c) if not seen[c] then seen[c] = true; list[#list + 1] = c end end
  for c in pairs(P.mh.frozen) do add(c) end
  for c in pairs(P.mh.noDeath) do add(c) end
  for c in pairs(P.mh.orig) do add(c) end
  if P.enemiesNoDeath then for _, c in ipairs(P.chars) do add(c) end end
  for _, c in ipairs(list) do P.applyMin(c) end
end

function P.releaseMin()                        -- undo every min-HP change (switching off)
  P.enemiesNoDeath = false
  P.mh.frozen, P.mh.noDeath, P.mh.killed = {}, {}, {}
  for _, c in ipairs((function() local l = {} for c in pairs(P.mh.orig) do l[#l + 1] = c end return l end)()) do
    P.applyMin(c)
  end
end

-- the character search runs in the background (Cheat Engine's scanner, OnScanDone) every 5 s while needed: one class per scan
function P.scanStep(pc)
  local now = getTickCount()
  local job = P.scanJob
  if job then
    if job.running or P.msBusy then
      if now - job.t0 > 15000 then                -- no result: dropped; after 3 of these the search stays off
        P.scanJob, P.msBusy, P.scanDrops = nil, false, (P.scanDrops or 0) + 1
        P.log(string.format("character search gave no result in 15 s (%d time(s); last step: %s)", P.scanDrops, tostring(P.step)))
        if P.scanDrops >= 3 then
          P.scanOff = true
          P.say("enemy search switched off (no results); the target is the lock-on target only", true)
        end
      end
      return
    end
    job.step = job.step + 1
    local name = P.SCAN_CLASSES[job.step]
    if not name then P.scanJob = nil; P.scanAt = now; P.scanned(job); return end
    P.startScan(job, name)
    return
  end
  -- only while something needs it (0.2.1-dev searched all the time: the game hung on a loading screen ~1 min after it
  -- started, 10 Nov 21:20; cause not proven, the search reads ~270 MB every few seconds)
  if not (P.searchOn or P.enemiesNoDeath) then return end
  if P.scanOff or P.msBusy or (P.scanAt and now - P.scanAt < P.SCAN_MS) then return end
  if not P.checkVtables() then return end
  if not P.alloc or P.alloc.pc ~= pc then
    local lo, hi = P.allocationOf(pc)
    if not lo then return end
    P.alloc = {pc = pc, lo = lo, hi = hi}
  end
  P.scanJob = {pc = pc, step = 1, found = {}, t0 = now}
  P.startScan(P.scanJob, P.SCAN_CLASSES[1])
end

-- a NEW scanner for every scan, read and destroyed in its own OnScanDone: the pattern of Cheat Engine's own
-- autorun\monoscript.lua. (0.2-dev reused one scanner with newScan() after destroying its found list: Cheat Engine
-- "Access violation" in the first live run, 10 Nov 2026.)
function P.startScan(job, name)                  -- callers make sure no scan is running (P.msBusy)
  job.running, P.msBusy = true, true
  P.step = "character search: start " .. name
  local ms = createMemScan()
  ms.OnScanDone = function(m)
    P.step = "character search: results " .. name
    local ok, err = pcall(function()
      local fl = createFoundList(m)
      fl.initialize()
      for i = 0, fl.Count - 1 do job.found[#job.found + 1] = tonumber(fl[i], 16) end
      fl.destroy()
    end)
    if not ok then P.log("character search: " .. tostring(err)) end
    m.destroy()
    P.msBusy, job.running = false, false
    P.step = "character search: done " .. name
  end
  ms.firstScan(soExactValue, vtQword, rtRounded, P.hex(P.base + P.RVA.vt[name]), "", P.alloc.lo, P.alloc.hi,
               "", fsmAligned, "8", true, false, false, false)
end

function P.scanned(job)
  if job.pc ~= P.player then return end          -- a load happened meanwhile
  local list, set = {}, {}
  for _, a in ipairs(job.found) do
    if a ~= job.pc and not set[a] and P.saneHp(a) then set[a] = true; list[#list + 1] = a end
  end
  for c in pairs(P.charSet) do                   -- gone: forget (its object no longer exists, nothing to undo)
    if not set[c] then
      P.hp[c], P.ai[c], P.seen[c], P.history[c] = nil, nil, nil, nil
      P.mh.orig[c], P.mh.frozen[c], P.mh.noDeath[c], P.mh.killed[c] = nil, nil, nil, nil
    end
  end
  for c, ai in pairs(P.ai) do if ai == false then P.ai[c] = nil end end   -- look for a missing ChrAi again
  P.chars, P.charSet = list, set
end

function P.aiOf(c)
  local ai = P.ai[c]
  if ai == nil then ai = P.chrAi(c) or false; P.ai[c] = ai end
  return ai or nil
end

function P.pushAttack(c, id)
  local h = P.history[c] or {}
  h[#h + 1] = id
  if #h > P.HISTORY then table.remove(h, 1) end
  P.history[c] = h
end

function P.track(pc, gmi)
  local now = getTickCount()
  P.step = "track: character search"
  P.scanStep(pc)
  P.step = "track: lock-on"
  local t, route = P.lockOn(gmi, pc)
  P.step = "track: characters"
  local list = P.chars                           -- the lock-on target is watched even when the search is off
  if t and not P.charSet[t] then
    list = {t}
    for _, c in ipairs(P.chars) do list[#list + 1] = c end
  end
  for _, c in ipairs(list) do                    -- last hit (HP went down) and each AI's attack requests
    local hp = P.i32(c + P.OFF.hp)
    if hp then
      local before = P.hp[c]
      if before and hp < before then P.lastHit, P.lastHitT = c, now end
      P.hp[c] = hp
    end
    local ai = P.aiOf(c)
    local net, a50, a54 = P.attackFields(ai)    -- the animation object keeps the last attack (see P.attackFields)
    if net and a50 then
      local s = P.seen[c]
      if not s then
        P.seen[c] = {a50, a54}                     -- first look: the values there may be old, history starts after
      else
        if a50 ~= s[1] then s[1] = a50; if a50 >= 0 then P.pushAttack(c, a50) end end
        if a54 ~= s[2] then s[2] = a54; if a54 and a54 >= 0 and a54 <= 6 then P.pushAttack(c, 50 + a54) end end
      end
    end
  end
  P.step = "track: target"                       -- target: lock-on; else the later of the last lock-on and the last hit
  if t then
    P.lastLock, P.lastLockT, P.target, P.targetSource = t, now, t, route
  else
    local best, src = nil, ""
    if P.lastLock and P.isChr(P.lastLock) then best, src = P.lastLock, "last lock-on" end
    if P.lastHit and P.isChr(P.lastHit) and (not best or P.lastHitT > P.lastLockT) then best, src = P.lastHit, "last hit" end
    P.target, P.targetSource = best, src
  end
  P.step = "track: min HP"
  if not P.enforceAt or now - P.enforceAt >= P.ENFORCE_MS then P.enforceAt = now; P.enforce() end
  P.step = "track: target row"
  P.showTarget(pc)
end

function P.showTarget(pc)
  local t = P.target
  local ai = t and P.aiOf(t)
  P.setTargetSymbols(t, ai)
  local text
  if not t then
    text = (P.searchOn or P.enemiesNoDeath) and "Target: none (lock on to an enemy, or hit one)"
           or "Target: none (lock on to an enemy; 'last hit' needs Find enemies on)"
  else
    local notes = {}
    if P.mh.frozen[t] then notes[#notes + 1] = "HP frozen at " .. P.mh.frozen[t] end
    if P.mh.noDeath[t] or (P.enemiesNoDeath and not P.mh.killed[t]) then notes[#notes + 1] = "can't die" end
    local h = P.history[t] or {}
    local recent = {}
    for i = math.max(1, #h - 5), #h do recent[#recent + 1] = tostring(h[i]) end
    local d = P.distance(t, pc)
    text = string.format("Target: %s | %s, %s m | HP %s / %s%s | attacks: %s", P.nameOf(t), P.targetSource,
      d == math.huge and "?" or string.format("%.1f", d), tostring(P.i32(t + P.OFF.hp)), tostring(P.i32(t + P.OFF.maxHp)),
      #notes > 0 and (" | " .. table.concat(notes, ", ")) or "",
      #recent > 0 and table.concat(recent, ", ") or (ai and "none seen yet" or "no AI found"))
  end
  if text ~= P.targetText then
    P.targetText = text
    local r = P.rec(P.ID.target)
    if r then r.Description = text end
  end
end

P.register("track", {
  tick = function(pc, gmi) P.track(pc, gmi) end,
  load = function() P.resetLoad() end,
  process = function() P.resetLoad() end,
  release = function()
    P.releaseMin()
    P.target, P.targetText = nil, nil
    P.setTargetSymbols(nil, nil)
    local r = P.rec(P.ID.target)
    if r then r.Description = "Target" end
  end,
})

-- ---------------------------------------------------------------------------------------------- target and enemies
local function needTarget()
  local t = P.target
  if t and P.isChr(t) then return t end
  return nil, "no target (lock on to an enemy, or hit one first)"
end

local function targetAction(fn)
  return function()
    local ok, why = needOffline(); if not ok then return nil, why end
    local t; t, why = needTarget(); if not t then return nil, why end
    return fn(t)
  end
end

P.entries.targetKill = {kind = "action", run = targetAction(function(t)
  P.mh.noDeath[t], P.mh.frozen[t], P.mh.killed[t] = nil, nil, true
  P.applyMin(t)
  if (P.i32(t + P.OFF.minHp) or 0) > 0 then P.write("i32", t + P.OFF.minHp, 0, "target min HP -> 0 (kill)") end
  local ok, err = P.write("i32", t + P.OFF.hp, 0, "kill target (" .. P.nameOf(t) .. ")")
  if not ok then return nil, err end
  return "killed " .. P.nameOf(t)
end)}

local function targetHp(value)
  return targetAction(function(t)
    local hp = value
    if value == "full" then hp = math.max(P.i32(t + P.OFF.maxHp) or 0, P.i32(t + P.OFF.capHp) or 0) end
    if P.mh.frozen[t] then P.mh.frozen[t] = nil; P.applyMin(t) end
    local ok, err = P.write("i32", t + P.OFF.hp, hp, "target HP -> " .. hp)
    if not ok then return nil, err end
    return P.nameOf(t) .. ": HP " .. hp
  end)
end
P.entries.targetOneHp = {kind = "action", run = targetHp(1)}
P.entries.targetFullHp = {kind = "action", run = targetHp("full")}

P.entries.targetFreeze = {kind = "action", run = targetAction(function(t)
  if P.mh.frozen[t] then
    P.mh.frozen[t] = nil; P.applyMin(t)
    return P.nameOf(t) .. ": HP unfrozen"
  end
  local hp = P.i32(t + P.OFF.hp)
  if not hp or hp <= 0 then return nil, "the target is dead" end
  P.mh.killed[t], P.mh.frozen[t] = nil, hp
  P.applyMin(t)
  return string.format("%s: HP frozen at %d (it can't drop below that)", P.nameOf(t), hp)
end)}

P.entries.targetNoDeath = {kind = "action", run = targetAction(function(t)
  if P.mh.noDeath[t] then
    P.mh.noDeath[t] = nil; P.applyMin(t)
    return P.nameOf(t) .. ": can die again"
  end
  P.mh.killed[t], P.mh.noDeath[t] = nil, true
  P.applyMin(t)
  return P.nameOf(t) .. ": can't die"
end)}

P.entries.enemySearch = {kind = "toggle", name = "find enemies",
  on = function() P.searchOn = true; return true end,
  off = function() P.searchOn = false end}

P.entries.enemiesNoDeath = {kind = "toggle", name = "all enemies can't die (finds enemies while on)",
  on = function()
    local ok, why = needOffline(); if not ok then return nil, why end
    P.enemiesNoDeath = true
    if P.mh then P.enforce() end
    return true
  end,
  off = function()
    P.enemiesNoDeath = false
    if P.mh then P.undo("all enemies can't die", P.enforce) end
  end}

-- --------------------------------------------------------------------------------------------------------- tools
P.entries.diagnostics = {kind = "action", run = function() return P.writeDiagnostics() end, spoken = "diagnostics written"}
P.entries.folder = {kind = "action", run = function()
  local d = P.dataDir()
  shellExecute(d)
  return "opened " .. d
end, spoken = "folder opened"}

P.resetLoad()
