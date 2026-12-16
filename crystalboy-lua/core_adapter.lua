-- crystalboy_lua/core_adapter.lua
-- Crystalboy Lua -- XI Forever Offline.
--
-- M3 visible-core sanity pass.
--
-- This is the ONLY file allowed to touch LuaGB internals.
--
-- Contract consumed by the rest of the addon:
--   Adapter.init()                          -> returns true on success
--   Adapter.load_rom(data, alias)           -> returns rom_identity(string) or nil
--   Adapter.advance_frame(input_state)      -> advances one core frame
--   Adapter.get_framebuffer()               -> string byte-data, 160x144x4 BGRA
--   Adapter.read_memory(addr, bank, size)   -> M5 stub
--   Adapter.serialize()/deserialize(bytes)  -> M4 stubs
--
-- VERSION STAMP: crystalboy_lua.lua prints this at load. If the chat does
-- not show this version, the file on disk is stale.

local bit = require('bit');
local ffi = require('ffi');

-- M3A audio: Windows waveOut APIs live in winmm.dll.
-- Load it explicitly so FFI can resolve waveOutOpen/waveOutWrite/etc.
local Audio = require('audio');

local Adapter = {};
Adapter.VERSION = '0.6.2-m4-save-state-wired';
Adapter.FRAME_W  = 160;
Adapter.FRAME_H  = 144;
Adapter.frame_number = 0;

-- Preallocated framebuffer buffer: 160*144*4 = 92160 bytes, BGRA order.
-- Start black so we never upload uninitialized memory before first valid frame.
Adapter.pixel_data = string.rep('\0', Adapter.FRAME_W * Adapter.FRAME_H * 4);

---------------------------------------------------------------------
-- Diagnostics: one report per context per session.
---------------------------------------------------------------------
local reported = {};
local function diag(context, msg)
    if reported[context] then return end;
    reported[context] = true;
    print(('[crystalboy] DIAG %s: %s'):fmt(tostring(context), tostring(msg)));
end

-- No temporary input-verify state remains after M3 validation. Edit 1




---------------------------------------------------------------------
-- Permanent LuaGB module path setup.
--
-- The vendored core lives under:
--   <addon_dir>/gameboy/...
--
-- Some internal requires use root-relative slash names such as:
--   require('gameboy/graphics')
--
-- Those must resolve to:
--   <addon_dir>/gameboy/graphics/init.lua
--
-- This is adapter-only environment setup. Vendored files are not modified.
---------------------------------------------------------------------
local function native_sep()
    local c = package.config and package.config:sub(1, 1) or '/';
    return c;
end

local function get_addon_dir()
    local info = debug.getinfo(1, 'S') or {};
    local src = info.source or '';
    local path = src:match('^@(.*)$') or src;

    local sep = native_sep();

    for i = #path, 1, -1 do
        if path:sub(i, i) == sep then
            return path:sub(1, i - 1);
        end
    end

    return nil;
end

local ADDON_DIR = get_addon_dir();
local SEP = native_sep();

if ADDON_DIR then
    package.path = table.concat({
        ADDON_DIR .. SEP .. '?.lua',
        ADDON_DIR .. SEP .. '?/init.lua',
        package.path,
    }, ';');
else
    diag('m3.addon_dir', 'could not determine addon directory from core_adapter source path');
end

---------------------------------------------------------------------
-- LuaGB core state.
---------------------------------------------------------------------
local Gameboy = nil;
local gb = nil;
local active_rom_identity = nil;
local core_ready = false;
local first_valid_frame_seen = false;

---------------------------------------------------------------------
-- Packaged ROM manifest.
--
-- This is intentionally a packaged-file manifest, not an arbitrary file
-- loader. Only files listed here and located under <addon_dir>/roms/
-- may be scanned or loaded.
--
-- Future expansion can add more packaged filenames here as they ship.
-- Cartridge-to-ROM matching still uses the ROM header title, not filename.
---------------------------------------------------------------------



local PACKAGED_ROMS = {
    -- ffxi    = 'FFXI-Adventure.gb',   -- (XI: Forever Offline) Sunie's test ROM, not shipped with the kit
    -- (2026-12-14, Hurami: keep Forever XI Duel, take out the rest) Legend of Jueno and Dragonland no longer ship.
    duel = 'Forever XI Duel.gbc',
    flappy = 'Flappy Moogle.gbc',       -- Gobbiebag Part III
    folk = 'Forever Folk.gbc',          -- Gobbiebag Part IV
    hexpop = 'Hex Pop.gbc',             -- (2026-12-15) Gobbiebag Part V: Hex Pop! / Shantotto's Spire
};

-- Dev-only direct boot alias used by hidden /cb devmodeon flow.
-- This is not a user-facing arbitrary ROM loader.
local DEV_DIRECT_ROM_ALIAS = 'ffxi';



---------------------------------------------------------------------
-- File helpers.
---------------------------------------------------------------------
local function rom_path_for(alias)
    alias = tostring(alias or ''):lower();
    local filename = PACKAGED_ROMS[alias];
    if not filename then return nil end;
    if not ADDON_DIR then return nil end;
    return ADDON_DIR .. SEP .. 'roms' .. SEP .. filename;
end

local function read_rom_file(path)
    local f, err = io.open(path, 'rb');
    if not f then
        return nil, ('could not open %s: %s'):format(tostring(path), tostring(err));
    end

    local ok, data = pcall(function()
        local d = f:read('a');
        f:close();
        return d;
    end);

    if not ok then
        f:close();
        return nil, ('read failed: %s'):format(tostring(data));
    end

    if type(data) ~= 'string' or #data == 0 then
        return nil, 'empty ROM data';
    end

    return data;
end

-- Extract the internal Game Boy/Game Boy Color title from a ROM header.
-- Header title is bytes 0x134 through 0x143 inclusive.
local function extract_rom_header_title(data)
    if type(data) ~= 'string' or #data < (0x144) then
        return nil;
    end

    local raw = data:sub(0x135, 0x144); -- Lua strings are 1-based.
    local title = raw:gsub('%z', ' ');
    return title;
end

-- Normalize a ROM/cartridge title for comparison.
-- This mirrors cartridges.norm_title() but is kept adapter-local so the
-- adapter can scan packaged ROMs without requiring cartridge logic.
local function norm_rom_title(s)
    return (tostring(s or ''):upper():gsub('[^%w]', ''));
end

-- Scan only the packaged ROM manifest under <addon_dir>/roms/.
-- Returns a list of entries shaped like:
--   {
--       alias = 'dragonland',
--       file_name = 'Dragonland 1.gbc',
--       path = '<addon_dir>/roms/Dragonland 1.gbc',
--       header_title_raw = 'DRAGONLAND 1        ',
--       header_title_norm = 'DRAGONLAND1',
--   }
function Adapter.scan_packaged_roms()
    local out = {};

    if not ADDON_DIR then
        diag('m3.rom_scan', 'could not determine addon directory');
        return out;
    end

    for alias, filename in pairs(PACKAGED_ROMS) do
        local path = ADDON_DIR .. SEP .. 'roms' .. SEP .. filename;
        local data, err = read_rom_file(path);

        if not data then
            diag(
                ('m3.rom_scan.%s'):format(tostring(alias)),
                tostring(err)
            );
        else
            local raw_title = extract_rom_header_title(data);
            out[#out + 1] = {
                alias             = tostring(alias),
                file_name         = filename,
                path              = path,
                header_title_raw  = raw_title,
                header_title_norm = norm_rom_title(raw_title),
            };
        end
    end

    return out;
end

-- Read a packaged ROM by manifest alias.
-- This is still not arbitrary file loading: alias must exist in PACKAGED_ROMS.
function Adapter.read_packaged_rom(alias)
    local path = rom_path_for(alias);
    if not path then
        return nil, ('unknown packaged ROM alias: %s'):format(tostring(alias));
    end

    return read_rom_file(path);
end

function Adapter.close_audio()
    Audio.close();
end

local AUDIO_SAMPLE_RATE = 32768;
local AUDIO_CHANNELS   = 2;

-- LuaGB mixed samples are floats in [-1, 1] per channel (channel sum / 4,
-- scaled by NR50 volume). Vendored buffer is 0-indexed, interleaved L,R
-- pairs, 1024 entries per buffer-full callback. Convert to 16-bit
-- little-endian interleaved stereo PCM.
local function lua_number_to_pcm16(value)
    local v = tonumber(value);
    if not v then return 0 end;

    if v < -1 then v = -1 end;
    if v > 1 then v = 1 end;

    local s = math.floor(v * 32767 + (v >= 0 and 0.5 or -0.5));
    if s < 0 then s = s + 65536 end;  -- two's complement

    return s;
end

local function convert_lua_gb_audio_buffer(buffer)
    if type(buffer) ~= 'table' then
        return nil;
    end

    local out = {};

    -- Iterate pairs on the 0-indexed contract: even = left, odd = right.
    -- Do NOT use #buffer; it is unreliable on a 0-based table.
    for i = 0, 1022, 2 do
        local l = buffer[i];
        local r = buffer[i + 1];
        if l == nil or r == nil then break end;

        local sl = lua_number_to_pcm16(l);
        local sr = lua_number_to_pcm16(r);

        out[#out + 1] = string.char(
            bit.band(sl, 0xFF), bit.band(bit.rshift(sl, 8), 0xFF),
            bit.band(sr, 0xFF), bit.band(bit.rshift(sr, 8), 0xFF)
        );
    end

    if #out == 0 then
        return nil;
    end

    return table.concat(out);
end

local AUDIO_BLOCK_BYTES = 2048;

local function enqueue_audio_pcm(pcm)
    Audio.enqueue(pcm);
end

-- HOT PATH: fires from inside the core's per-sample generation loop.
-- A pcall here aborts JIT compilation of that entire loop on every call.
-- Errors are caught by the burst-level pcall in advance_realtime instead.
local function on_lua_gb_audio_buffer_full(buffer)
    local pcm = convert_lua_gb_audio_buffer(buffer);
    if not pcm then return end;

    enqueue_audio_pcm(pcm);
end

local function flush_audio_queue(max_bytes)
    Audio.flush(max_bytes or AUDIO_BLOCK_BYTES);
end



local function attach_audio_callback()
    local audio = gb and gb.audio;

    if type(audio) ~= 'table' then
        return false;
    end

    local ok, err = pcall(function()
        if type(audio.on_buffer_full) == 'function' then
            audio.on_buffer_full(on_lua_gb_audio_buffer_full);
            return true;
        end
    end);

    if not ok then
        diag('m3a.audio.attach_callback', tostring(err));
        return false;
    end

    return true;
end

---------------------------------------------------------------------
-- Core initialization.
---------------------------------------------------------------------
local function init_core()
    if core_ready then
        return true, nil;
    end

    local ok, err = pcall(function()
        Gameboy = require('gameboy/init');
    end);

    if not ok or type(Gameboy) ~= 'table' or type(Gameboy.new) ~= 'function' then
        diag(
            'm3.core_init',
            ('require gameboy/init failed: %s'):format(tostring(err))
        );
        return false, tostring(err);
    end

    local ok2, gb_err = pcall(function()
        -- This vendored LuaGB build expects an overrides table.
        gb = Gameboy.new({});
    end);


    if not ok2 or type(gb) ~= 'table' then
        diag(
            'm3.core_init',
            ('Gameboy.new failed: %s'):format(tostring(gb_err))
        );
        return false, tostring(gb_err);
    end

    attach_audio_callback();

    -- EXPERIMENT A: forbid compiling the outer frame drivers. These loops
    -- spawn oversized traces that abort every frame (unroll limit), wasting
    -- compiler time and mcode. Inner loops still get traced independently.
    local ok_jit, jitmod = pcall(require, 'jit');
    if ok_jit and type(jitmod) == 'table' and type(jitmod.off) == 'function' then
        pcall(function() jitmod.off(gb.run_until_vblank); end);
        pcall(function() jitmod.off(gb.run_until_hblank); end);
    end

    core_ready = true;
    return true, nil;
end



---------------------------------------------------------------------
-- ROM loading.
---------------------------------------------------------------------
function Adapter.load_rom(data, alias)
    if type(data) ~= 'string' or #data == 0 then
        local err = 'no ROM data supplied';
        diag('m3.load_rom', err);
        return nil, err;
    end

    local ok, init_err = init_core();
    if not ok then
        local err = ('core init failed: %s'):format(tostring(init_err));
        diag('m3.load_rom', err);
        return nil, err;
    end

    local identity = tostring(alias or 'unknown'):lower();

    local ok2, load_err = pcall(function()
        gb.cartridge.load(data, #data);
        gb:reset();
    end);

    if not ok2 then
        local err = ('%s: cartridge load/reset failed: %s'):format(identity, tostring(load_err));
        diag('m3.load_rom', err);
        return nil, err;
    end

    active_rom_identity = identity;
    Adapter.frame_number = 0;
    first_valid_frame_seen = false;

    -- Reset visible buffer to black until the core produces a valid frame.
    Adapter.pixel_data = string.rep('\0', Adapter.FRAME_W * Adapter.FRAME_H * 4);

    return identity, nil;
end


---------------------------------------------------------------------
-- Input translation.
--
-- M2 input_state shape:
--   { right, left, up, down, a, b, select, start }
--
-- LuaGB key bit values:
--   right=1, left=2, up=4, down=8, a=16, b=32, select=64, start=128
---------------------------------------------------------------------
local function input_state_signature(t)
    t = t or {};
    return table.concat({
        tostring(t.right),
        tostring(t.left),
        tostring(t.up),
        tostring(t.down),
        tostring(t.a),
        tostring(t.b),
        tostring(t.select),
        tostring(t.start),
    }, ',');
end

local function core_keys_signature(keys)
    if type(keys) ~= 'table' then return 'missing' end;
    return table.concat({
        tostring(keys.right),
        tostring(keys.left),
        tostring(keys.up),
        tostring(keys.down),
        tostring(keys.A),
        tostring(keys.B),
        tostring(keys.select),
        tostring(keys.start),
    }, ',');
end


local function apply_input(input_state)
    if not core_ready or type(gb) ~= 'table' then return end;

    local input = input_state or {};

    gb.input.keys.Right   = input.right   and 1 or 0;
    gb.input.keys.Left    = input.left    and 1 or 0;
    gb.input.keys.Up      = input.up      and 1 or 0;
    gb.input.keys.Down    = input.down    and 1 or 0;
    gb.input.keys.A       = input.a       and 1 or 0;
    gb.input.keys.B       = input.b       and 1 or 0;
    gb.input.keys.Select  = input.select  and 1 or 0;
    gb.input.keys.Start   = input.start   and 1 or 0;

    if type(gb.input) == 'table' and type(gb.input.update) == 'function' then
        gb.input.update();
    end
end




---------------------------------------------------------------------
-- Frame stepping.
--
-- Use the vendored core's own vblank method when available. This also calls
-- gb.audio.update() in this LuaGB build, which is required for M3A audio.
---------------------------------------------------------------------
-- HOT PATH: per-frame pcall boundaries abort JIT trace compilation.
-- M3 validated this call is safe, so run it directly; existence is
-- checked once, not per frame.
local step_checked = false;

local function step_one_frame()
    if not core_ready or type(gb) ~= 'table' then
        return false, 'core missing';
    end

    if not step_checked then
        if type(gb.run_until_vblank) ~= 'function' then
            diag('m3.step', 'gb:run_until_vblank missing');
            return false, 'gb:run_until_vblank missing';
        end
        step_checked = true;
    end

    gb:run_until_vblank();
    return true, nil;
end



---------------------------------------------------------------------
-- Framebuffer validation.
--
-- LuaGB visible screen:
--   gb.graphics.game_screen[y][x] = { r, g, b }
--   y = 0..143
--   x = 0..159
---------------------------------------------------------------------
local function check_game_screen_readable()
    if not core_ready or type(gb) ~= 'table' then
        return false, 'core missing';
    end

    local src = gb.graphics and gb.graphics.game_screen or nil;

    if type(src) ~= 'table' then
        return false, 'game_screen missing';
    end

    for y = 0, Adapter.FRAME_H - 1 do
        local row = src[y];
        if type(row) ~= 'table' then
            return false, ('missing game_screen row %d'):format(y);
        end

        for x = 0, Adapter.FRAME_W - 1 do
            local px = row[x];
            if type(px) ~= 'table' or #px < 3 then
                return false, ('missing pixel y=%d x=%d'):format(y, x);
            end
        end
    end

    return true;
end

---------------------------------------------------------------------
-- Framebuffer conversion.
--
-- Crystalboy render pipeline expects:
--   width=160 height=144 bytes_per_pixel=4 order=B,G,R,A alpha=0xFF
---------------------------------------------------------------------
local function convert_game_screen()
    if not core_ready or type(gb) ~= 'table' then
        return nil, 'core missing';
    end

    local src = gb.graphics and gb.graphics.game_screen or nil;

    if type(src) ~= 'table' then
        return nil, 'game_screen missing';
    end

    local rows = {};

    for y = 0, Adapter.FRAME_H - 1 do
        local row = src[y];
        if type(row) ~= 'table' then
            return nil, ('missing game_screen row %d'):format(y);
        end

        local out_row = {};

        for x = 0, Adapter.FRAME_W - 1 do
            local px = row[x];
            if type(px) ~= 'table' or #px < 3 then
                return nil, ('missing pixel y=%d x=%d'):format(y, x);
            end

            local r = tonumber(px[1]) or 0;
            local g = tonumber(px[2]) or 0;
            local b = tonumber(px[3]) or 0;

            -- Clamp to valid byte range before string.char().
            if r < 0 then r = 0 elseif r > 255 then r = 255 end
            if g < 0 then g = 0 elseif g > 255 then g = 255 end
            if b < 0 then b = 0 elseif b > 255 then b = 255 end

            out_row[x + 1] = string.char(b, g, r, 0xFF);
        end

        rows[y + 1] = table.concat(out_row);
    end

    return table.concat(rows), Adapter.FRAME_W, Adapter.FRAME_H;
end

---------------------------------------------------------------------
-- Public adapter API.
---------------------------------------------------------------------
function Adapter.is_ready()
    return core_ready == true and type(gb) == 'table' and active_rom_identity ~= nil;
end

-- Temporary M3 input verify command support removed. --edit 5

function Adapter.init()
    local ok, err = init_core();
    if not ok then
        diag('m3.init', ('core init failed: %s'):format(tostring(err)));
        return false;
    end

    -- M3 ROM loading is now driven by the entry point after inventory/ROM
    -- selection. Adapter.init() only prepares the core.
    return true;
end



---------------------------------------------------------------------
-- M3A audio sample extraction.
--
-- Vendored LuaGB audio contract:
--   gb.audio.buffer contains interleaved stereo numbers:
--     left, right, left, right...
--   Up to 1024 channel samples are produced before the buffer-full callback.
--   Sample rate is 32 kHz based on 128 system clocks per sample.
--
-- We register audio.on_buffer_full() and convert that mixed buffer to PCM.
---------------------------------------------------------------------





local first_frame_diag_done = false;

function Adapter.advance_frame(input_state)
    if not core_ready or type(gb) ~= 'table' then
        diag('m3.advance', 'core not ready');
        return;
    end

    apply_input(input_state);

    local ok, step_err = step_one_frame();

    if not ok then
        Adapter.frame_number = (Adapter.frame_number + 1) % 1000000;
        return;
    end

    -- Audio callback only enqueues PCM. Flush a small bounded amount here so
    -- waveOut work does not block the LuaGB core during run_until_vblank().
    flush_audio_queue(AUDIO_BLOCK_BYTES);

    local data, conv_err = convert_game_screen();



    if type(data) == 'string' and #data == Adapter.FRAME_W * Adapter.FRAME_H * 4 then
        Adapter.pixel_data = data;
        first_valid_frame_seen = true;

        if not first_frame_diag_done then
            first_frame_diag_done = true;
            diag(
                'm3.first_frame',
                ('frame=%d len=%d'):format(Adapter.frame_number, #data)
            );
        end
    else
        diag('m3.framebuffer.convert', tostring(conv_err));
    end

    Adapter.frame_number = (Adapter.frame_number + 1) % 1000000;
end

---------------------------------------------------------------------
-- Fixed-rate pacing (SCOPE M3 item 7, justified by observation).
--
-- Production must target real-time GB speed, not the d3d_present rate.
-- Target is 70224 dot-clock cycles at 4194304 Hz per frame. Surplus
-- present rate yields occasional zero-frame presents; lag spikes are
-- clamped and resynced so we never enter a catch-up spiral.
---------------------------------------------------------------------
local GB_DOT_CLOCK = 4194304;
local FRAME_CYCLES = 70224;
local FRAME_SECONDS = FRAME_CYCLES / GB_DOT_CLOCK;
local MAX_FRAMES_PER_PRESENT = 2;

Adapter.pacing_last_clock = nil;
Adapter.pacing_residue = 0;

-- TEMPORARY PERF PROFILE START
-- Measures emulation time vs framebuffer-conversion time.
-- Reports every 600 emulated frames (~10 s of real GB playback),
-- then re-arms itself. Remove this block together with the END marker
-- once you have the numbers.
Adapter._perf = nil;

local function perf_note(step_t, conv_t, nframes)
    print(('[crystalboy] PERF step=%.3fms/frame conv=%.3fms/frame frames=%d step_total=%.3fs conv_total=%.3fs')
        :format(
            (step_t / nframes) * 1000,
            (conv_t / nframes) * 1000,
            nframes,
            step_t,
            conv_t
        ));
end
-- TEMPORARY PERF PROFILE END

function Adapter.advance_realtime(input_state)
    if not core_ready or type(gb) ~= 'table' then
        return;
    end

    local now = os.clock();
    if Adapter.pacing_last_clock == nil then
        Adapter.pacing_last_clock = now;
    end

    local elapsed = (now - Adapter.pacing_last_clock) + Adapter.pacing_residue;
    local frames = math.floor(elapsed / FRAME_SECONDS);

    if frames > MAX_FRAMES_PER_PRESENT then
        -- Lag spike: clamp and resync instead of catching up forever.
        frames = MAX_FRAMES_PER_PRESENT;
        Adapter.pacing_last_clock = now;
        Adapter.pacing_residue = 0;
    else
        Adapter.pacing_last_clock = Adapter.pacing_last_clock + frames * FRAME_SECONDS;
        Adapter.pacing_residue = elapsed - frames * FRAME_SECONDS;
    end

    local c0 = os.clock();
    -- ...

    local stepped = 0;
    -- Single pcall for the entire burst (not per frame): safety net for the
    -- client without a JIT-aborting boundary between every frame step.
    local ok_burst, burst_err = pcall(function()
        for _ = 1, frames do
            apply_input(input_state);
            local ok = step_one_frame();
            if not ok then return; end;
            stepped = stepped + 1;
            Adapter.frame_number = (Adapter.frame_number + 1) % 1000000;
        end
    end);
    if not ok_burst then
        diag('m3.burst', tostring(burst_err));
    end


    flush_audio_queue(AUDIO_BLOCK_BYTES); 

    if frames > 0 then


        local data, conv_err = convert_game_screen();



        if type(data) == 'string' and #data == Adapter.FRAME_W * Adapter.FRAME_H * 4 then
            Adapter.pixel_data = data;
        else
            diag('m3.framebuffer.convert', tostring(conv_err));
        end
    end

end


function Adapter.get_framebuffer()
    return Adapter.pixel_data, Adapter.FRAME_W, Adapter.FRAME_H;
end

---------------------------------------------------------------------
-- M4 save-state support.
--
-- This is adapter-only. It uses the vendored core's existing
-- Gameboy:save_state()/Gameboy:load_state() surface and adds a local,
-- dependency-free encoder/decoder for persistence.
---------------------------------------------------------------------

local SAVE_VERSION = 1;
local MAX_SAVE_BYTES = 16 * 1024 * 1024;
local SRAM_SIZE = 128 * 1024;
local SAVE_ENV = {};

local function save_quote(s)
    return string.format('%q', tostring(s));
end

local function save_number(n)
    return string.format('%.17g', n);
end

local function save_key(k)
    local t = type(k);
    if t == 'number' then
        if math.floor(k) == k and k >= -2147483648 and k <= 2147483647 then
            return string.format('%d', k);
        end
        return save_number(k);
    elseif t == 'string' then
        return save_quote(k);
    end

    error('unsupported save key type: ' .. tostring(t));
end

local function serialize_save_value(v, depth)
    local t = type(v);

    if t == 'number' then
        return save_number(v);
    elseif t == 'string' then
        return save_quote(v);
    elseif t == 'boolean' then
        return v and 'true' or 'false';
    elseif t == 'table' then
        if depth > 12 then
            error('save state table too deep');
        end

       local parts = {};
        for k, val in pairs(v) do
            local kt = type(k);
            if kt ~= 'number' and kt ~= 'string' then
                -- M4: skip non-serializable keys instead of failing the whole save.
                diag('m4_serialize', 'skip key type=' .. kt);
            else
                table.insert(parts, '[' .. save_key(k) .. '] = ' .. serialize_save_value(val, depth + 1));
            end
        end

        return '{\n    ' .. table.concat(parts, ',\n    ') .. '\n}';
    elseif t == 'nil' then
        -- M4: nil values are not representable in the generated Lua table.
        diag('m4_serialize', 'skip nil value');
        return 'nil';
    else
        -- M4: tolerate closures/userdata/threads inside core state without aborting save.
        --diag('m4_serialize', 'skip unsupported value type=' .. t);
        return 'nil';
    end
end


local function encode_save_state(state)
    local chunk = ('return { version=%d, rom=%s, state=%s }'):format(
        SAVE_VERSION,
        save_quote(tostring(active_rom_identity or 'unknown')),
        serialize_save_value(state, 0)
    );

    if #chunk > MAX_SAVE_BYTES then
        error('save state too large: ' .. tostring(#chunk));
    end

    return chunk;
end

function Adapter.read_memory(addr, bank, size)
    return 0; -- M5
end

function Adapter.serialize()
    if not core_ready or type(gb) ~= 'table' or active_rom_identity == nil then
        local err = 'no active ROM';
        diag('m4.serialize', err);
        return nil, err;
    end

    local ok, result_or_err = pcall(function()
        local state = gb:save_state();

        if type(state) ~= 'table' then
            error('gb:save_state did not return a table');
        end

        -- Vendored memory.save_state currently hardcodes work_ram_1_bank to 1.
        -- Capture the live bank adapter-side so load_state can restore it.
        if type(state.memory) == 'table' and type(gb.memory.work_ram_1) == 'table' then
            state.memory.work_ram_1_bank = gb.memory.work_ram_1.bank;
        end

        -- MBC save_state() does not include external RAM contents.
        -- Capture SRAM adapter-side as a compact byte string.
        local sram = gb.cartridge and gb.cartridge.external_ram or nil;
        if type(sram) == 'table' then
            local bytes = {};

            for i = 0, SRAM_SIZE - 1 do
                local v = sram[i];

                if type(v) ~= 'number' then
                    v = 0;
                end

                v = math.floor(v);
                if v < 0 then v = 0 elseif v > 255 then v = 255 end

                bytes[#bytes + 1] = string.char(v);
            end

            state.sram_bytes = table.concat(bytes);
            state.sram_dirty = sram.dirty == true;
        else
            state.sram_bytes = '';
            state.sram_dirty = false;
        end

        return encode_save_state(state);

    end);

    if not ok then
        local err = tostring(result_or_err);
        diag('m4.serialize', err);
        return nil, err;
    end

    return result_or_err, nil;
end

function Adapter.deserialize(bytes)
    if type(bytes) ~= 'string' or #bytes == 0 then
        local err = 'empty save data';
        diag('m4.deserialize', err);
        return false, err;
    end

    if not core_ready or type(gb) ~= 'table' or active_rom_identity == nil then
        local err = 'no active ROM';
        diag('m4.deserialize', err);
        return false, err;
    end

    if #bytes > MAX_SAVE_BYTES then
        local err = 'save data too large';
        diag('m4.deserialize', err);
        return false, err;
    end

    local ok, result_or_err = pcall(function()
        local fn, load_err = load(bytes, 'crystalboy_save', 't', SAVE_ENV);

        if not fn then
            error(load_err or 'invalid save chunk');
        end

        local wrapper = fn();

        if type(wrapper) ~= 'table' then
            error('save wrapper is not a table');
        end

        if wrapper.version ~= SAVE_VERSION then
            error('unsupported save version: ' .. tostring(wrapper.version));
        end

        if active_rom_identity and tostring(wrapper.rom) ~= active_rom_identity then
            error(('ROM mismatch: saved=%s active=%s'):format(
                tostring(wrapper.rom),
                tostring(active_rom_identity)
            ));
        end

        if type(wrapper.state) ~= 'table' then
            error('save state missing');
        end



        gb:load_state(wrapper.state);


        attach_audio_callback();
        first_valid_frame_seen = false;
        Adapter.frame_number = 0;


        -- Restore SRAM contents because MBC save/load state does not include them.
        local sram = gb.cartridge and gb.cartridge.external_ram or nil;
        local saved_bytes = wrapper.state.sram_bytes;

        if type(sram) == 'table' and type(saved_bytes) == 'string' and #saved_bytes > 0 then
            for i = 0, SRAM_SIZE - 1 do
                sram[i] = saved_bytes:byte(i + 1) or 0;
            end

            sram.dirty = wrapper.state.sram_dirty == true;
        end

        return true;

    end);

    if not ok then
        local err = tostring(result_or_err);
        diag('m4.deserialize', err);
        return false, err;
    end

    return true, nil;
end

function Adapter.get_active_rom_identity()
    if not core_ready or type(gb) ~= 'table' then
        return nil;
    end

    return active_rom_identity;
end


function Adapter.save_sram()
    if not core_ready or type(gb) ~= 'table' or active_rom_identity == nil then
        local err = 'no active ROM';
        diag('m4.save_sram', err);
        return nil, err;
    end

    local sram = gb.cartridge and gb.cartridge.external_ram or nil;

    if type(sram) ~= 'table' then
        return '', nil;
    end

    local ok, result_or_err = pcall(function()
        local bytes = {};

        for i = 0, SRAM_SIZE - 1 do
            local v = sram[i];

            if type(v) ~= 'number' then
                v = 0;
            end

            v = math.floor(v);
            if v < 0 then v = 0 elseif v > 255 then v = 255 end;

            bytes[#bytes + 1] = string.char(v);
        end

        return table.concat(bytes);
    end);

    if not ok then
        local err = tostring(result_or_err) or 'sram encode failed';
        diag('m4.save_sram', err);
        return nil, err;
    end

    return result_or_err, nil;
end


function Adapter.unload_active_rom()
    if not core_ready or type(gb) ~= 'table' then
        return true, nil;
    end

    local ok, err = pcall(function()
        active_rom_identity = nil;
        Adapter.frame_number = 0;
        first_valid_frame_seen = false;
        Adapter.pixel_data = string.rep('\0', Adapter.FRAME_W * Adapter.FRAME_H * 4);
    end);

    if not ok then
        diag('m4.unload_rom', tostring(err));
        return false, tostring(err);
    end

    return true, nil;
end


function Adapter.load_sram(bytes)
    if type(bytes) ~= 'string' or #bytes == 0 then
        return true, nil;
    end

    if not core_ready or type(gb) ~= 'table' or active_rom_identity == nil then
        local err = 'no active ROM';
        diag('m4.load_sram', err);
        return false, err;
    end

    if #bytes ~= SRAM_SIZE then
        local err = ('SRAM size mismatch: got=%d expected=%d'):format(#bytes, SRAM_SIZE);
        diag('m4.load_sram', err);
        return false, err;
    end

    local sram = gb.cartridge and gb.cartridge.external_ram or nil;

    if type(sram) ~= 'table' then
        local err = 'no external RAM in active cartridge';
        diag('m4.load_sram', err);
        return false, err;
    end

    local ok, result_or_err = pcall(function()
        for i = 0, SRAM_SIZE - 1 do
            sram[i] = bytes:byte(i + 1) or 0;
        end

        sram.dirty = true;
    end);

    if not ok then
        local err = tostring(result_or_err);
        diag('m4.load_sram', err);
        return false, err;
    end

    return true, nil;
end

return Adapter;


