-- starts bss in every clone by itself. delta runs what lies in its Autoexecute folder each time a game has loaded.
-- it does what the line in the readme of bss does: fetch the starter from github and run it. and besides that
--   it tries again when github or the game's data isn't there yet,
--   it writes down how this account is doing (presence.json and autoexec-status.json in the account's own folder) for bss on this phone,
--   an account that was farming when the game was lost goes on farming after bss on this phone has brought it back.
-- the question about the recordings and the login with discord are the starter's, and nobody answers them but you.
local MAIN, GAME = 1537690962, 601130232
local HUB, ROUND, LOBBY = 15579077077, 17579225831, 17579226768
local STARTER = "https://raw.githubusercontent.com/adorablewhale/bss-public/main/loader.luau"
local PLACES = { [HUB] = "Hive Hub", [ROUND] = "Classic Minigame", [LOBBY] = "Retro Challenge Lobby" }
if game.PlaceId ~= MAIN and game.GameId ~= GAME then return end

local other = _G.BSSAndroid
if type(other) == "table" and not other.quiet and os.time() - (tonumber(other.at) or 0) < 30 then return end -- the first one still works
local me = { at = os.time(), state = "waiting", detail = "", trips = true, rounds = true } -- trips: it starts the script in the hive hub too (src/hub.lua Tr.Home
-- asks for that). rounds: in a round of the retro swarm challenge as well, and it walks through the lobby there (src/brick.lua T.Home)
_G.BSSAndroid = me

if not game:IsLoaded() then game.Loaded:Wait() end
local Players, Http, Teleport = game:GetService("Players"), game:GetService("HttpService"), game:GetService("TeleportService")
while not Players.LocalPlayer do task.wait(0.25) end
local player = Players.LocalPlayer
local root = "bss-public-" .. tostring(player.UserId) -- where the starter keeps this account's files too: every account has its own

-- the game is always the active window here
if type(isrbxactive) ~= "function" and type(isgameactive) ~= "function" then
    isrbxactive = function() return true end
end

local function put(name, value)
    pcall(function()
        if not isfolder(root) then makefolder(root) end
        writefile(root .. "/" .. name, type(value) == "string" and value or Http:JSONEncode(value))
    end)
end
local function read(name)
    local ok, value = pcall(function() return Http:JSONDecode(readfile(root .. "/" .. name)) end)
    return ok and type(value) == "table" and value or nil
end
local function manager()
    local m = _G.BSSManager
    return type(m) == "table" and m.alive == true and m.ready == true and type(m.state) == "table" and m or nil
end
local function status(state, detail)
    me.state, me.detail = state, tostring(detail or ""):gsub("https?://%S+", "[link]"):sub(1, 600)
    put("autoexec-status.json", { state = state, detail = me.detail, utc = os.time(), place = game.PlaceId, version = manager() and _G.BSSManager.version or "" })
end

-- does bss on this phone look after this account right now? it says so every few seconds
local function managed()
    local s = read("studio-status.json")
    if not s or s.backend ~= "bss-android" or math.abs(os.time() - (tonumber(s.utc) or 0)) > 60 then return false end
    for _, a in ipairs(type(s.accounts) == "table" and s.accounts or {}) do
        if tonumber(a.userId) == player.UserId then return a.recoveryArmed == true end
    end
    return false
end

-- the window a kicked player looks at, or nil
local function lost()
    local ok, prompt = pcall(function() return game:GetService("CoreGui").RobloxPromptGui.promptOverlay:FindFirstChild("ErrorPrompt") end)
    if ok and prompt and prompt.Visible then
        local texts = {}
        for _, label in ipairs(prompt:GetDescendants()) do
            if label:IsA("TextLabel") and label.Text ~= "" then texts[#texts + 1] = label.Text end
        end
        return { code = table.concat(texts, " "):match("[Cc]ode:?%s*(%d+)") }
    end
    local m = _G.BSSManager
    local info = type(m) == "table" and m.alive == true and m.lastDisconnect
    return type(info) == "table" and { code = info.code } or nil
end

-- the script goes to the hive hub or into the retro swarm challenge by itself when it pays, and writes down where to and until when it may stay (src/hub.lua,
-- src/brick.lua). somebody who walks in there by hand has no such note
local GOES = { [HUB] = "hub", [ROUND] = "brick", [LOBBY] = "brick" }
local function trip()
    local t = GOES[game.PlaceId] and read("hub-trip.json")
    return t and (t.to == "brick" and "brick" or "hub") == GOES[game.PlaceId] and (tonumber(t.untilUtc) or 0) > os.time() and t or nil
end
local sent = trip() ~= nil

-- the starter's own two windows
local function question()
    for _, where in ipairs({ function() return gethui() end, function() return game:GetService("CoreGui") end, function() return player:FindFirstChild("PlayerGui") end }) do
        local ok, name = pcall(function()
            local gui = where()
            return gui:FindFirstChild("BSSConsentModal") and "consent" or gui:FindFirstChild("BSSLogin") and "login"
        end)
        if ok and name then return name end
    end
end
local ASKS = {
    consent = "waits for you: bss asks about its recordings. answer on the helper's page or in the game's window",
    login = "waits for you: log in with discord, with the button on the helper's page or the link in the game's window",
}

-- was it farming? the script keeps that itself (state.json), but a fresh start of it writes a no there: so it is read now, before the starter runs.
-- android.json says when that was. a no counts only when it stays: an update stops the script for a moment as well
local kept, paused = read("android.json") or {}, 0
do
    local last = read("state.json")
    if last and type(last.desiredRunning) == "boolean" then kept.farming = last.desiredRunning end
end
local function remember(farming, version)
    paused = farming and 0 or paused + 1
    if not farming and (paused < 3 or kept.farming ~= true) then return end
    if farming and kept.farming == true and os.time() - (tonumber(kept.at) or 0) < 60 then return end
    kept = { farming = farming, at = os.time(), version = version }
    put("android.json", kept)
end

local arrived, stuck = os.clock(), os.clock()
local function presence()
    local m, gone, asks = manager(), lost(), question()
    local away = game.PlaceId ~= MAIN and (PLACES[game.PlaceId] or "another place of the game") or nil
    if m or asks or away or me.state == "needs you" then stuck = os.clock() end
    if m then me.quiet = nil end -- started by hand after all
    if asks and not m then
        if me.state ~= "needs you" or me.detail ~= ASKS[asks] then status("needs you", ASKS[asks]) end -- the login comes right behind the first question
    elseif me.state == "needs you" and me.detail ~= me.told then
        status(me.told and "needs you" or "starting", me.told)
    end
    -- nothing of it moves any more: bss on this phone takes silence for a lost game and joins again
    if me.quiet or not gone and os.clock() - stuck > ((me.state == "ready" or me.state == "partial") and 180 or 600) then return end
    me.at = os.time()
    local over
    if away then
        -- an account that was farming is fetched after a moment, somebody who went there to play is left alone for half an hour. on a trip of its own it stays
        -- as long as the script says, and not when the script does not come up there
        local wait = (kept.farming == true and managed()) and 20 or 1800
        if sent then over = not trip() or not m and game.PlaceId ~= LOBBY and os.clock() - arrived > 300 else over = os.clock() - arrived > wait end
    end
    local p = {
        utc = DateTime.now().UnixTimestampMillis / 1000, userId = player.UserId, name = player.Name, jobId = game.JobId, root = root, edition = "public",
        placeId = away and not over and MAIN or game.PlaceId, visiting = away and not over and away or nil, wrongPlace = over and away or nil, tripOver = over or nil,
        disconnected = gone ~= nil or over == true, code = gone and gone.code or nil,
        running = false, safe = false, loading = m == nil and not away or nil,
        doing = not m and not away and me.detail ~= "" and me.detail or nil,
        asks = asks, -- "consent" or "login" while that window of the starter is open: the helper's page shows it as well
    }
    pcall(function() p.honey = player.CoreStats.Honey.Value end)
    pcall(function() p.memoryMb = math.floor(game:GetService("Stats"):GetTotalMemoryUsageMb()) end)
    if m then
        local s = m.state
        p.version, p.running, p.phase, p.job, p.field, p.doing = m.version, s.enabled == true, s.phase, s.job, s.field, s.current
        p.safe = not m.busy and not m.activeCommand and not s.job and s.phase ~= "converting"
        if not gone and (not away or sent) then remember(s.desiredRunning == true or s.enabled == true, m.version) end
        -- `teleporting`: the script is on it by itself, and bss on this phone keeps off for up to three minutes (LEFT_WAIT). newer scripts leave the rejoin to bss
        -- on this phone and say so with `refused`, older ones when roblox lets nobody in that way, as with private servers. then it steps in at once
        local r = m.Reconnect
        local on = type(m.Get) ~= "function" or m.Get("misc.autorejoin2") == true
        if gone and type(r) == "table" and r.pending == true and not r.refused and on then p.teleporting = { place = MAIN, tries = r.attempts } end
    end
    if game.PlaceId == LOBBY and sent and not gone and not over and kept.farming == true then remember(true, kept.version) end -- no script here that says so
    put("presence.json", p)
end
task.spawn(function()
    while _G.BSSAndroid == me do
        pcall(presence)
        task.wait(5)
    end
end)
if game.PlaceId ~= MAIN and not sent then return status("away", PLACES[game.PlaceId]) end -- bss only plays in the main place, and elsewhere when it went there itself
if game.PlaceId == LOBBY then
    -- none of the game's modules are here, so the script can't run: it left its walk to a pad in the account's folder (src/brick.lua T.Go), and the round begins from there
    local ok, err = pcall(function() return assert(loadstring(readfile(root .. "/brick-lobby.lua"), "@brick-lobby")) end)
    if ok then
        status("ready", "walks to a pad")
        task.spawn(err, {}, function() return _G.BSSAndroid == me and trip() ~= nil end)
    else
        -- it can't play here: the trip is over, and bss on this phone fetches the account at once
        local t = read("hub-trip.json")
        if t then t.untilUtc = 0; put("hub-trip.json", t) end
        status("failed", "the walk through the lobby: " .. tostring(err))
    end
    return
end

-- after a rejoin the public script comes up paused. it takes this note as the word of its own rejoin and then asks its settings (extras, auto rejoin)
local function resume()
    if kept.farming ~= true or os.time() - (tonumber(kept.at) or 0) > 3600 or not managed() then return end
    local ok, own = pcall(function() return Teleport:GetTeleportSetting("BSSReconnect") end)
    if ok and type(own) == "table" and os.time() - (tonumber(own.at) or 0) < 600 then return end -- the script has rejoined by itself and brings its own
    _G.BSSReconnectHandoff = { reconnect = true, resume = true, destination = "Public server", root = root, userId = player.UserId, placeId = game.PlaceId, from = kept.version, at = os.time() }
end

local function starter()
    local ok, text = pcall(function() return game:HttpGet(STARTER) end)
    if ok and type(text) == "string" and #text > 5000 and text:find("bss", 1, true) then
        local run, why = loadstring(text, "@bss-starter")
        if run then put("starter.lua", text); return run end
        return nil, "the starter came broken: " .. tostring(why)
    end
    -- github is away: the one from the last time still finds the script that ran here
    local had, old = pcall(readfile, root .. "/starter.lua")
    local run = had and type(old) == "string" and #old > 5000 and loadstring(old, "@bss-starter")
    if run then return run end
    return nil, "github doesn't answer"
end

-- the starter says what is wrong with warn(). it hears its own warn here, everything else stays what it is
local said
local function run(chunk)
    said = nil
    pcall(function()
        local env = getfenv(chunk)
        setfenv(chunk, setmetatable({ warn = function(text, ...)
            local words = tostring(text):match("^bss loader: (.+)")
            if words and not words:find("^logged in") then said = words end
            return warn(text, ...)
        end }, { __index = env }))
    end)
    local ok, err = pcall(chunk)
    if not ok then return tostring(err) end
    for _ = 1, 40 do
        if manager() or said then break end
        task.wait(0.5)
    end
    return said or "the script did not become ready"
end

status("waiting", "for the game's data")
local untilAt = os.clock() + 240 -- several games that start at once on one phone take their time
while os.clock() < untilAt and not manager() do
    if player:FindFirstChild("CoreStats") and game:GetService("ReplicatedStorage"):FindFirstChild("ClientStatCache") then break end
    task.wait(0.5)
end

local why
for try, wait in ipairs({ 10, 30, 60, 120, 240, 0 }) do
    if manager() or _G.BSSAndroid ~= me then break end
    local chunk
    chunk, why = starter()
    if chunk then
        resume()
        status("starting", "try " .. try)
        me.again = wait > 0 or managed() -- the starter says "it tries again by itself" only when that is so: here, or because bss on this phone joins again
        why = run(chunk)
        me.again = nil
        if manager() then break end
        if why:find("^closed") or why:find("this executor", 1, true) then
            -- a person's no, or a delta that can't: starting it again and again helps nobody
            status("needs you", why:find("^closed") and "you closed the window of bss. start this clone again and it asks again" or why)
            me.told = me.detail
            return
        end
    end
    status("retrying", why)
    task.wait(wait)
end
if _G.BSSAndroid ~= me then return end
local m = manager()
if m then
    local broken = {}
    for name, err in pairs(type(m.loadErrors) == "table" and m.loadErrors or {}) do broken[#broken + 1] = tostring(name) .. ": " .. tostring(err):sub(1, 200) end
    status(#broken > 0 and "partial" or "ready", table.concat(broken, " | "))
else
    me.quiet = true
    status("failed", why)
    warn("[bss-android] bss did not start: " .. tostring(why))
end
