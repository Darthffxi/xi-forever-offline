--[[
stinkshell 2.0  (XI: Forever Offline, 2026-12-07)
One linkshell for every XI: Forever Offline world. Your screen name is your character's name (the first player to use a
name keeps it; anyone else gets Name2). Off by default; it needs the internet and the launcher running, which carries
the lines to chat.xiforever.com and back (launcher_stinkshell.py).

2.0 (the user: "way more clean and more linkshell like"): the room talks in your normal chat log like a linkshell,
  [Stinkshell] <Name> text
in its own pearl colour, and the 1999 chat-room window is now a small shell panel in the game's own menu style
(navy, silver edge, gold heading): pearl, online count, message of the day, recent lines, members, a Say box.

  /sl <text>          say something on the Stinkshell (like /l)
  /sl                 open or close the shell panel
  /stink              open or close the shell panel
  /stink who          who is on the shell
  /stink log on|off   Stinkshell lines in your chat log (default on)
  /stink joins on|off "has entered / has left" lines in your chat log too (default off)
  /stink color <name> pearl colour: green, aqua, gold, rose, purple, coral
  Alt+L               quick talk (2.2, like the game's Ctrl+L): the game's own chat line opens with "/sl " already
                      typed; finish the line and press Enter
  /stink talk         the same, for your own key or macro
  /stink key <key>    the quick talk key in Ashita's /bind form: !l = Alt+L (default), ^k = Ctrl+K, +l = Shift+L;
                      /stink key off for none
  /cm sl              (2.3, Frost) Stinkshell chat mode, like /cm l for a linkshell: every line you type without a
                      slash goes to the Stinkshell until you pick another mode (/cm s, /cm p, /cm l ...) or /cm sl
                      again. /stink mode on|off does the same. Your /commands still work as normal.
Moderators: /sl /mute Name [minutes], /sl /unmute, /sl /kick, /sl /ban, /sl /unban; /sl /login CODE once.

It talks to the launcher through three files in config/addons/stinkshell: out.txt (what you say), in.txt (what the shell
says) and people.txt (who is on). Your choices are kept in settings.txt there. Nothing from the shell is ever run as a
command.
]]

addon.name    = 'stinkshell';
addon.author  = 'XI: Forever Offline';
addon.version = '2.3';
addon.desc    = 'One linkshell for every XI: Forever Offline world, in your chat log. Needs the internet.';
addon.link    = 'https://xiforever.com';

require('common');

local imgui;
do
    local ok, mod = pcall(require, 'imgui');
    if ok then imgui = mod; end
end

local MAX_LINES  = 200;     -- kept for the panel
local LOG_BURST  = 6;       -- at most this many lines go to the chat log from one read (a login brings the room's history)
local MOTD       = 'One shell for every Forever world. Be nice, have fun.';

-- Pearl colours: the chat log colour (Ashita colour table 1) and the same colour for the panel
local PEARLS = {
    { name = 'green',  code = 80, rgb = { 0.60, 0.98, 0.60, 1 } },   -- PaleGreen, the linkshell look
    { name = 'aqua',   code = 92, rgb = { 0.75, 1.00, 1.00, 1 } },   -- LightCyan
    { name = 'gold',   code = 78, rgb = { 0.93, 0.91, 0.67, 1 } },   -- PaleGoldenRod
    { name = 'rose',   code = 77, rgb = { 1.00, 0.85, 0.84, 1 } },   -- MistyRose
    { name = 'purple', code = 89, rgb = { 0.72, 0.60, 0.95, 1 } },   -- MediumPurple
    { name = 'coral',  code = 8,  rgb = { 1.00, 0.55, 0.38, 1 } },   -- Coral
};

local S = {
    mode = false,           -- (2.3) Stinkshell chat mode: lines without a slash go to the shell
    open = { false },
    input = { '' },
    lines = {},             -- { kind, screen, text }
    people = {},
    me = nil,               -- my screen name (from people.txt)
    name = nil,             -- my character's name
    offset = 0,             -- how far into in.txt we have read
    lastRead = -1000,
    scroll = false,
    sentHello = nil,
    waiting = false,        -- the launcher has not answered yet
    startedAt = os.clock(),
    options = false,        -- the panel's options row
    settings = { log = true, joins = false, members = true, color = 'green', key = '!l' },
    quick = false,          -- (2.1) the panel was opened by quick talk: it closes again after Enter
    focus = false,          -- put the cursor in the Say box on the next frame
    bound = nil,            -- the key we bound
    loaded = false,
};

local function now() return os.clock(); end

local function dir()
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' then return nil; end
    return base .. 'config/addons/stinkshell/';
end

local function myName()
    local ok, name = pcall(function() return AshitaCore:GetMemoryManager():GetParty():GetMemberName(0); end);
    if ok and type(name) == 'string' and name:match('^%a+$') then return name; end
    return nil;
end

-- Plain printable text only, and no '|' (the field separator)
local function clean(text, limit)
    text = tostring(text or ''):gsub('[%z\1-\31\127-\255|]', ''):gsub('%s+', ' ');
    text = text:match('^%s*(.-)%s*$') or '';
    return text:sub(1, limit or 200);
end

local function pearl()
    for _, p in ipairs(PEARLS) do
        if p.name == S.settings.color then return p; end
    end
    return PEARLS[1];
end

-- ---------------------------------------------------------------- settings (settings.txt, key=value)
local function loadSettings()
    S.loaded = true;
    local d = dir();
    local f = d and io.open(d .. 'settings.txt', 'r');
    if not f then return; end
    for line in f:lines() do
        local k, v = line:match('^(%a+)=(%S*)');
        if k == 'color' then S.settings.color = v;
        elseif k == 'key' then S.settings.key = v;
        elseif k == 'log' or k == 'joins' or k == 'members' then S.settings[k] = (v == '1'); end
    end
    f:close();
end

local function saveSettings()
    local d = dir();
    if not d then return; end
    if ashita and ashita.fs and ashita.fs.create_directory then pcall(ashita.fs.create_directory, d); end
    local f = io.open(d .. 'settings.txt', 'w');
    if not f then return; end
    local b = function(x) return x and '1' or '0'; end
    f:write('color=' .. pearl().name .. '\nlog=' .. b(S.settings.log) .. '\njoins=' .. b(S.settings.joins) ..
            '\nmembers=' .. b(S.settings.members) .. '\nkey=' .. (S.settings.key or '') .. '\n');
    f:close();
end

-- ---------------------------------------------------------------- the chat log
local function c1(n, text) return '\30' .. string.char(n) .. text .. '\30\01'; end

local function tell(text)
    print(c1(pearl().code, '[Stinkshell]') .. ' ' .. c1(67, text));
end

-- One shell line in the chat log, the way a linkshell line looks
local function logLine(line)
    if not S.settings.log then return false; end
    local p = pearl().code;
    if line.kind == 'say' then
        local mine = S.me ~= nil and line.screen == S.me;
        print(c1(p, '[Stinkshell]') .. ' ' .. c1(mine and 1 or p, '<' .. line.screen .. '>') .. ' ' .. c1(p, line.text));
    elseif line.kind == 'enter' or line.kind == 'leave' then
        if not S.settings.joins then return false; end
        print(c1(p, '[Stinkshell]') .. ' ' .. c1(65, line.text));
    elseif line.kind == 'hardcore' then
        print(c1(p, '[Stinkshell]') .. ' ' .. c1(78, line.text));
    else
        print(c1(p, '[Stinkshell]') .. ' ' .. c1(67, line.text));
    end
    return true;
end

local function addLine(kind, screen, text)
    local line = { kind = kind, screen = screen, text = text };
    table.insert(S.lines, line);
    while #S.lines > MAX_LINES do table.remove(S.lines, 1); end
    S.scroll = true;
    return line;
end

local function write(kind, text)
    local d = dir();
    local name = S.name or myName();
    if not (d and name) then return false; end
    if ashita and ashita.fs and ashita.fs.create_directory then pcall(ashita.fs.create_directory, d); end
    local f = io.open(d .. 'out.txt', 'a');
    if not f then return false; end
    f:write(kind .. '|' .. name .. '|' .. clean(text) .. '\n');
    f:close();
    return true;
end

local function say(text)
    text = clean(text);
    if text == '' then return; end
    if not write('say', text) then
        tell('Log in to a character first.');
    end
end

-- ---------------------------------------------------------------- reading what the launcher wrote
local function readIn()
    local d = dir();
    if not d then return; end
    local f = io.open(d .. 'in.txt', 'r');
    if f then
        local size = f:seek('end') or 0;
        if size < S.offset then S.offset = 0; end          -- the launcher started over
        if size > S.offset then
            f:seek('set', S.offset);
            local chunk = f:read('*a') or '';
            local last = chunk:match('.*()\n');              -- only whole lines; the rest is read next time
            if last then
                S.offset = S.offset + last;
                local fresh = {};
                for row in chunk:sub(1, last):gmatch('[^\n]+') do
                    local _, kind, screen, text = row:match('^(%d*)|([^|]*)|([^|]*)|([^|]*)');
                    if kind then
                        table.insert(fresh, addLine(kind, screen, text));
                        S.waiting = false;
                    end
                end
                -- To the chat log, newest last; a big batch (the room's history at login) only shows its end
                local shown, skipped = 0, 0;
                local start = math.max(1, #fresh - LOG_BURST + 1);
                for i = 1, start - 1 do
                    if fresh[i].kind == 'say' then skipped = skipped + 1; end
                end
                if skipped > 0 and S.settings.log then
                    tell(skipped .. ' earlier line(s) on the shell: /stink to read them.');
                end
                for i = start, #fresh do
                    if logLine(fresh[i]) then shown = shown + 1; end
                end
            end
        end
        f:close();
    end
    local p = io.open(d .. 'people.txt', 'r');
    if p then
        local people = {};
        for line in p:lines() do
            local me = line:match('^#me|(.*)$');
            if me then S.me = me ~= '' and me or S.me;
            elseif line ~= '' then table.insert(people, line); end
        end
        p:close();
        S.people = people;
        S.waiting = false;
    end
end

-- ---------------------------------------------------------------- the shell panel (the game's own menu look)
local NAVY    = { 0.05, 0.08, 0.22, 0.92 };
local NAVY_IN = { 0.02, 0.04, 0.13, 0.85 };
local SILVER  = { 0.70, 0.73, 0.80, 1 };
local EDGE    = { 0.55, 0.58, 0.68, 0.9 };
local GOLD    = { 0.95, 0.82, 0.45, 1 };
local WHITE   = { 1, 1, 1, 1 };
local DIM     = { 0.55, 0.58, 0.66, 1 };
local SOFT    = { 0.78, 0.80, 0.86, 1 };

local function pushColors(list)
    if not (imgui and imgui.PushStyleColor) then return 0; end
    local pushed = 0;
    for _, item in ipairs(list) do
        local id = rawget(_G, item[1]);
        if id ~= nil and pcall(imgui.PushStyleColor, id, item[2]) then pushed = pushed + 1; end
    end
    return pushed;
end

local function pushVars(list)
    if not (imgui and imgui.PushStyleVar) then return 0; end
    local pushed = 0;
    for _, item in ipairs(list) do
        local id = rawget(_G, item[1]);
        if id ~= nil and pcall(imgui.PushStyleVar, id, item[2]) then pushed = pushed + 1; end
    end
    return pushed;
end

local function colored(rgba, text, wrap)
    local n = pushColors({ { 'ImGuiCol_Text', rgba } });
    if wrap and imgui.TextWrapped then imgui.TextWrapped(text) else imgui.Text(text) end
    if n > 0 then imgui.PopStyleColor(n); end
end

local function sameLine(spacing)
    if imgui.SameLine then imgui.SameLine(0, spacing or 0); end
end

local function flags(...)
    local total = 0;
    for _, name in ipairs({ ... }) do
        local v = rawget(_G, name);
        if type(v) == 'number' then total = bit and bit.bor and bit.bor(total, v) or total + v; end
    end
    return total;
end

local function avail(w, h)
    if imgui.GetContentRegionAvail then
        local ok, a, b = pcall(imgui.GetContentRegionAvail);
        if ok then
            if type(a) == 'table' then return a[1] or a.x or w, a[2] or a.y or h; end
            return a or w, b or h;
        end
    end
    return w, h;
end

-- The little pearl in the heading, in the shell's colour
local function pearlDot(rgba)
    if imgui.ColorButton then
        local ok = pcall(imgui.ColorButton, '##stinkpearl', rgba,
            flags('ImGuiColorEditFlags_NoTooltip', 'ImGuiColorEditFlags_NoPicker', 'ImGuiColorEditFlags_NoDragDrop'), { 12, 12 });
        if ok then return; end
    end
    colored(rgba, 'o');
end

local function chatPane(width, height)
    imgui.BeginChild('stinkshell_chat', { width, height }, rawget(_G, 'ImGuiChildFlags_Borders') or 1);
    local p = pearl().rgb;
    for _, line in ipairs(S.lines) do
        if line.kind == 'say' then
            local mine = S.me ~= nil and line.screen == S.me;
            colored(mine and WHITE or p, '<' .. line.screen .. '>');
            sameLine(5);
            colored(p, line.text, true);
        elseif line.kind == 'enter' or line.kind == 'leave' then
            colored(DIM, line.text, true);
        elseif line.kind == 'hardcore' then
            colored(GOLD, line.text, true);
        else
            colored(SOFT, line.text, true);
        end
    end
    if S.scroll and imgui.SetScrollHereY then
        imgui.SetScrollHereY(1.0);
        S.scroll = false;
    end
    imgui.EndChild();
end

local function membersPane(width, height)
    imgui.BeginChild('stinkshell_people', { width, height }, rawget(_G, 'ImGuiChildFlags_Borders') or 1);
    colored(GOLD, 'Members');
    if imgui.Separator then imgui.Separator(); end
    for _, name in ipairs(S.people) do
        colored(name == S.me and WHITE or SOFT, name);
    end
    imgui.EndChild();
end

local function optionsRow()
    local changed = false;
    local box = function(label, key)
        local v = { S.settings[key] };
        if imgui.Checkbox and imgui.Checkbox(label, v) then S.settings[key] = v[1]; changed = true; end
    end
    box('In chat log##ssl', 'log');
    sameLine(10);
    box('Joins too##ssj', 'joins');
    sameLine(10);
    box('Members##ssm', 'members');
    colored(SOFT, 'Pearl:');
    for _, p in ipairs(PEARLS) do
        sameLine(6);
        local picked = (p.name == pearl().name);
        local n = pushColors({ { 'ImGuiCol_Button', p.rgb }, { 'ImGuiCol_ButtonHovered', p.rgb }, { 'ImGuiCol_ButtonActive', p.rgb },
                               { 'ImGuiCol_Text', NAVY } });
        if imgui.Button((picked and '*' or ' ') .. '##pearl_' .. p.name, { 18, 16 }) then
            S.settings.color = p.name;
            changed = true;
        end
        if n > 0 then imgui.PopStyleColor(n); end
    end
    if changed then saveSettings(); end
end

local function render()
    if not (imgui and imgui.Begin) or not S.open[1] then return; end
    if imgui.SetNextWindowSize then
        imgui.SetNextWindowSize({ 440, 250 }, rawget(_G, 'ImGuiCond_FirstUseEver') or 4);
    end
    local p = pearl().rgb;
    local colors = pushColors({
        { 'ImGuiCol_WindowBg', NAVY }, { 'ImGuiCol_ChildBg', NAVY_IN }, { 'ImGuiCol_Border', EDGE },
        { 'ImGuiCol_Text', SILVER }, { 'ImGuiCol_FrameBg', NAVY_IN }, { 'ImGuiCol_FrameBgHovered', { 0.08, 0.12, 0.30, 0.95 } },
        { 'ImGuiCol_FrameBgActive', { 0.10, 0.15, 0.36, 1 } }, { 'ImGuiCol_Button', { 0.16, 0.22, 0.45, 1 } },
        { 'ImGuiCol_ButtonHovered', { 0.24, 0.32, 0.60, 1 } }, { 'ImGuiCol_ButtonActive', { 0.30, 0.40, 0.72, 1 } },
        { 'ImGuiCol_ScrollbarBg', { 0, 0, 0, 0 } }, { 'ImGuiCol_ScrollbarGrab', { 0.35, 0.40, 0.55, 0.8 } },
        { 'ImGuiCol_ScrollbarGrabHovered', SILVER }, { 'ImGuiCol_ScrollbarGrabActive', SILVER },
        { 'ImGuiCol_Separator', EDGE }, { 'ImGuiCol_CheckMark', p }, { 'ImGuiCol_ResizeGrip', { 0, 0, 0, 0 } },
        { 'ImGuiCol_ResizeGripHovered', EDGE }, { 'ImGuiCol_ResizeGripActive', SILVER },
        { 'ImGuiCol_TextSelectedBg', { 0.30, 0.40, 0.72, 0.6 } },
    });
    local vars = pushVars({
        { 'ImGuiStyleVar_WindowRounding', 6 }, { 'ImGuiStyleVar_ChildRounding', 4 }, { 'ImGuiStyleVar_FrameRounding', 3 },
        { 'ImGuiStyleVar_ScrollbarRounding', 3 }, { 'ImGuiStyleVar_WindowBorderSize', 1 }, { 'ImGuiStyleVar_FrameBorderSize', 0 },
        { 'ImGuiStyleVar_ChildBorderSize', 1 }, { 'ImGuiStyleVar_ScrollbarSize', 8 },
    });
    if imgui.Begin('Stinkshell###stinkshell', S.open, flags('ImGuiWindowFlags_NoTitleBar', 'ImGuiWindowFlags_NoCollapse')) then
        local w, h = avail(420, 230);
        -- heading: pearl, name, online count, buttons
        pearlDot(p);
        sameLine(6);
        colored(GOLD, 'Stinkshell');
        sameLine(8);
        colored(DIM, #S.people .. ' online');
        if S.waiting and now() - S.startedAt > 8 then
            sameLine(8);
            colored({ 1, 0.55, 0.45, 1 }, '(waiting for the launcher)');
        end
        if imgui.SetCursorPosX and imgui.GetWindowWidth then
            local ok, ww = pcall(imgui.GetWindowWidth);
            if ok and type(ww) == 'number' then
                sameLine(0);
                imgui.SetCursorPosX(ww - 76);
            else
                sameLine(10);
            end
        else
            sameLine(10);
        end
        if imgui.SmallButton then
            if imgui.SmallButton('...##ssopt') then S.options = not S.options; end
            sameLine(4);
            if imgui.SmallButton(' x ##ssclose') then S.open[1] = false; end
        end
        colored(DIM, MOTD, true);
        if S.options then optionsRow(); end
        if imgui.Separator then imgui.Separator(); end
        local _, left = avail(w, h);
        local paneH = math.max(60, left - 30);
        if S.settings.members then
            local side = 110;
            chatPane(math.max(150, w - side - 6), paneH);
            sameLine(6);
            membersPane(side, paneH);
        else
            chatPane(math.max(150, w), paneH);
        end
        colored(p, '/sl');
        sameLine(6);
        if imgui.PushItemWidth then imgui.PushItemWidth(math.max(100, w - 80)); end
        local enter = rawget(_G, 'ImGuiInputTextFlags_EnterReturnsTrue') or 32;
        if S.focus and imgui.SetKeyboardFocusHere then
            pcall(imgui.SetKeyboardFocusHere, 0);
            S.focus = false;
        end
        local pressed = imgui.InputText('##stinkshell_say', S.input, 200, enter);
        if imgui.PopItemWidth then imgui.PopItemWidth(); end
        sameLine(6);
        if imgui.Button('Say', { 44, 0 }) then pressed = true; end
        if pressed then
            say(S.input[1]);
            S.input[1] = '';
            if S.quick then
                S.open[1] = false;          -- (2.1) quick talk: back to the game after Enter
                S.quick = false;
            elseif imgui.SetKeyboardFocusHere then
                imgui.SetKeyboardFocusHere(-1);
            end
        end
    end
    imgui.End();
    if vars > 0 then imgui.PopStyleVar(vars); end
    if colors > 0 then imgui.PopStyleColor(colors); end
end

-- ---------------------------------------------------------------- the quick talk key (2.1)
local function queue(command)
    pcall(function() AshitaCore:GetChatManager():QueueCommand(-1, command); end);
end

local function bindKey()
    if S.bound then queue('/unbind ' .. S.bound); S.bound = nil; end
    local key = S.settings.key or '';
    if key ~= '' and key ~= 'off' and key:match('^[%^!@#+]*[%w]+$') then
        queue('/bind ' .. key .. ' /stink talk');
        S.bound = key;
    end
end

-- (2.2, the user: "just /sl like ctrl l does", not the panel) Alt+L opens the game's own chat line with "/sl " in it.
-- Ashita can't open the chat line itself, so once the Alt key is let go the add-on presses Space for you (the key
-- that opens the chat line), then puts "/sl " in it. keybd_event is the same way AutoBot turns the character.
local user32;
do
    local ok, ffi = pcall(require, 'ffi');
    if ok then
        pcall(function()
            ffi.cdef[[
                void __stdcall keybd_event(unsigned char bVk, unsigned char bScan, unsigned long dwFlags, uintptr_t dwExtraInfo);
                short __stdcall GetAsyncKeyState(int vKey);
            ]];
        end);
        local ok2, lib = pcall(ffi.load, 'user32');
        if ok2 then user32 = lib; end
    end
end

local VK_SPACE, SCAN_SPACE, VK_ALT, VK_CTRL, VK_SHIFT = 0x20, 0x39, 0x12, 0x11, 0x10;

local function chat() return AshitaCore:GetChatManager(); end

local function inputOpen()
    local ok, open = pcall(function() return chat():IsInputOpen(); end);
    return ok and open ~= nil and open ~= 0 and open ~= false;
end

local function held(vk)
    if not user32 then return false; end
    local ok, v = pcall(function() return user32.GetAsyncKeyState(vk); end);
    return ok and v ~= nil and v < 0;
end

local function prefill()
    return pcall(function() chat():SetInputText('/sl '); end);
end

local function quickTalk()
    if inputOpen() then
        prefill();
        return;
    end
    S.talk = { at = now(), pressed = false };
end

-- Called every frame while a quick talk is under way
local function talkTick()
    local t = S.talk;
    if not t then return; end
    if now() - t.at > 1.5 then                         -- the chat line never opened: say how to do it by hand
        S.talk = nil;
        tell('Press Space and type /sl to talk on the shell.');
        return;
    end
    if inputOpen() then
        S.talk = nil;
        prefill();
        return;
    end
    if not t.pressed then
        if held(VK_ALT) or held(VK_CTRL) or held(VK_SHIFT) then return; end   -- Alt+Space would open the window menu
        if not user32 then
            S.talk = nil;
            tell('Press Space and type /sl to talk on the shell.');
            return;
        end
        t.pressed = true;
        pcall(function()
            user32.keybd_event(VK_SPACE, SCAN_SPACE, 0, 0);
            user32.keybd_event(VK_SPACE, SCAN_SPACE, 2, 0);
        end);
    end
end

-- ---------------------------------------------------------------- events
ashita.events.register('load', 'stinkshell_load', function ()
    S.waiting = true;
    pcall(loadSettings);
    bindKey();
    -- (2.0) an add-on reload part way through a session: the lines already in in.txt were shown before, so they go to
    -- the panel only, not to the chat log again
    local d = dir();
    local f = d and io.open(d .. 'in.txt', 'r');
    if f then
        local keep = S.settings.log;
        S.settings.log = false;
        f:close();
        pcall(readIn);
        S.settings.log = keep;
    end
end);

ashita.events.register('unload', 'stinkshell_unload', function ()
    if S.bound then queue('/unbind ' .. S.bound); S.bound = nil; end
end);

ashita.events.register('d3d_present', 'stinkshell_present', function ()
    local t = now();
    if t - S.lastRead >= 0.5 then
        S.lastRead = t;
        local name = myName();
        if name and name ~= S.sentHello then
            S.name = name;
            if write('hello', '') then S.sentHello = name; end
        end
        pcall(readIn);
    end
    pcall(talkTick);
    render();
end);

local function onOff(word)
    word = (word or ''):lower();
    if word == 'on' then return true; elseif word == 'off' then return false; end
    return nil;
end

-- (2.3, Frost: "/sl into /cm so one wouldn't have to type the slash command before every single line")
local function setMode(on)
    S.mode = on and true or false;
    tell(S.mode and 'Chat mode: Stinkshell. Lines you type go to the shell; /cm s (or any other /cm) switches back.'
                 or 'Chat mode: back to the game\'s own.');
end

-- a line typed in Stinkshell chat mode: anything that is not a /command goes to the shell
local function modeLine(text)
    if not S.mode or type(text) ~= 'string' then return false; end
    local line = text:gsub('^%s+', '');
    if line == '' or line:sub(1, 1) == '/' then return false; end
    say(line);
    return true;
end

ashita.events.register('text_out', 'stinkshell_text_out', function (e)
    if e.blocked or e.injected then return; end
    if modeLine(e.message_modified or e.message) then e.blocked = true; end
end);

ashita.events.register('command', 'stinkshell_command', function (e)
    if not e.blocked and not e.injected and modeLine(e.command) then
        e.blocked = true;
        return;
    end
    local args = e.command:args();
    if #args == 0 then return; end
    local cmd = args[1]:lower();
    if cmd == '/cm' or cmd == '/chatmode' then
        local want = (args[2] or ''):lower();
        if want == 'sl' or want == 'stink' or want == 'stinkshell' then
            e.blocked = true;
            setMode(not S.mode);
        elseif S.mode then
            S.mode = false;     -- another chat mode: the game takes it from here
        end
        return;
    end
    if cmd == '/sl' then
        e.blocked = true;
        local text = e.command:match('^%S+%s+(.+)$');
        if text then say(text); else S.open[1] = not S.open[1]; S.quick = false; end
    elseif cmd == '/stink' or cmd == '/stinkshell' then
        e.blocked = true;
        local sub = (args[2] or ''):lower();
        if sub == 'who' then
            say('/who');
        elseif sub == 'mode' then
            local v = onOff(args[3]);
            if v == nil then v = not S.mode; end
            setMode(v);
        elseif sub == 'talk' then
            quickTalk();
        elseif sub == 'key' then
            local want = (args[3] or ''):lower();
            if want == '' then
                tell('Quick talk key: ' .. ((S.settings.key or '') ~= '' and S.settings.key ~= 'off' and S.settings.key or 'none') ..
                     '. /stink key !l (Alt+L), ^k (Ctrl+K), +l (Shift+L) or off.');
            elseif want == 'off' or want:match('^[%^!@#+]*[%w]+$') then
                S.settings.key = want;
                saveSettings();
                bindKey();
                tell(want == 'off' and 'Quick talk key: none.' or ('Quick talk key: ' .. want .. '.'));
            else
                tell('That is not a key Ashita knows. Try !l (Alt+L) or ^k (Ctrl+K).');
            end
        elseif sub == 'log' or sub == 'joins' then
            local v = onOff(args[3]);
            if v == nil then v = not S.settings[sub]; end
            S.settings[sub] = v;
            saveSettings();
            tell((sub == 'log' and 'Shell lines in your chat log: ' or 'Joins and leaves in your chat log: ') .. (v and 'on' or 'off') .. '.');
        elseif sub == 'color' or sub == 'colour' then
            local want = (args[3] or ''):lower();
            local found = false;
            for _, p in ipairs(PEARLS) do
                if p.name == want then found = true; end
            end
            if found then
                S.settings.color = want;
                saveSettings();
                tell('Pearl colour: ' .. want .. '.');
            else
                local names = {};
                for _, p in ipairs(PEARLS) do table.insert(names, p.name); end
                tell('Colours: ' .. table.concat(names, ', ') .. '.');
            end
        else
            S.open[1] = not S.open[1];
        end
    end
end);
