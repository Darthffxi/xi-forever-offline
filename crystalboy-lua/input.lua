-- crystalboy_lua/input.lua
-- Crystalboy Lua -- XI Forever Offline.
--
-- M2 input mapper, observed-ID pass.
-- Produces the exact input_state shape consumed by core_adapter.advance_frame():
--   { right, left, up, down, a, b, select, start }
--
-- Keyboard:
--   key_data events maintain a held-key table from e.key/e.down transitions.
--   Mapped keys are blocked via e.blocked while the Crystalboy window is active.
--   key_state blocking is attempted safely for held/repeat suppression.
--
-- Gamepad:
--   xinput_button.e.button reports observed FFXI button IDs, not standard
--   XInput bitmask values in this build. We maintain a held-button table from
--   those transitions.
--   xinput_state is used only for optional left-stick D-pad mapping and probe
--   diagnostics.

local bit = require('bit');
local ffi = require('ffi');

local Input = {};

---------------------------------------------------------------------
-- Diagnostics: one report per context per session.
---------------------------------------------------------------------
local reported = {};
local function diag(context, msg)
    -- (2026-12-07, shandi235, Dexee) these notes are for debugging only: shown in chat only after /cb diag on
    -- (rawset(_G, 'CB_DIAG', true)); an XInput controller printed one at every log in
    if not rawget(_G, 'CB_DIAG') then return; end
    if reported[context] then return; end
    reported[context] = true;
    print(('[crystalboy] DIAG input.%s: %s'):fmt(tostring(context), tostring(msg)));
end

-- Temporary probe enable functions removed.

---------------------------------------------------------------------
-- Observed FFXI/Ashita keyboard codes.
-- These were confirmed by /cb probe on the current build.
---------------------------------------------------------------------
local OBSERVED_KEY = {
    Up        = 0xC8,
    Down      = 0xD0,
    Left      = 0xCB,
    Right     = 0xCD,
    Enter     = 0x1C,
    LShift    = 0x2A,
    RShift    = 0x36,
    Z         = 0x2C,
    X         = 0x2D,
};

local KEY_NAME_TO_DIK = {
    ['Up']        = OBSERVED_KEY.Up,
    ['Down']      = OBSERVED_KEY.Down,
    ['Left']      = OBSERVED_KEY.Left,
    ['Right']     = OBSERVED_KEY.Right,
    ['Enter']     = OBSERVED_KEY.Enter,
    ['Shift']     = OBSERVED_KEY.LShift,
    ['LShift']    = OBSERVED_KEY.LShift,
    ['RShift']    = OBSERVED_KEY.RShift,
    ['Z']         = OBSERVED_KEY.Z,
    ['X']         = OBSERVED_KEY.X,
};

local function normalize_keybind(value)
    if value == nil then return nil end
    local n = tonumber(value);
    if n and math.floor(n) == n and n >= 1 then
        return n;
    end
    if type(value) == 'string' then
        local code = KEY_NAME_TO_DIK[value];
        if code then return code end
        diag('keybind string', ('unrecognized key name: %s'):fmt(value));
    end
    return nil;
end

---------------------------------------------------------------------
-- Observed FFXI/Ashita gamepad button IDs.
-- These are NOT standard XINPUT_GAMEPAD_* bitmask values.
---------------------------------------------------------------------
local OBSERVED_XBTN = {
    DpadUp    = 0,
    DpadDown  = 1,
    DpadLeft  = 2,
    DpadRight = 3,
    Start     = 4,
    Select    = 5,
    Back      = 5,
    A         = 12,
    B         = 13,
    X         = 14,
    Y         = 15,
};

local XBTN_NAME_TO_ID = {
    ['DpadUp']    = OBSERVED_XBTN.DpadUp,
    ['DpadDown']  = OBSERVED_XBTN.DpadDown,
    ['DpadLeft']  = OBSERVED_XBTN.DpadLeft,
    ['DpadRight'] = OBSERVED_XBTN.DpadRight,
    ['Start']     = OBSERVED_XBTN.Start,
    ['Select']    = OBSERVED_XBTN.Select,
    ['Back']      = OBSERVED_XBTN.Back,
    ['A']         = OBSERVED_XBTN.A,
    ['B']         = OBSERVED_XBTN.B,
    ['X']         = OBSERVED_XBTN.X,
    ['Y']         = OBSERVED_XBTN.Y,
};

local function normalize_gamepad_bind(value)
    if value == nil then return nil end
    local n = tonumber(value);
    if n and math.floor(n) == n and n >= 0 then
        return n; -- observed FFXI button ID
    end
    if type(value) == 'string' then
        local id = XBTN_NAME_TO_ID[value];
        if id ~= nil then return id end
        diag('gamepad bind', ('unrecognized gamepad name: %s'):fmt(value));
    end
    return nil;
end

---------------------------------------------------------------------
-- State.
---------------------------------------------------------------------
local key_down = {};          -- [DIK code] = true while held
local bound_keys = {};         -- [DIK code] = true for mapped keyboard keys
local gamepad_ids = {};        -- [control name] = observed FFXI button ID
local xbtn_down = {};          -- [observed FFXI button ID] = true while held
local stick_deadzone = 0.5;    -- 0..1, applied to left stick if readable
local active = false;          -- when true, Crystalboy input is live and FFFXI input is suppressed

local CONTROLS = { 'a', 'b', 'select', 'start', 'up', 'down', 'left', 'right' };

local function rebuild_bound_keys()
    bound_keys = {};
    local kb = Input.binds and Input.binds.keyboard or nil;
    if type(kb) ~= 'table' then return end;

    for _, control in ipairs(CONTROLS) do
        local dik = normalize_keybind(kb[control]);
        if dik then
            bound_keys[dik] = true;
        end
    end
end

local function rebuild_gamepad_ids()
    gamepad_ids = {};
    local gp = Input.binds and Input.binds.gamepad or nil;
    if type(gp) ~= 'table' then return end;

    for _, control in ipairs(CONTROLS) do
        local id = normalize_gamepad_bind(gp[control]);
        if id ~= nil then
            gamepad_ids[control] = id;
        end
    end
end

local function migrate_binds()
    local binds = Input.binds;
    if type(binds) ~= 'table' then return end;

    -- Keyboard migration: old standard DIK_Z was 0x2B, observed Z is 0x2C.
    if type(binds.keyboard) == 'table' then
        if tonumber(binds.keyboard.a) == 0x2B then
            binds.keyboard.a = OBSERVED_KEY.Z;
        end
        if tonumber(binds.keyboard.b) == 0x2C and tonumber(binds.keyboard.a) ~= OBSERVED_KEY.X then
            -- If A was already migrated to Z=0x2C, old X=0x2D may be safer for B.
            binds.keyboard.b = OBSERVED_KEY.X;
        end
    end

    -- Gamepad migration: replace legacy names with observed IDs.
    if type(binds.gamepad) == 'table' then
        local gp = binds.gamepad;
        for _, control in ipairs(CONTROLS) do
            local v = gp[control];
            if type(v) == 'string' and XBTN_NAME_TO_ID[v] ~= nil then
                gp[control] = XBTN_NAME_TO_ID[v];
            end
        end

        -- Do NOT migrate small observed FFXI button IDs using old XInput masks.
        -- In this build, observed IDs 1..5 are real gamepad buttons and collide
        -- with legacy XINPUT_GAMEPAD_* mask values.

    end
end

---------------------------------------------------------------------
-- Safe XInput access helpers.
--
-- Stick mapping is optional. Button input now comes from xinput_button IDs.
---------------------------------------------------------------------
local function try_gamepad_fields(obj)
    local results = {};

    -- Direct field style: obj.Gamepad.wButtons
    local ok, gp = pcall(function() return obj.Gamepad end);
    if ok and type(gp) == 'cdata' then
        local ok2, w, lx, ly = pcall(function()
            return tonumber(gp.wButtons), tonumber(gp.sThumbLX), tonumber(gp.sThumbLY);
        end);
        if ok2 then
            results[#results + 1] = {
                source = 'direct',
                wButtons = w or 0,
                sThumbLX = lx or 0,
                sThumbLY = ly or 0,
            };
        end
    end

    -- Pointer style: obj[0].Gamepad.wButtons
    ok, gp = pcall(function() return obj[0].Gamepad end);
    if ok and type(gp) == 'cdata' then
        local ok2, w, lx, ly = pcall(function()
            return tonumber(gp.wButtons), tonumber(gp.sThumbLX), tonumber(gp.sThumbLY);
        end);
        if ok2 then
            results[#results + 1] = {
                source = 'pointer',
                wButtons = w or 0,
                sThumbLX = lx or 0,
                sThumbLY = ly or 0,
            };
        end
    end

    return results;
end

local function read_xinput_state(e)
    if e == nil then return nil end;
    if e.state == nil then return nil end;

    local candidates = try_gamepad_fields(e.state);
    if #candidates > 0 then
        for _, c in ipairs(candidates) do
            if c.wButtons ~= 0 or c.sThumbLX ~= 0 or c.sThumbLY ~= 0 then
                return c;
            end
        end
        return candidates[1];
    end

    diag('xinput_state read', 'no readable Gamepad fields found on e.state');
    return nil;
end

local function write_xinput_state_modified(e)
    if e == nil then return false end;
    if e.state_modified == nil then
        diag('state_modified missing', 'e.state_modified is nil');
        return false;
    end

    local ok, err = pcall(function()
        e.state_modified.Gamepad.wButtons = 0;
        e.state_modified.Gamepad.bLeftTrigger = 0;
        e.state_modified.Gamepad.bRightTrigger = 0;
        e.state_modified.Gamepad.sThumbLX = 0;
        e.state_modified.Gamepad.sThumbLY = 0;
        e.state_modified.Gamepad.sThumbRX = 0;
        e.state_modified.Gamepad.sThumbRY = 0;
    end);

    if ok then
        return true;
    end

    ok, err = pcall(function()
        local gp = e.state_modified[0].Gamepad;
        gp.wButtons = 0;
        gp.bLeftTrigger = 0;
        gp.bRightTrigger = 0;
        gp.sThumbLX = 0;
        gp.sThumbLY = 0;
        gp.sThumbRX = 0;
        gp.sThumbRY = 0;
    end);

    if ok then
        return true;
    end

    diag('state_modified write', tostring(err));
    return false;
end

---------------------------------------------------------------------
-- Public API.
---------------------------------------------------------------------

function Input.init(binds, deadzone)
    Input.binds = binds;

    if type(deadzone) == 'number' then
        stick_deadzone = math.max(0, math.min(1, deadzone));
    elseif type(Input.binds) == 'table' and type(Input.binds.stick_deadzone) == 'number' then
        stick_deadzone = math.max(0, math.min(1, Input.binds.stick_deadzone));
    else
        stick_deadzone = 0.5;
    end

    migrate_binds();
    rebuild_bound_keys();
    rebuild_gamepad_ids();
end

-- (XI: Forever Offline) the controls window (keys.lua): rebuild after a change, and see presses while a "Set" waits.
-- Input.on_press(kind, code) returns true when it took the press ('keyboard' scan code / 'gamepad' button id).
Input.on_press = nil;

function Input.rebuild()
    rebuild_bound_keys();
    rebuild_gamepad_ids();
end

function Input.set_active(value)
    local new = value and true or false;
    active = new;
    if not active then
        key_down = {};
        xbtn_down = {};
    end
end




-- Returns the exact input_state table consumed by Adapter.advance_frame().
function Input.poll()
    local state = {
        right  = false,
        left   = false,
        up     = false,
        down   = false,
        a      = false,
        b      = false,
        select = false,
        start  = false,
    };

    if not active then
        return state;
    end

    -- Keyboard.
    local kb = Input.binds and Input.binds.keyboard or nil;
    if type(kb) == 'table' then
        for _, control in ipairs(CONTROLS) do
            local dik = normalize_keybind(kb[control]);
            if dik and key_down[dik] then
                state[control] = true;
            end
        end
    end

    -- Gamepad buttons from observed xinput_button IDs.
    for _, control in ipairs(CONTROLS) do
        local id = gamepad_ids[control];
        if id ~= nil and xbtn_down[id] then
            state[control] = true;
        end
    end

     -- Optional left stick as deadzoned D-pad overlay, only if readable.
    local gp_state = Input.last_gamepad_state;
    if type(gp_state) == 'table' then
        local dz = math.floor(stick_deadzone * 32768 + 0.5);
        if gp_state.sThumbLX < -dz then state.left = true end;
        if gp_state.sThumbLX >  dz then state.right = true end;
        if gp_state.sThumbLY < -dz then state.up = true end;
        if gp_state.sThumbLY >  dz then state.down = true end;
    end

    return state;
end

---------------------------------------------------------------------
-- Event handlers.
---------------------------------------------------------------------

ashita.events.register('key_data', 'cb_key_data', function(e)
    local key = tonumber(e.key);
    if not key then return end;

    local was = key_down[key];
    key_down[key] = e.down and true or false;

    if e.down and not was and Input.on_press then
        local ok, took = pcall(Input.on_press, 'keyboard', key);
        if ok and took then
            e.blocked = true;
            return;
        end
    end

    if active and bound_keys[key] then
        e.blocked = true;
    end
end);

ashita.events.register('key_state', 'cb_key_state', function(e)
    if not active then return end;

    -- Keep the old e.blocked attempt for compatibility, but do not rely on it.
    pcall(function()
        e.blocked = true;
    end);

    -- Continuous keyboard suppression while Crystalboy is active:
    -- clear mapped key bytes from the raw 256-byte DirectInput state buffer.
    local ok, err = pcall(function()
        local ptr = nil;

        if type(e.data_raw) == 'userdata' then
            ptr = e.data_raw;
        elseif type(e.data) == 'userdata' then
            ptr = e.data;
        else
            return false, 'no usable key_state pointer';
        end

        local buf = ffi.cast('uint8_t*', ptr);
        if not buf then
            return false, 'ffi.cast failed';
        end

        for dik in pairs(bound_keys) do
            if type(dik) == 'number' and dik >= 0 and dik < 256 then
                if buf[dik] ~= 0 then
                    buf[dik] = 0;
                end
            end
        end

        return true, nil;
    end);

    if not ok then
        diag('key_state raw clear', tostring(err));
    end
end);

ashita.events.register('xinput_button', 'cb_xinput_button', function(e)
    local button = tonumber(e.button);

    -- Maintain held gamepad state from observed FFXI button IDs.
    if button ~= nil then
        local down;
        local s = e.state;

        if type(s) == 'boolean' then
            down = s and true or false;
        elseif type(s) == 'number' then
            -- Common XInput-style state values: 1/true pressed, 0/false released.
            down = (s ~= 0);
        else
            down = e.down and true or false;
        end

        local was = xbtn_down[button];
        xbtn_down[button] = down;

        if down and not was and Input.on_press then
            local ok, took = pcall(Input.on_press, 'gamepad', button);
            if ok and took then
                e.blocked = true;
                return;
            end
        end
    end

    if active then
        e.blocked = true;
    end
end);

ashita.events.register('xinput_state', 'cb_xinput_state', function(e)
    local gp = read_xinput_state(e);
    if type(gp) == 'table' then
        Input.last_gamepad_state = {
            wButtons  = tonumber(gp.wButtons) or 0,
            sThumbLX  = tonumber(gp.sThumbLX) or 0,
            sThumbLY  = tonumber(gp.sThumbLY) or 0,
        };
    else
        diag('xinput_state', 'failed to read gamepad state');
    end

    if active then
        write_xinput_state_modified(e);
    end
end);


return Input;
