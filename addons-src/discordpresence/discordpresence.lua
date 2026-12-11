--[[
discordpresence 1.0  (XI: Forever Offline, 2026-12-10; by Zadagast)
Discord Rich Presence: while you play, your Discord profile shows your job, level and zone, and how long you have
been playing.

    Playing XI Forever Offline
    MNK 12 / WAR 6
    West Ronfaure
    00:42 elapsed

  /drp                   what it is doing now: connected, connecting, or why not
  /drp on                shows the presence (the default)
  /drp off               clears it and lets go of Discord
  /drp name on|off       your character's name on your profile (off by default)
  /drp sub on|off        the support job beside the main job (on by default)
  /drp id <number>       another Discord application than the built-in one (/drp id default: back to the built-in)

How: the Discord app listens on a pipe on your own PC (\\.\pipe\discord-ipc-0 to -9). This add-on opens it through
LuaJIT's FFI and tells Discord what to show, once when something changes. There is no helper program. On Linux and
the Steam Deck the game runs in Proton, and GE-Proton's Wine Discord RPC Bridge (the service "discord-bridge" in the
game's prefix) passes that pipe on to the Linux Discord app, native, Flatpak or Snap; the add-on starts that service
when the pipe is not there.

Nothing is sent to the server, and nothing leaves your PC except through the Discord app you already run. Without the
Discord app, or without an application ID, it does nothing at all. Your choices are kept for all your characters in
config/addons/discordpresence/settings.txt.
]]

addon.name    = 'discordpresence';
addon.author  = 'XI: Forever Offline (Discord presence by Zadagast)';
addon.version = '1.0';
addon.desc    = 'Discord Rich Presence: your job, level and zone on your Discord profile (/drp).';
addon.link    = 'https://xiforever.com';

require('common');
local ffi = require('ffi');
local bit = require('bit');

-- The Discord application the presence belongs to: its name is the "Playing ..." line and its Rich Presence art
-- assets hold the picture (key LARGE_IMAGE). Public, like every game's. Empty: the add-on stays idle. This is the
-- project's own application, "XI Forever Offline" on Hurami's Discord account (2026-12-11; Discord allows no ":" in
-- an application's name). The pull request was made with Zadagast's own, 1580822856462508105.
local DEFAULT_CLIENT_ID = '1581031326679568518';
local LARGE_IMAGE       = 'xiforever';
local LARGE_TEXT        = 'XI: Forever Offline';

local RETRY       = 15;      -- seconds between tries to reach Discord
local MIN_GAP     = 4;       -- seconds between two updates (Discord allows 5 in 20 seconds)
local LOOK_EVERY  = 1;       -- seconds between two looks at your job and zone
local MAX_FRAME   = 65536;   -- a frame from Discord longer than this is not one of ours: let go and start over

local S = { enabled = true, name = false, sub = true, id = '' };   -- your choices (settings.txt)

local pipe       = nil;      -- the open pipe to Discord, or nil
local ready      = false;    -- Discord answered the handshake
local inbox      = '';       -- what Discord sent that is not a whole frame yet
local next_try   = 0;        -- os.time() of the next try to reach Discord
local refused    = nil;      -- Discord's own words when it turned the application ID down: no more tries until it changes
local started_at = os.time();-- "elapsed" on Discord counts from here
local last_sent  = nil;      -- the activity Discord has now (as text), nil when it has none
local last_time  = 0;        -- os.clock() of the last update
local last_look  = 0;        -- os.clock() of the last look at your job and zone
local nonce      = 0;

local function say(text)
    print('\31\200[discordpresence]\31\130 ' .. text);
end

-----------------------------------------------------------------------
-- your choices: config/addons/discordpresence/settings.txt (one file for all your characters)
-----------------------------------------------------------------------
local function settings_dir()
    return AshitaCore:GetInstallPath() .. '\\config\\addons\\discordpresence';
end

local function load_settings()
    pcall(function()
        local handle = io.open(settings_dir() .. '\\settings.txt', 'r');
        if handle == nil then return; end
        for line in handle:lines() do
            local k, v = line:match('^(%w+)=(.-)%s*$');
            if k == 'enabled' or k == 'name' or k == 'sub' then S[k] = (v == '1'); end
            if k == 'id' and (v == '' or v:match('^%d+$')) then S.id = v; end
        end
        handle:close();
    end);
end

local function save_settings()
    pcall(function()
        ashita.fs.create_directory(settings_dir());
        local handle = io.open(settings_dir() .. '\\settings.txt', 'w');
        if handle == nil then return; end
        handle:write('enabled=' .. (S.enabled and '1' or '0') .. '\n');
        handle:write('name=' .. (S.name and '1' or '0') .. '\n');
        handle:write('sub=' .. (S.sub and '1' or '0') .. '\n');
        handle:write('id=' .. S.id .. '\n');
        handle:close();
    end);
end

local function client_id()
    if S.id ~= '' then return S.id; end
    return DEFAULT_CLIENT_ID;
end

-----------------------------------------------------------------------
-- Windows: the pipe, and the bridge's service under Proton
-----------------------------------------------------------------------
-- Each on its own and in a pcall: another add-on may have declared one already (vanasync declares GetCurrentProcessId).
for _, decl in ipairs({
    'void* __stdcall CreateFileA(const char*, uint32_t, uint32_t, void*, uint32_t, uint32_t, void*);',
    'int __stdcall WriteFile(void*, const void*, uint32_t, uint32_t*, void*);',
    'int __stdcall ReadFile(void*, void*, uint32_t, uint32_t*, void*);',
    'int __stdcall PeekNamedPipe(void*, void*, uint32_t, uint32_t*, uint32_t*, uint32_t*);',
    'int __stdcall CloseHandle(void*);',
    'unsigned long GetCurrentProcessId(void);',
    'void* __stdcall OpenSCManagerA(const char*, const char*, uint32_t);',
    'void* __stdcall OpenServiceA(void*, const char*, uint32_t);',
    'int __stdcall StartServiceA(void*, uint32_t, const char**);',
    'int __stdcall CloseServiceHandle(void*);',
}) do
    pcall(ffi.cdef, decl);
end

local GENERIC_READ_WRITE = 0xC0000000;
local OPEN_EXISTING      = 3;
local SC_MANAGER_CONNECT = 0x0001;
local SERVICE_START      = 0x0010;

local advapi_ok, advapi = pcall(ffi.load, 'advapi32');

local function game_pid()
    local ok, pid = pcall(function() return tonumber(ffi.C.GetCurrentProcessId()); end);
    return (ok and pid) or 0;
end

-- Proton only: the bridge is a Wine service that starts when asked. On Windows there is no such service and this
-- does nothing. Asked again at every failed try, so a bridge that stopped (Discord restarted) comes back.
local function start_bridge()
    if not advapi_ok then return; end
    pcall(function()
        local manager = advapi.OpenSCManagerA(nil, nil, SC_MANAGER_CONNECT);
        if manager == nil then return; end
        local service = advapi.OpenServiceA(manager, 'discord-bridge', SERVICE_START);
        if service ~= nil then
            advapi.StartServiceA(service, 0, nil);
            advapi.CloseServiceHandle(service);
        end
        advapi.CloseServiceHandle(manager);
    end);
end

local function close_pipe()
    if pipe ~= nil then pcall(ffi.C.CloseHandle, pipe); end
    pipe, ready, inbox, last_sent = nil, false, '', nil;
end

local function le32(n)
    return string.char(bit.band(n, 0xFF), bit.band(bit.rshift(n, 8), 0xFF),
                       bit.band(bit.rshift(n, 16), 0xFF), bit.band(bit.rshift(n, 24), 0xFF));
end

local function read_le32(text, at)
    local a, b, c, d = text:byte(at, at + 3);
    return a + b * 0x100 + c * 0x10000 + d * 0x1000000;
end

-- One frame to Discord: the opcode and the length (little-endian), then the JSON.
-- Opcodes: 0 handshake, 1 frame, 2 close, 3 ping, 4 pong.
local function send(op, body)
    if pipe == nil then return false; end
    local data    = le32(op) .. le32(#body) .. body;
    local written = ffi.new('uint32_t[1]');
    local ok, res = pcall(ffi.C.WriteFile, pipe, data, #data, written, nil);
    if not ok or res == 0 or written[0] ~= #data then
        close_pipe();
        next_try = os.time() + RETRY;
        return false;
    end
    return true;
end

-----------------------------------------------------------------------
-- JSON out (what we send is small and all our own)
-----------------------------------------------------------------------
local function json_string(s)
    s = tostring(s):gsub('[%c"\\]', function(c)
        if c == '"' then return '\\"'; end
        if c == '\\' then return '\\\\'; end
        return string.format('\\u%04x', c:byte());
    end);
    return '"' .. s .. '"';
end

local function json(v)
    local t = type(v);
    if t == 'string' then return json_string(v); end
    if t == 'number' then return string.format('%d', v); end
    if t == 'boolean' then return tostring(v); end
    if t == 'table' then
        local parts = {};
        for k, val in pairs(v) do parts[#parts + 1] = json_string(k) .. ':' .. json(val); end
        table.sort(parts);      -- the same activity always gives the same text, so a change is easy to see
        return '{' .. table.concat(parts, ',') .. '}';
    end
    return 'null';
end

-----------------------------------------------------------------------
-- what Discord says back
-----------------------------------------------------------------------
local function on_frame(op, body)
    if op == 3 then                                    -- ping
        send(4, body);
    elseif op == 2 then                                -- close: Discord turns this application ID down
        refused = body:match('"message"%s*:%s*"(.-)"') or 'no reason given';
        say('Discord turned the application ID down (' .. refused .. '). /drp id <number> sets another.');
        close_pipe();
    elseif op == 1 then
        if body:find('"evt"%s*:%s*"READY"') then
            ready = true;
        elseif body:find('"evt"%s*:%s*"ERROR"') then
            say('Discord did not take the presence: ' .. (body:match('"message"%s*:%s*"(.-)"') or 'no reason given'));
        end
    end
end

-- Takes what Discord sent, without waiting, and hands over each whole frame. A frame may come in pieces.
local function drain()
    local avail = ffi.new('uint32_t[1]');
    while pipe ~= nil do
        if ffi.C.PeekNamedPipe(pipe, nil, 0, nil, avail, nil) == 0 then   -- the other end is gone
            close_pipe();
            next_try = os.time() + RETRY;
            return;
        end
        if avail[0] == 0 then break; end
        local size = math.min(avail[0], 4096);
        local buf  = ffi.new('uint8_t[?]', size);
        local got  = ffi.new('uint32_t[1]');
        if ffi.C.ReadFile(pipe, buf, size, got, nil) == 0 then
            close_pipe();
            next_try = os.time() + RETRY;
            return;
        end
        inbox = inbox .. ffi.string(buf, got[0]);
    end
    while pipe ~= nil and #inbox >= 8 do
        local op, len = read_le32(inbox, 1), read_le32(inbox, 5);
        if len > MAX_FRAME then
            close_pipe();
            next_try = os.time() + RETRY;
            return;
        end
        if #inbox < 8 + len then break; end
        local body = inbox:sub(9, 8 + len);
        inbox = inbox:sub(9 + len);
        on_frame(op, body);
    end
end

local function connect()
    next_try = os.time() + RETRY;
    for i = 0, 9 do
        local ok, handle = pcall(ffi.C.CreateFileA, '\\\\.\\pipe\\discord-ipc-' .. i, GENERIC_READ_WRITE, 0, nil,
                                 OPEN_EXISTING, 0, nil);
        if ok and handle ~= nil and tonumber(ffi.cast('intptr_t', handle)) ~= -1 then
            pipe, ready, inbox, last_sent = handle, false, '', nil;
            send(0, json({ v = 1, client_id = client_id() }));
            return;
        end
    end
    start_bridge();             -- Proton: the bridge's pipe is there at the next try
end

-----------------------------------------------------------------------
-- the presence
-----------------------------------------------------------------------
local function name_of(list, id, fallback)
    local ok, text = pcall(function() return AshitaCore:GetResourceManager():GetString(list, id); end);
    if not ok or type(text) ~= 'string' or text == '' then return fallback; end
    return text;
end

-- What to show, or nil while you are not in the world (the title screen, character select).
local function activity()
    local mem    = AshitaCore:GetMemoryManager();
    local party  = mem:GetParty();
    local player = mem:GetPlayer();
    if party == nil or player == nil or (party:GetMemberServerId(0) or 0) == 0 then return nil; end

    local main = player:GetMainJob() or 0;
    if main <= 0 then return nil; end                   -- between zones: the job is not there yet
    local job = string.format('%s %d', name_of('jobs.names_abbr', main, 'Lv.'), player:GetMainJobLevel() or 0);
    local sub = player:GetSubJob() or 0;
    if S.sub and sub > 0 and (player:GetSubJobLevel() or 0) > 0 then
        job = job .. string.format(' / %s %d', name_of('jobs.names_abbr', sub, 'Lv.'), player:GetSubJobLevel());
    end
    local who = S.name and (party:GetMemberName(0) or '') or '';
    return {
        details    = (who ~= '' and (who .. ' - ' .. job)) or job,
        state      = name_of('zones.names', party:GetMemberZone(0) or 0, 'Vana\'diel'),
        timestamps = { start = started_at },
        assets     = { large_image = LARGE_IMAGE, large_text = LARGE_TEXT },
    };
end

local function set_activity(a)
    nonce = nonce + 1;
    local args = { pid = game_pid() };
    if a ~= nil then args.activity = a; end
    return send(1, json({ cmd = 'SET_ACTIVITY', nonce = tostring(nonce), args = args }));
end

local function clear_presence()
    if pipe ~= nil and ready and last_sent ~= nil then set_activity(nil); end
    last_sent = nil;
end

local function let_go()
    clear_presence();
    close_pipe();
end

local function tick()
    if not S.enabled or refused ~= nil or client_id() == '' then return; end
    if pipe == nil then
        if os.time() >= next_try then connect(); end
        return;
    end
    drain();
    if pipe == nil or not ready then return; end

    local now = os.clock();
    if now - last_look < LOOK_EVERY then return; end
    last_look = now;

    local a = activity();
    if a == nil then                                    -- back at character select: nothing to show
        if last_sent ~= nil and set_activity(nil) then last_sent = nil; end
        return;
    end
    local text = json(a);
    if text == last_sent or now - last_time < MIN_GAP then return; end
    if set_activity(a) then
        last_sent, last_time = text, now;
    end
end

-----------------------------------------------------------------------
-- events
-----------------------------------------------------------------------
ashita.events.register('load', 'discordpresence_load', function()
    load_settings();
end);

ashita.events.register('unload', 'discordpresence_unload', function()
    pcall(let_go);
end);

ashita.events.register('d3d_present', 'discordpresence_present', function()
    pcall(tick);
end);

local function status()
    if client_id() == '' then
        say('No Discord application ID yet: /drp id <number>.');
    elseif not S.enabled then
        say('Off. /drp on shows your presence on Discord.');
    elseif refused ~= nil then
        say('Discord turned the application ID down (' .. refused .. '). /drp id <number> sets another.');
    elseif pipe == nil then
        say('The Discord app is not answering (is it running?). Trying again every ' .. RETRY .. ' seconds.');
    elseif not ready then
        say('Connecting to Discord...');
    else
        say('Connected to Discord.' .. (last_sent == nil and ' Nothing shown yet.' or ''));
    end
end

ashita.events.register('command', 'discordpresence_command', function(e)
    local args = e.command:args();
    if #args == 0 or (args[1]:lower() ~= '/drp' and args[1]:lower() ~= '/discordpresence') then return; end
    e.blocked = true;
    local what  = (args[2] or ''):lower();
    local value = (args[3] or ''):lower();

    if what == '' or what == 'status' then
        status();
    elseif what == 'on' or what == 'off' then
        S.enabled = (what == 'on');
        save_settings();
        if S.enabled then
            refused, next_try = nil, 0;
            say('On: your job, level and zone show on your Discord profile.');
        else
            let_go();
            say('Off: nothing is shown on Discord.');
        end
    elseif (what == 'name' or what == 'sub') and (value == 'on' or value == 'off') then
        S[what] = (value == 'on');
        save_settings();
        say((what == 'name' and 'Your character\'s name' or 'Your support job') .. ' on Discord: ' .. value .. '.');
    elseif what == 'id' and (value == 'default' or value:match('^%d+$')) then
        S.id = (value == 'default') and '' or value;
        save_settings();
        let_go();                                       -- a pipe speaks for one application: start over with the new one
        refused, next_try = nil, 0;
        say(client_id() == '' and 'No Discord application ID: the add-on stays idle.'
            or 'Discord application ID set. Connecting...');
    else
        say('/drp [status] | on | off | name on|off | sub on|off | id <number>|default');
    end
end);
