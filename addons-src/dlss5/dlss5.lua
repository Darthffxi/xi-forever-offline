--[[
dlss5 1.0.0
DLSS 5's look in one window in the game, for XI: Forever Offline (2026-12-14, Zadagast: "I want an intuitive way to
control the settings through a GUI, not these command shortcuts"; "when I hit these shortcuts there's no feedback").

DLSS 5 here is FFXI-DLSS5-Clarity (OpMoonRise2). Its settings are spread over a panel behind Ctrl+F9, a menu behind F6
and six Ctrl+Shift shortcuts that say nothing when pressed. This add-on is the few of them a player wants, in one place:

  AI relighting   on / off        at once   (Clarity's own Ctrl+Shift+F3, and F4-F6 to switch it back on)
  Style           Default / Natural / Cinematic     at once   (Ctrl+Shift+F4 / F5 / F6)
  Sharpness       0 - 1           at once   (work_sharpness in bootloader\dlss5-feed.cfg; the feeder reads it again
                                             every 60 frames)
  Strength        0 - 2           with "Apply now", or from the next PLAY   (Intensity in bootloader\host64\
                                             OptiScaler.ini [DlssNr]. DLSS 5's helper reads that file once, when it
                                             starts. "Apply now" asks the feeder to start its helper again: an empty
                                             bootloader\dlss5-feed.restart, which XI: Forever Offline's feeder build
                                             takes within a second (xifo-1.17.0-wine2 on). Whether the feeder knows
                                             the file is read from the feeder itself: its file has that name in it.
                                             One that does not gets no button, only "at the next PLAY")

"At once" is done the only way Clarity offers from outside: by pressing its shortcuts for the player (keybd_event; its
helper reads them with GetAsyncKeyState). What is set in the window is also written to the two files, so the next PLAY
starts with it and the launcher's DLSS 5 page shows the same. The shortcuts themselves still work; each one now says in
the chat log what it did.

  /dlss5                      show or hide the window
  /dlss5 on | off             AI relighting
  /dlss5 default | natural | cinematic
  /dlss5 defaults             back to Clarity's look (the window's Defaults button)
  /dlss5 panel                Clarity's own panel (Ctrl+F9), for everything else (Windows; see open_panel)

The launcher loads this add-on with the game while DLSS 5 is on (launcher_dlss5.sync_addon).
]]

addon.name    = 'dlss5';
addon.author  = 'XI: Forever Offline (Zadagast); DLSS 5 by FFXI-DLSS5-Clarity (OpMoonRise2)';
addon.version = '1.0.0';
addon.desc    = "DLSS 5's look in one window (/dlss5): AI relighting, style, strength, sharpness.";
addon.link    = 'https://github.com/OpMoonRise2/FFXI-DLSS5-Clarity';

require('common');
local imgui = require('imgui');
local chat  = require('chat');
local bit   = require('bit');

local STYLES = { 'Default', 'Natural', 'Cinematic' };      -- OptiScaler.ini Style 0 / 1 / 2
local VK = { CTRL = 0x11, SHIFT = 0x10, ALT = 0x12, F3 = 0x72 };       -- F3..F6 are 0x72..0x75
local HOLD = 0.20;          -- seconds a pressed shortcut is held: the helper looks once per frame it draws

local S = {
    shown = { false }, found = false, at_start = nil,
    relight = { true }, style = 0, strength = { 1.0 }, sharpness = { 0.3 },
    applying = nil, no_restart = true, busy_until = 0, park_until = 0, park_next = 0, game = nil,
    was = {}, queue = {}, down = nil, release_at = 0, note = nil, note_until = 0, read_at = 0,
};

-- ------------------------------------------------------------------------------------------------ the two files
local function boot() return AshitaCore:GetInstallPath():gsub('[\\/]+$', '') .. '\\bootloader'; end
local function ini_path() return boot() .. '\\host64\\OptiScaler.ini'; end
local function cfg_path() return boot() .. '\\dlss5-feed.cfg'; end

local function read(path)
    local f = io.open(path, 'rb');
    if not f then return nil; end
    local text = f:read('*a');
    f:close();
    return text;
end

local function plain(s) return (s:gsub('%p', '%%%0')); end

-- The value of key in [section] (section nil: a file without sections), or nil.
local function get(text, section, key)
    local here = section == nil;
    for line in (text or ''):gmatch('[^\n]+') do
        local name = line:match('^%s*%[([^%]]+)%]');
        if name then
            here = section ~= nil and name:lower() == section:lower();
        elseif here then
            local value = line:match('^%s*' .. plain(key) .. '%s*=%s*([^\r;]*)');
            if value then return (value:gsub('%s+$', '')); end
        end
    end
    return nil;
end

-- The text with key=value in [section]: only that line changes, its spacing and line end are kept. A key that is
-- missing is added at the end of its section. nil when the section is not there (nothing is made up).
local function set(text, section, key, value)
    local out, here, done, seen = {}, section == nil, false, section == nil;
    local eol = text:find('\r\n', 1, true) and '\r\n' or '\n';
    local function add() if here and not done then out[#out + 1] = key .. '=' .. value .. eol; done = true; end end
    for line in text:gmatch('[^\n]*\n?') do
        if line ~= '' then
            local name = line:match('^%s*%[([^%]]+)%]');
            if name then
                add();
                here = section ~= nil and name:lower() == section:lower();
                seen = seen or here;
            elseif here and not done then
                local head = line:match('^(%s*' .. plain(key) .. '%s*=%s*)');
                if head then
                    line = head .. value .. (line:match('\r?\n$') or '');
                    done = true;
                end
            end
            out[#out + 1] = line;
        end
    end
    if not seen then return nil; end
    if not done and #out > 0 and not out[#out]:find('\n$') then out[#out] = out[#out] .. eol; end
    add();
    return table.concat(out);
end

local function save(path, section, key, value)
    local text = read(path);
    local new = text and set(text, section, key, value);
    if not new then return false; end
    if new == text then return true; end
    local f = io.open(path, 'wb');
    if not f then return false; end
    f:write(new);
    f:close();
    return true;
end

local function clamp(v, lo, hi, default)
    v = tonumber(v);
    if not v then return default; end
    return math.max(lo, math.min(hi, v));
end

-- What the files say. first: also what is running (the game read them when it started).
local function load_files(first)
    local ini, cfg = read(ini_path()), read(cfg_path());
    S.found = ini ~= nil and cfg ~= nil;
    if not S.found then return; end
    S.strength[1]  = clamp(get(ini, 'DlssNr', 'Intensity'), 0, 2, 1.0);
    S.sharpness[1] = clamp(get(cfg, nil, 'work_sharpness'), 0, 1, 0.3);
    if first then
        S.relight[1] = (get(ini, 'DlssNr', 'Enabled') or 'true'):lower() == 'true';      -- "auto" is off there
        S.style      = math.floor(clamp(get(ini, 'DlssNr', 'Style'), 0, 2, 0));
        S.at_start   = S.strength[1];
    end
end

-- ------------------------------------------------------------------------------------------------ apply now
local user32;       -- Windows' user32, set further down (the shortcuts)
local function restart_path() return boot() .. '\\dlss5-feed.restart'; end
local say;

local WAIT, STARTING = 30, 12;     -- seconds: for the feeder to take the file (it waits while a helper is starting);
                                   -- and how long a helper takes to be back, during which nothing more is asked

-- Does this feeder know dlss5-feed.restart? Its own file says (read once, when the add-on loads).
local function feeder_restarts()
    local bytes = read(boot() .. '\\dlss5-feed.addon32');
    return bytes ~= nil and bytes:find('dlss5-feed.restart', 1, true) ~= nil;
end

local function apply_now()
    local f = io.open(restart_path(), 'wb');
    if not f then say('The bootloader folder cannot be written to. Strength applies at the next PLAY.'); return; end
    f:close();
    S.applying = os.clock();
    pcall(function() S.game = user32.GetForegroundWindow(); end);     -- the game's window: the click was in it
end

-- The helper that starts again puts its window behind the game, as the first one does, but by then the game's
-- window is long there and the desktop may stack the new one on top ("it popped up by itself"). While it starts,
-- twice a second: the helper's window to the bottom, the game's back to the top. Nothing is activated or moved.
local function park(now)
    if not user32 or now > S.park_until or now < S.park_next then return; end
    S.park_next = now + 0.5;
    pcall(function()
        local ffi = require('ffi');
        local helper = user32.FindWindowA('dlss5feedhost', nil);
        if helper ~= nil then
            user32.SetWindowPos(helper, ffi.cast('void*', 1), 0, 0, 0, 0, 0x0013);       -- HWND_BOTTOM; no size, move, activate
        end
        if S.game ~= nil then user32.BringWindowToTop(S.game); end
    end);
end

-- Every frame while a restart is asked for: the file gone means the feeder took it.
local function applying()
    if not S.applying then return; end
    local f = io.open(restart_path(), 'rb');
    if not f then
        S.applying, S.busy_until = nil, os.clock() + STARTING;
        S.park_until, S.park_next = os.clock() + STARTING + 8, 0;
        load_files(true);               -- the helper starts with what the files say: that is what is on now
        say(('Starting again with strength %.2f. The picture is plain for a few seconds.'):format(S.strength[1]));
    else
        f:close();
        if os.clock() - S.applying > WAIT then
            os.remove(restart_path());
            S.applying = nil;
            say('DLSS 5 did not start again. Strength applies at the next PLAY.');
        end
    end
end

-- ------------------------------------------------------------------------------------------------ the shortcuts
do
    local ok, ffi = pcall(require, 'ffi');
    if ok then
        pcall(function()
            ffi.cdef[[
                void __stdcall keybd_event(unsigned char bVk, unsigned char bScan, unsigned long dwFlags, uintptr_t dwExtraInfo);
                short __stdcall GetAsyncKeyState(int vKey);
                void* __stdcall FindWindowA(const char* cls, const char* title);
                void* __stdcall GetForegroundWindow(void);
                int __stdcall SetWindowPos(void* hwnd, void* after, int x, int y, int cx, int cy, unsigned int flags);
                int __stdcall BringWindowToTop(void* hwnd);
            ]];
        end);
        local ok2, lib = pcall(ffi.load, 'user32');
        if ok2 then user32 = lib; end
    end
end

local function held(vk)
    if not user32 then return false; end
    local ok, v = pcall(function() return user32.GetAsyncKeyState(vk); end);
    return ok and v ~= nil and v < 0;
end

local function key(vk, up)
    pcall(function() user32.keybd_event(vk, 0, up and 2 or 0, 0); end);
end

-- Presses a shortcut for the player: the keys go down now and up HOLD seconds later (pump, every frame).
local function press(keys)
    if user32 then S.queue[#S.queue + 1] = keys; end
end

local function pump(now)
    if S.down then
        if now < S.release_at then return; end
        for i = #S.down, 1, -1 do key(S.down[i], true); end
        S.down, S.release_at = nil, now + 0.10;          -- a gap, so two presses in a row are two presses
        return;
    end
    if #S.queue == 0 or now < S.release_at then return; end
    S.down = table.remove(S.queue, 1);
    for _, vk in ipairs(S.down) do key(vk, false); end
    S.release_at = now + HOLD;
end

say = function (text)
    print(chat.header('DLSS 5'):append(chat.message(text)));
    S.note, S.note_until = text, os.clock() + 4;
end;

-- Clarity's Ctrl+Shift+F3..F6, whoever pressed them (the player or this window): this is where the window learns
-- what is on, and where the player is told.
local function watch()
    local mods = held(VK.CTRL) and held(VK.SHIFT) and not held(VK.ALT);
    for i = 0, 3 do
        local now = mods and held(VK.F3 + i);
        if now and not S.was[i] then
            if i == 0 then
                S.relight[1] = false;
                say('AI relighting off (anti-aliasing stays on).');
            else
                S.relight[1], S.style = true, i - 1;
                say('AI relighting on, style ' .. STYLES[i] .. '.');
            end
        end
        S.was[i] = now;
    end
end

local function starting()
    if os.clock() >= S.busy_until and not S.applying then return false; end
    say('DLSS 5 is starting again. Try in a moment.');
    return true;
end

local function set_relight(on)
    if starting() then S.relight[1] = not on; return; end
    S.relight[1] = on;
    press({ VK.CTRL, VK.SHIFT, on and (VK.F3 + 1 + S.style) or VK.F3 });
    save(ini_path(), 'DlssNr', 'Enabled', on and 'true' or 'false');
end

local function set_style(style)
    if starting() then return; end
    S.relight[1], S.style = true, style;        -- now, not when watch() sees the key: the next click builds on it
    press({ VK.CTRL, VK.SHIFT, VK.F3 + 1 + style });
    save(ini_path(), 'DlssNr', 'Style', tostring(style));
    save(ini_path(), 'DlssNr', 'Enabled', 'true');
end

-- Back to Clarity's look. The launcher writes what that is for this install (config\\addons\\dlss5\\defaults.txt,
-- launcher_dlss5.sync_addon); without the file, Clarity 1.3.3's values. Strength still wants "Apply now".
local function defaults()
    if starting() then return; end
    local text = read(AshitaCore:GetInstallPath():gsub('[\\/]+$', '') .. '\\config\\addons\\dlss5\\defaults.txt');
    local relight = clamp(get(text, nil, 'relight'), 0, 1, 1) >= 1;
    S.style = math.floor(clamp(get(text, nil, 'style'), 0, 2, 2));
    S.strength[1], S.sharpness[1] = clamp(get(text, nil, 'strength'), 0, 2, 1.3), clamp(get(text, nil, 'sharpness'), 0, 1, 0.49);
    save(ini_path(), 'DlssNr', 'Intensity', ('%.6f'):format(S.strength[1]));
    save(cfg_path(), nil, 'work_sharpness', ('%.2f'):format(S.sharpness[1]));
    save(ini_path(), 'DlssNr', 'Style', tostring(S.style));
    S.relight[1] = relight;
    set_relight(relight);               -- presses the style's own shortcut when it is on
end

-- Clarity's own panel: the key it is set to (dlss5-feed.cfg cast_key / cast_mods; Ctrl+F9 as shipped). On Windows
-- the panel shows the helper's window, and F6 in it opens OptiScaler's menu with every setting. Under Proton it only
-- ever shows the feeder's start page: the menu does not open in it, by the button, by F6 or by a key posted to the
-- helper (tried 2026-12-14). So the button is only there where the panel leads somewhere: S.panel_works, which is
-- false where the launcher has set the feeder up for Linux (wine_cpu_sync=1 in dlss5-feed.cfg).
local function open_panel()
    local cfg = read(cfg_path());
    local vk, mods = clamp(get(cfg, nil, 'cast_key'), 1, 255, 0x78), clamp(get(cfg, nil, 'cast_mods'), 0, 7, 2);
    local keys = {};
    if mods % 4 >= 2 then keys[#keys + 1] = VK.CTRL; end
    if mods % 2 >= 1 then keys[#keys + 1] = VK.ALT; end
    if mods >= 4 then keys[#keys + 1] = VK.SHIFT; end
    keys[#keys + 1] = math.floor(vk);
    press(keys);
end

-- ------------------------------------------------------------------------------------------------ the window
local function has(name) return imgui[name] ~= nil; end

local function dim(text)
    if has('TextDisabled') then imgui.TextDisabled(text); else imgui.Text(text); end
end

local function released(changed)       -- a slider is written when it is let go, not on every step of the drag
    if has('IsItemDeactivatedAfterEdit') then return imgui.IsItemDeactivatedAfterEdit(); end
    return changed;
end

-- A pointer over the window. With DLSS 5 on, the game's own pointer is not drawn over an add-on's window ("my mouse
-- isn't visible when I hover it"), so ImGui draws its own while the mouse is on ours, and only then.
local function pointer(want)
    pcall(function()
        local io = imgui.GetIO();
        if want and not io.MouseDrawCursor then
            io.MouseDrawCursor, S.pointer = true, true;
        elseif not want and S.pointer then
            io.MouseDrawCursor, S.pointer = false, false;
        end
    end);
end

local function over()
    local ok, yes = pcall(function()
        return imgui.IsWindowHovered(rawget(_G, 'ImGuiHoveredFlags_AllowWhenBlockedByActiveItem') or 0)
            or (has('IsAnyItemActive') and imgui.IsAnyItemActive() and has('IsWindowFocused') and imgui.IsWindowFocused());
    end);
    return ok and yes == true;
end

local function draw()
    imgui.SetNextWindowSize({ 380, 0 }, ImGuiCond_FirstUseEver);
    if not imgui.Begin('DLSS 5###xifo_dlss5', S.shown, bit.bor(ImGuiWindowFlags_NoCollapse, ImGuiWindowFlags_AlwaysAutoResize)) then
        imgui.End();
        return;
    end
    S.over = over();
    if not S.found then
        imgui.Text('DLSS 5 is not installed.');
        dim('The launcher sets it up: OPTIONS > DLSS 5.');
        imgui.End();
        return;
    end
    if not user32 then dim('The shortcuts cannot be pressed from here; changes apply at the next PLAY.'); end

    if imgui.Checkbox('AI relighting', S.relight) then set_relight(S.relight[1]); end
    dim('Off: only anti-aliasing, the game\'s own lighting.');
    imgui.Spacing();

    imgui.Text('Style');
    for i, name in ipairs(STYLES) do
        imgui.SameLine();
        if imgui.RadioButton(name .. '##dlss5_style', S.relight[1] and S.style == i - 1) then set_style(i - 1); end
    end
    imgui.Spacing();

    imgui.PushItemWidth(220);
    local changed = imgui.SliderFloat('Sharpness', S.sharpness, 0.0, 1.0, '%.2f');
    if released(changed) then
        save(cfg_path(), nil, 'work_sharpness', ('%.2f'):format(S.sharpness[1]));
    end
    changed = imgui.SliderFloat('Strength', S.strength, 0.0, 2.0, '%.2f');
    if released(changed) then
        save(ini_path(), 'DlssNr', 'Intensity', ('%.6f'):format(S.strength[1]));
    end
    imgui.PopItemWidth();
    if S.applying then
        dim('Applying...');
    elseif os.clock() < S.busy_until then
        dim('DLSS 5 is starting again...');
    elseif S.at_start and math.abs(S.strength[1] - S.at_start) > 0.004 then
        if S.no_restart then
            dim(('Strength is %.2f until the next PLAY.'):format(S.at_start));
        else
            if imgui.Button('Apply now') then apply_now(); end
            imgui.SameLine();
            dim(('Strength is still %.2f. Applying takes a few seconds.'):format(S.at_start));
        end
    end
    imgui.Spacing();

    if imgui.Button('Defaults') then defaults(); end
    if has('IsItemHovered') and imgui.IsItemHovered() and has('SetTooltip') then
        imgui.SetTooltip('Back to how DLSS 5 comes: relighting on, Cinematic, strength 1.30, sharpness 0.49.');
    end
    if S.panel_works then
        imgui.SameLine();
        if imgui.Button('More settings') then open_panel(); end
        if has('IsItemHovered') and imgui.IsItemHovered() and has('SetTooltip') then
            imgui.SetTooltip('Clarity\'s own panel. Press F6 in it for every setting; the same button closes it.');
        end
    end
    if S.note and os.clock() < S.note_until then
        imgui.SameLine();
        dim(S.note);
    end
    imgui.End();
end

-- ------------------------------------------------------------------------------------------------ events
ashita.events.register('load', 'dlss5_load', function ()
    load_files(true);
    S.no_restart = not feeder_restarts();
    S.panel_works = get(read(cfg_path()), nil, 'wine_cpu_sync') ~= '1';
    os.remove(restart_path());          -- one left over from a game that was closed meanwhile
end);

ashita.events.register('unload', 'dlss5_unload', function ()
    if S.down then for i = #S.down, 1, -1 do key(S.down[i], true); end end       -- never leave Ctrl held down
    pointer(false);
end);

ashita.events.register('d3d_present', 'dlss5_present', function ()
    local now = os.clock();
    pump(now);
    watch();
    applying();
    park(now);
    if not S.shown[1] then pointer(false); return; end
    if now - S.read_at > 2 and not (has('IsAnyItemActive') and imgui.IsAnyItemActive()) then
        S.read_at = now;                -- the launcher's page or Clarity's own menu may have written the files
        load_files(false);
    end
    S.over = false;
    draw();
    pointer(S.over);
end);

ashita.events.register('command', 'dlss5_command', function (e)
    local args = e.command:args();
    if #args == 0 or args[1]:lower() ~= '/dlss5' then return; end
    e.blocked = true;
    local what = (args[2] or ''):lower();
    if what == '' then
        S.shown[1] = not S.shown[1];
        if S.shown[1] then S.read_at = 0; end
    elseif what == 'show' or what == 'hide' then
        S.shown[1] = what == 'show';
    elseif not S.found then
        say('DLSS 5 is not installed. The launcher sets it up: OPTIONS > DLSS 5.');
    elseif what == 'on' or what == 'off' then
        set_relight(what == 'on');
    elseif what == 'default' or what == 'natural' or what == 'cinematic' then
        set_style(what == 'default' and 0 or what == 'natural' and 1 or 2);
    elseif what == 'defaults' then
        defaults();
    elseif what == 'panel' and S.panel_works then
        open_panel();
    else
        say('/dlss5 (the window)  |  /dlss5 on | off  |  /dlss5 default | natural | cinematic  |  /dlss5 defaults' .. (S.panel_works and '  |  /dlss5 panel' or ''));
    end
end);
