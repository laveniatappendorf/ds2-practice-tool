-- ======================================================================================== DS2 Practice Table: core
-- Dark Souls II: Scholar of the First Sin, Steam PC 1.0.3.0 (DarkSoulsII.exe, image size 0x1D76000).
-- Built by tools\ce_practice.py on @DATE@ (table version @VERSION@). Source: table\core.lua.
-- The shared part every entry under "DS2 Practice Table" uses:
--  * finds the game, checks its version, and checks the class (MSVC RTTI) of every object before using it
--  * the offline rule: changes only while Steam is in Offline Mode and the game has no network connection outside
--    this PC; checked when the table is ticked and again every 10 s; if a check fails, every change is undone and the
--    table switches itself off. A safety net, not a guarantee: play offline.
--  * a log of every change (address, old and new value) in Documents\DS2 Practice Table
--  * a 0.25 s timer that keeps the entries' settings applied across loading screens
-- The core itself writes nothing to the game.

DS2PT = DS2PT or {}
local P = DS2PT
P.VERSION = "@VERSION@"
P.EXE, P.IMAGE_SIZE = "DarkSoulsII.exe", 0x1D76000
-- addresses relative to the exe (1.0.3.0); "tools\ce_practice.py check" recomputes them from the exe file
P.RVA = {
  gmi = @RVA_GMI@,                          -- static pointer to GameManagerImp
  vt = {GameManagerImp = @VT_GameManagerImp@, PlayerCtrl = @VT_PlayerCtrl@, CharacterCtrl = @VT_CharacterCtrl@,
        ChrAi = @VT_ChrAi@},
  text = @RVA_TEXT@, textSize = @TEXT_SIZE@,  -- the game's code (first .text section)
  hookSite = @RVA_HOOK@,                    -- repeat-attack hook site: mov ecx,[rdi+35C] / mov r8b,1
}
P.HOOK_PATTERN = "@HOOK_PATTERN@"
P.HOOK_ORIGINAL = "8B 8F 5C 03 00 00 41 B0 01"
P.HOOK_SITE_OFFSET = 0x27
P.OFF = {player = 0xD0, param = 0x28, pos = 0x90, hp = 0x168, minHp = 0x16C, maxHp = 0x170, capHp = 0x174,
         operator = 0xE8, attack = 0x35C}
P.NORMAL_MIN_HP = -99999
P.CHR = {CharacterCtrl = true, PlayerCtrl = true}
P.TICK_MS, P.RECHECK_MS, P.NETSTAT_MS = 250, 10000, 15000
P.STATE_TEXT = {
  nogame = "no game attached (Cheat Engine: File > Open Process > DarkSoulsII.exe)",
  version = "this table is for DarkSoulsII.exe 1.0.3.0 (Scholar of the First Sin, Steam)",
  starting = "game starting",
  loading = "title screen or loading",
  ingame = "in game",
}
P.features = P.features or {}   -- name -> {release = f(), tick = f(player), load = f(state, player), process = f()}
P.accepted = P.accepted or {}   -- "net" / "steam": unknown check results you chose to carry on with (this CE session)
P.recent = P.recent or {}       -- the last 50 log lines
P.classCache = P.classCache or {}
P.gate = P.gate or {ok = false, why = "offline check not done yet"}
P.broken = P.broken or {}       -- features whose timer work stopped after repeated Cheat Engine errors (this session)

local function hex(v)
  if v == nil then return "nil" end
  return string.format("%X", v)
end
P.hex = hex

-- ------------------------------------------------------------------------------------------------- memory helpers
function P.ptr(a)                                -- a pointer stored at a, or nil if it does not look like one
  if not a then return nil end
  local v = readQword(a)
  if v and v > 0x10000 and v < 0x7fffffffffff then return v end
  return nil
end

function P.chain(a, ...)                         -- [[[a + o1] + o2] + o3]...; nil when a link is missing
  local offs = {...}
  for i = 1, #offs do
    if not a then return nil end
    a = P.ptr(a + offs[i])
  end
  return a
end

function P.i32(a) if a then return readInteger(a, true) end end
function P.f32(a) if a then return readFloat(a) end end

function P.inModule(a)
  return P.base ~= nil and a ~= nil and a >= P.base and a < P.base + P.IMAGE_SIZE
end

function P.classOfVtable(vt)                     -- "PlayerCtrl" etc. from MSVC RTTI, or nil
  if not P.inModule(vt) then return nil end
  local c = P.classCache[vt]
  if c ~= nil then return c or nil end
  local name = false
  local col = P.ptr(vt - 8)                      -- complete object locator {1, 0, 0, type descriptor RVA, ...}
  if col and P.inModule(col) and readInteger(col) == 1 then
    local td = readInteger(col + 0xC)
    local raw = td and readString(P.base + td + 0x10, 120)
    if raw and raw ~= "" then name = raw:match("^%.%?AV(.+)@@$") or raw end
  end
  P.classCache[vt] = name
  return name or nil
end

function P.className(obj) return P.classOfVtable(P.ptr(obj)) end

function P.isChr(obj)
  local c = obj and P.className(obj)
  return c ~= nil and P.CHR[c] == true
end

-- ------------------------------------------------------------------------------------------------ game and state
function P.process()                             -- the exe's base in the opened process, or nil and "nogame" / "version"
  local pid = getOpenedProcessID()
  if not pid or pid == 0 then return nil, "nogame" end
  local b = getAddressSafe(P.EXE)
  if not b then return nil, "nogame" end
  if getModuleSize(P.EXE) ~= P.IMAGE_SIZE then return nil, "version" end
  if pid ~= P.pid or b ~= P.base then P.newProcess(pid, b) end
  return b
end

function P.newProcess(pid, b)                    -- a different game process: old pointers and the old check are void
  local had = P.pid ~= nil
  P.pid, P.base, P.classCache, P.vtCheck, P.alloc = pid, b, {}, nil, nil
  P.state, P.player = nil, nil
  P.gate = {ok = false, why = "offline check not done yet"}
  P.cancelCheck()
  if had then
    P.log(string.format("a different game process (pid %d): settings for the old one dropped; checking offline again", pid))
    P.forEach("process")
  end
end

function P.status()                              -- state, player PlayerCtrl, GameManagerImp
  local b, why = P.process()
  if not b then return why end
  local gmi = P.ptr(b + P.RVA.gmi)
  if not gmi or P.className(gmi) ~= "GameManagerImp" then return "starting" end
  local pc = P.ptr(gmi + P.OFF.player)
  if not pc or P.className(pc) ~= "PlayerCtrl" then return "loading", nil, gmi end
  return "ingame", pc, gmi
end

function P.checkVtables()                        -- the class vtables at their expected places (for the character search)
  if P.vtCheck then return P.vtCheck.ok, P.vtCheck.why end
  local bad = {}
  for name, rva in pairs(P.RVA.vt) do
    if P.classOfVtable(P.base + rva) ~= name then bad[#bad + 1] = name end
  end
  table.sort(bad)
  P.vtCheck = {ok = #bad == 0, why = #bad == 0 and "ok" or ("not found where expected: " .. table.concat(bad, ", "))}
  return P.vtCheck.ok, P.vtCheck.why
end

-- ------------------------------------------------------------------------------------------- characters and target
function P.chrAi(c)                              -- ChrAi [[[chr + E8] + 18] + 20] (community table), class-checked
  local ai = P.chain(c, P.OFF.operator, 0x18, 0x20)
  if ai and P.className(ai) == "ChrAi" then return ai end
  return nil
end

-- the character the player is locked on to: the camera's lock-on target, GameManagerImp +20 CameraManager -> +28
-- IngameCameraOperator -> +B0 -> +18 ExFollowCameraOperator -> +C0 (community table "Targeted Entity Info"; live
-- 10 Nov). The community table's second route (PlayerCtrl +E8 -> +18 -> +28 -> +90 -> +38) never worked live: dropped.
function P.lockOn(gmi, pc)
  if not pc then return nil end
  local a = P.chain(gmi, 0x20, 0x28, 0xB0, 0x18, 0xC0)
  if a and a ~= pc and P.isChr(a) then return a, "lock-on" end
  return nil
end

-- the attack an AI asked for last. ChrAi +35C is only a hand-off slot (the AI command writes it, the ChrAi update at
-- exe 0x140427813 consumes it and it reads -1 the rest of the time: live 10 Nov); the update copies the id into the
-- animation object [ChrAi + 40]: +50 for most ids, +54 (as id - 50) for ids 50-56. Returns the object, +50, +54.
function P.attackFields(ai)
  local net = ai and P.ptr(ai + 0x40)
  if not net then return nil end
  return net, P.i32(net + 0x50), P.i32(net + 0x54)
end

function P.mapId(gmi)                            -- an id of the map the player stands in, or nil
  local w = P.chain(gmi, 0x38, 0x8)
  if not w then return nil end
  local cur = P.i32(w + 0x30)
  if not cur or cur < 0 or cur > 64 then return nil end
  local slot = P.ptr(w + 0x38 + 8 * cur)
  return slot and readInteger(slot + 8)
end

function P.saneHp(c)
  local hp, max, cap = P.i32(c + P.OFF.hp), P.i32(c + P.OFF.maxHp), P.i32(c + P.OFF.capHp)
  return hp ~= nil and max ~= nil and cap ~= nil and max > 0 and max < 10000000 and cap >= 0
         and hp <= math.max(max, cap) + 1 and hp > -1000000
end

function P.allocationOf(a)                       -- first and end address of the memory block (allocation) holding a
  local regions = enumMemoryRegions()
  local ab
  for i = 1, #regions do
    local r = regions[i]
    if a >= r.BaseAddress and a < r.BaseAddress + r.RegionSize then ab = r.AllocationBase; break end
  end
  if not ab or ab == 0 then return nil end
  local lo, hi
  for i = 1, #regions do
    local r = regions[i]
    if r.AllocationBase == ab then
      if not lo or r.BaseAddress < lo then lo = r.BaseAddress end
      if not hi or r.BaseAddress + r.RegionSize > hi then hi = r.BaseAddress + r.RegionSize end
    end
  end
  return lo, hi
end

function P.scan(vartype, value, lo, hi, align)   -- addresses in [lo, hi) holding value, by Cheat Engine's own scanner
  local ms = createMemScan()
  local alignType, alignParam = fsmNotAligned, "1"
  if align and align > 1 then alignType, alignParam = fsmAligned, tostring(align) end
  ms.firstScan(soExactValue, vartype, rtRounded, value, "", lo, hi, "", alignType, alignParam,
               true, false, false, false)
  ms.waitTillDone()                              -- as Cheat Engine's own autorun\monoscript.lua
  local fl = createFoundList(ms)
  fl.initialize()
  local out = {}
  for i = 0, fl.Count - 1 do out[#out + 1] = tonumber(fl[i], 16) end
  fl.destroy(); ms.destroy()
  return out
end

-- every live character in the player's memory block, the player left out: a search for the CharacterCtrl / PlayerCtrl
-- vtables (a destroyed object's vtable has been reset to a base class, so a match is alive), each with a sane HP block
function P.characters(pc)
  if not pc then return nil, "not in game" end
  local ok, why = P.checkVtables()
  if not ok then return nil, why end
  if not P.alloc or P.alloc.pc ~= pc then
    local lo, hi = P.allocationOf(pc)
    if not lo then return nil, "the player's memory block was not found" end
    P.alloc = {pc = pc, lo = lo, hi = hi}
  end
  local found, seen = {}, {}
  for _, name in ipairs({"CharacterCtrl", "PlayerCtrl"}) do
    for _, a in ipairs(P.scan(vtQword, hex(P.base + P.RVA.vt[name]), P.alloc.lo, P.alloc.hi, 8)) do
      if a ~= pc and not seen[a] and P.saneHp(a) then seen[a] = true; found[#found + 1] = a end
    end
  end
  return found
end

function P.distance(a, b)                        -- metres between two characters (transform translation at +0x90)
  local ax, ay, az = P.f32(a + P.OFF.pos), P.f32(a + P.OFF.pos + 4), P.f32(a + P.OFF.pos + 8)
  local bx, by, bz = P.f32(b + P.OFF.pos), P.f32(b + P.OFF.pos + 4), P.f32(b + P.OFF.pos + 8)
  if not (ax and ay and az and bx and by and bz) then return math.huge end
  return math.sqrt((ax - bx) ^ 2 + (ay - by) ^ 2 + (az - bz) ^ 2)
end

-- ---------------------------------------------------------------------------------------------------- offline rule
function P.checkFiles()
  local dir = os.getenv("TEMP") or getCheatEngineDir()
  return dir .. "\\DS2PracticeTable_check.txt", dir .. "\\DS2PracticeTable_check.tmp"
end

function P.startCheck()                          -- starts one check in the background (a hidden cmd)
  if P.check then return end
  local out, tmp = P.checkFiles()
  os.remove(out); os.remove(tmp)
  -- netstat = the game's TCP connections, then where Steam is installed (for its Offline Mode setting); the file
  -- appears (by rename) only once both have finished
  shellExecute("cmd.exe", string.format(
    '/c (netstat -ano & echo ::steam:: & reg query HKCU\\Software\\Valve\\Steam /v SteamPath) > "%s" 2>nul & move /y "%s" "%s" > nul',
    tmp, tmp, out), nil, 0)
  P.check = {out = out, tmp = tmp, t0 = getTickCount(), pid = getOpenedProcessID()}
end

function P.cancelCheck()
  if P.check then os.remove(P.check.out); os.remove(P.check.tmp); P.check = nil end
end

function P.pollCheck()                           -- a finished check's result; nil while it runs (or if it was void)
  local c = P.check
  if not c then return nil end
  local f = io.open(c.out, "r")
  local text
  if f then
    text = f:read("a"); f:close(); os.remove(c.out)
  elseif getTickCount() - c.t0 < P.NETSTAT_MS then
    return nil
  end
  P.check = nil
  if c.pid ~= getOpenedProcessID() then return nil end      -- a check of a process we have left
  return P.parseCheck(text, c.pid)
end

function P.parseLoginUsers(text)                 -- WantsOfflineMode of the most recent Steam account (else the first)
  local first = nil
  for body in text:gmatch('"%d%d%d%d%d%d%d%d%d%d+"%s*(%b{})') do
    local v = body:match('"WantsOfflineMode"%s+"(%d)"')
    local val = nil
    if v then val = (v == "1") end
    if first == nil then first = val end
    if body:match('"MostRecent"%s+"1"') then return val end
  end
  return first
end

function P.steamOfflineSetting(path)             -- true / false / nil (not found)
  local f = io.open(path:gsub("/", "\\") .. "\\config\\loginusers.vdf", "r")
  if not f then return nil end
  local text = f:read("a"); f:close()
  return P.parseLoginUsers(text)
end

function P.parseCheck(text, pid)                 -- {conns = {...} (nil = no answer), steam = true / false / nil}
  if not text then return {} end
  local net, reg = text:match("^(.-)::steam::(.*)$")
  net = net or text
  local conns, tcpLines = {}, 0
  for line in net:gmatch("[^\r\n]+") do          -- TCP  local  remote  state  pid (the state may be translated)
    local remote, owner = line:match("^%s*TCP%s+%S+%s+(%S+)%s+%S+%s+(%d+)%s*$")
    if remote then
      tcpLines = tcpLines + 1
      if tonumber(owner) == pid then
        local host = remote:match("^%[(.*)%]:%d+$") or remote:match("^(.*):%d+$") or remote
        if not (host:match("^127%.") or host == "0.0.0.0" or host == "::" or host == "::1" or host == "*") then
          conns[#conns + 1] = remote
        end
      end
    end
  end
  local res = {conns = tcpLines > 0 and conns or nil}  -- no TCP line at all = netstat did not really answer
  local path = reg and reg:match("SteamPath%s+REG_%w+%s+([^\r\n]+)")
  if path then
    path = path:gsub("%s+$", "")
    res.steamPath = path
    res.steam = P.steamOfflineSetting(path)
  end
  return res
end

function P.verdict(res)                          -- ok (true / false / nil = unknown), why, unknown kind
  if res.conns == nil then return nil, "the network check gave no answer", "net" end
  if #res.conns > 0 then
    return false, string.format("the game has %d network connection(s) outside this PC, e.g. %s", #res.conns, res.conns[1])
  end
  if res.steam == false then return false, "Steam is not in Offline Mode" end
  if res.steam == nil then return nil, "Steam's Offline Mode setting was not found", "steam" end
  return true, "offline"
end

P.QUESTION = {
  net = "Could not look at the game's network connections (the check gave no answer).",
  steam = "Could not read Steam's Offline Mode setting (Steam\\config\\loginusers.vdf).",
}

function P.applyCheck(res, interactive)          -- interactive = the first check when the table is ticked
  local ok, why, unknown = P.verdict(res)
  local was = P.gate.ok
  if ok == nil then
    if P.accepted[unknown] then
      ok, why = true, "offline (" .. why .. "; carrying on as you chose)"
    elseif interactive then
      if messageDialog("DS2 Practice Table", P.QUESTION[unknown] .. "\n\nThis table is for offline play only: Steam in "
          .. "Offline Mode. Carry on if that is how you play?", mtWarning, mbYes, mbNo) == mrYes then
        P.accepted[unknown] = true
        ok, why = true, "offline (" .. why .. "; carrying on as you chose)"
      else
        ok, why = false, "cancelled (" .. why .. ")"
      end
    elseif unknown == "net" and was and (P.misses or 0) < 2 then
      P.misses = (P.misses or 0) + 1                    -- a slow netstat now and then: keep the last good result
      P.log("offline re-check gave no answer (" .. P.misses .. " in a row): keeping the last result")
      P.gate.at = getTickCount()
      return true, P.gate.why
    else
      ok = false
    end
  end
  P.misses = 0
  P.gate = {ok = ok, why = why, at = getTickCount(), time = os.date("%H:%M:%S")}
  if ok and not was then P.log("offline check passed, changes allowed: " .. why) end
  if was and not ok then P.lockdown(why) end
  return ok, why
end

function P.lockdown(why)                         -- a re-check failed: undo everything, switch the table off
  P.log("offline check failed (" .. why .. "): undoing every change, switching the table off")
  P.releaseAll()
  P.stopReason = "not offline: " .. why
  local m = P.memrec
  if m then
    createTimer(100, function()
      m.Active = false
      showMessage("DS2 Practice Table switched itself off: " .. why .. ".\n\nEvery change it made was undone. Play "
        .. "offline (Steam in Offline Mode), then tick it again.")
    end)
  end
end

-- ------------------------------------------------------------------------------------------------- writes and log
function P.canWrite()
  if P.pid == nil or P.pid ~= getOpenedProcessID() then return false end
  return P.undoing or (P.on and P.gate.ok)
end

local function readAs(isFloat, a)
  if isFloat then return readFloat(a) end
  return readInteger(a, true)
end

-- the one way entries change the game: refused unless the offline rule holds (undo is allowed while switching off);
-- unchanged values are not written; every write is logged with the old value
function P.write(kind, addr, value, label)
  if not P.canWrite() then return nil, "no changes while not offline (" .. tostring(P.gate.why) .. ")" end
  if not addr then return nil, label .. ": no address" end
  local isFloat = kind == "f32"
  local old = readAs(isFloat, addr)
  if old == nil then return nil, label .. ": can't read " .. hex(addr) end
  if old == value then return true end
  if isFloat then writeFloat(addr, value) else writeInteger(addr, value) end
  local now = readAs(isFloat, addr)
  local same = now ~= nil and (now == value or (isFloat and math.abs(now - value) <= 1e-4 * math.max(1, math.abs(value))))
  P.log(string.format("%s: %s %s -> %s%s", label, hex(addr), tostring(old), tostring(value),
    same and "" or (" (FAILED: reads " .. tostring(now) .. ")")))
  if not same then return nil, label .. ": the write did not take" end
  return true
end

function P.readFloats(a, n)                     -- n floats from a, or nil if any can't be read
  local t = {}
  for i = 0, n - 1 do
    local v = P.f32(a + 4 * i)
    if v == nil then return nil end
    t[#t + 1] = v
  end
  return t
end

-- several floats in a row (a position, a facing); one log line, or none when quiet (the caller logs a summary).
-- live = values the game itself keeps changing (physics position, velocity, facing): success = Cheat Engine's write
-- succeeded, no read-back (live 10 Nov: the body moved between write and check, so good teleports "FAILED" and stopped
-- half-way)
function P.writeFloats(addr, vals, label, quiet, live)
  if not P.canWrite() then return nil, "no changes while not offline (" .. tostring(P.gate.why) .. ")" end
  local old = addr and P.readFloats(addr, #vals)
  if not old then return nil, label .. ": can't read " .. hex(addr) end
  local wrote = true
  for i, v in ipairs(vals) do
    if writeFloat(addr + 4 * (i - 1), v) == false then wrote = false end
  end
  local same = wrote
  if same and not live then
    local now = P.readFloats(addr, #vals)
    same = now ~= nil
    for i, v in ipairs(vals) do
      if same and math.abs(now[i] - v) > 1e-3 * math.max(1, math.abs(v)) then same = false end
    end
  end
  if not quiet or not same then
    local function list(t) local s = {} for i = 1, #t do s[i] = string.format("%.3f", t[i]) end return table.concat(s, ", ") end
    P.log(string.format("%s: %s (%s) -> (%s)%s", label, hex(addr), list(old), list(vals), same and "" or " FAILED"))
  end
  if not same then return nil, label .. ": the write did not take" end
  return true
end

function P.dirExists(dir)
  local probe = dir .. "\\.ds2pt-probe"
  local f = io.open(probe, "w")
  if not f then return false end
  f:close(); os.remove(probe)
  return true
end

function P.dataDir()                             -- Documents\DS2 Practice Table (made on first use)
  if P.dir then return P.dir end
  local docs = (getUserDocumentsPath and getUserDocumentsPath()) or os.getenv("USERPROFILE") or getCheatEngineDir()
  docs = docs:gsub("[\\/]+$", "")
  local dir = docs .. "\\DS2 Practice Table"
  if not P.dirExists(dir) then
    shellExecute("cmd.exe", string.format('/c mkdir "%s"', dir), nil, 0)
    local t0 = getTickCount()
    while not P.dirExists(dir) and getTickCount() - t0 < 3000 do sleep(50) end
  end
  if not P.dirExists(dir) then dir = docs end
  P.dir = dir
  return dir
end

function P.log(text)
  local line = os.date("%Y-%m-%d %H:%M:%S  ") .. text
  P.recent[#P.recent + 1] = line
  if #P.recent > 50 then table.remove(P.recent, 1) end
  local ok, f = pcall(io.open, P.dataDir() .. "\\log-" .. os.date("%Y-%m-%d") .. ".txt", "a")
  if ok and f then f:write(line, "\n"); f:close() end
end

-- -------------------------------------------------------------------------------------- entries (features) and timer
function P.register(name, f) P.features[name] = f end

function P.undo(name, fn)
  P.undoing = true
  local ok, e = pcall(fn)
  P.undoing = false
  if not ok then P.log(name .. ": undo failed: " .. tostring(e)) end
end

function P.unregister(name)
  local f = P.features[name]
  P.features[name] = nil
  if f and f.release then P.undo(name, f.release) end
end

function P.releaseAll()
  for name, f in pairs(P.features) do
    if f.release then P.undo(name, f.release) end
  end
end

function P.forEach(event, ...)
  for name, f in pairs(P.features) do
    if f[event] and not (event == "tick" and P.broken[name]) then
      P.step, P.stepFeature = name .. " (" .. event .. ")", name
      local ok, e = pcall(f[event], ...)
      if not ok then P.log(name .. " (" .. event .. "): " .. tostring(e)) end
    end
  end
  P.stepFeature = nil
end

function P.describe()
  if not P.memrec then return end
  local gate = "NO CHANGES: " .. tostring(P.gate.why)
  if P.gate.ok then gate = tostring(P.gate.why) .. ", checked " .. tostring(P.gate.time) end
  local text = string.format("DS2 Practice Table: ON | %s | %s", P.STATE_TEXT[P.state] or "?", gate)
  if text ~= P.lastDesc then P.memrec.Description = text; P.lastDesc = text end
end

function P.tickBody()
  P.step = "game state"
  local st, pc, gmi = P.status()
  P.gmi = gmi
  if st ~= P.state or pc ~= P.player then
    local before = P.state
    P.state, P.player = st, pc
    if before == "ingame" or st == "ingame" then P.forEach("load", st, pc) end   -- the last load's objects are gone
  end
  if P.base then
    P.step = "offline check"
    local res = P.pollCheck()
    if res then
      P.applyCheck(res, false)
    elseif not P.check and (not P.gate.at or getTickCount() - P.gate.at >= P.RECHECK_MS) then
      P.startCheck()
    end
  end
  if P.on and P.gate.ok and st == "ingame" then P.forEach("tick", pc, gmi) end
  P.step = "description"
  P.describe()
  P.step = "idle"
end

-- an error inside Cheat Engine itself (e.g. "Access violation" in the Lua Engine window) can skip the rest of a timer
-- run, past pcall: the next run notices, logs the last step reached, and after 3 such stops in one feature switches
-- that feature's timer work off for this session instead of freezing the whole table
function P.recoverStuck()
  local step, feat = tostring(P.step), P.stepFeature
  P.stuck = P.stuck or {}
  P.stuck[step] = (P.stuck[step] or 0) + 1
  P.log(string.format("the timer's last run stopped part-way (a Cheat Engine error; last step: %s; %d time(s))",
    step, P.stuck[step]))
  if feat and P.stuck[step] >= 3 and not P.broken[feat] then
    P.broken[feat] = true
    P.log("switched off for this session after repeated errors: " .. feat)
    if P.say then P.say("switched off after repeated errors: " .. feat .. " (see the log)", true) end
  end
  P.busy, P.stepFeature = false, nil
end

function P.tick()
  if not P.on then return end
  if P.busy then
    if getTickCount() - (P.busyAt or 0) < 2000 then return end
    P.recoverStuck()
  end
  P.busy, P.busyAt = true, getTickCount()
  local ok, e = pcall(P.tickBody)
  P.busy = false
  if not ok then
    P.tickErrors = (P.tickErrors or 0) + 1
    if P.tickErrors <= 5 then P.log("timer error (" .. tostring(P.step) .. "): " .. tostring(e)) end
  end
end

function P.start(memrec)                         -- the "DS2 Practice Table" entry ticked
  P.memrec, P.lastDesc = memrec, nil
  local st = P.status()
  if st == "nogame" or st == "version" then return nil, P.STATE_TEXT[st] end
  P.cancelCheck()
  P.startCheck()                                 -- the first check waits for its answer (later ones run in the background)
  local res
  while P.check do
    sleep(100)
    res = P.pollCheck()
  end
  if not res then return nil, "the game changed during the offline check" end
  P.gate.ok = false
  local ok, why = P.applyCheck(res, true)
  if not ok then return nil, why end
  P.on, P.stopReason, P.tickErrors, P.busy, P.broken, P.stuck = true, nil, 0, false, {}, {}
  if P.timer then P.timer.destroy() end
  P.timer = createTimer(nil, false)
  P.timer.Interval = P.TICK_MS
  P.timer.OnTimer = function() P.tick() end
  P.timer.Enabled = true
  P.log(string.format("table on (version %s, pid %d): %s; %s", P.VERSION, P.pid, P.STATE_TEXT[st], why))
  P.tick()
  return true
end

function P.stop()                                -- the entry unticked (by you, or by a failed re-check)
  P.releaseAll()
  if P.timer then P.timer.destroy(); P.timer = nil end
  P.cancelCheck()
  if P.on then P.log("table off" .. (P.stopReason and (" (" .. P.stopReason .. ")") or "")) end
  P.on = false
end

-- one-shot entries: run fn, show the result in the entry's description and the Messages row (spoken if that is on),
-- untick the entry again
function P.action(memrec, label, fn, spoken)
  local ok, res, why = pcall(fn)
  local text
  if not ok then text = "error: " .. tostring(res)
  elseif res then text = tostring(res)
  else text = "not done: " .. tostring(why) end
  memrec.Description = string.format("%s  [%s %s]", label, os.date("%H:%M:%S"), text)
  if P.say then P.say((ok and res and spoken) or text, not (ok and res)) end
  if not ok then P.log(label .. ": " .. text) end
  createTimer(100, function() memrec.Active = false end)
  return ok and res
end
