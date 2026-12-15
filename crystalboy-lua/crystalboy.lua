
addon.name     = 'crystalboy';   -- (XI: Forever Offline, 2026-12-02) installed as the kit's Crystal Boy: same /addon load line, same config folder
addon.author   = 'Sunie (XI Forever Offline)';
addon.version  = '0.9.1-xifo';   -- (Sunie's v0.9.1 per SCOPE.md, with the XI: Forever Offline glue in xifo.lua)

addon.desc     = 'Crystalboy handheld: packaged-homebrew Game Boy for FFXI rewards.';
addon.link     = 'https://github.com/zeta0134/LuaGB';

require('common');
local imgui    = require('imgui');
local ffi      = require('ffi');
local bit      = require('bit');
local d3d      = require('d3d8');
local settings = require('settings');

local Adapter = require('core_adapter');
local Input   = require('input');
local Cartridges = require('cartridges');
local Audio = require('audio');
local XIFO = require('xifo');
-- (XI: Forever Offline) /cb keys: the controls window (keys.lua). (2026-12-04, FalconX51: v0.4.13 shipped without
-- keys.lua and the whole Crystal Boy stopped at login) without it the Crystal Boy still runs, with its usual keys.
local keys_ok, Keys = pcall(require, 'keys');
if not keys_ok or type(Keys) ~= 'table' then
    Keys = {
        draw = function() end,
        open = function() print('[crystalboy] The controls window (keys.lua) is missing: update the launcher.'); end,
        waiting = function() return false; end,
        press = function() return false; end,
    };
end
--=====================================================================
-- Diagnostics: one report per context per session.
--=====================================================================
local reported = {};
local function diag(context, msg)
    if reported[context] then return; end
    reported[context] = true;
    print(('[crystalboy] DIAG %s: %s'):fmt(tostring(context), tostring(msg)));
end

--=====================================================================
-- Settings: defaults must be a T{} table. The table returned by
-- settings.load is tracked by the library -- mutate it in place.
--=====================================================================
local defaults = require('defaults');

local cfg = nil;  -- assigned in cb_load, tracked by settings lib

----=====================================================================
-- State.
--=====================================================================
local d3d8dev = nil;

local open_state = { true };   -- 1-element table = the bool* proxy imgui wants
---------------------------------------------------------------------
-- M4 save-state / SRAM persistence.
--
-- Uses per-alias settings stores so the existing settings library keeps
-- character/server separation without assuming an unverified file API.
---------------------------------------------------------------------

local function m4_state_alias(alias)
    return 'm4_state_' .. tostring(alias or '');
end


local function m4_sram_alias(alias)
    return 'm4_sram_' .. tostring(alias or '');
end


local function m4_load_state_store(alias)
    local ok, store = pcall(function()
        return settings.load(T{ chunk = '' }, m4_state_alias(alias));
    end);

    if not ok then
        diag('m4.state_store', tostring(store));
        return nil;
    end

    return store;
end


local function m4_load_sram_store(alias)
    local ok, store = pcall(function()
        return settings.load(T{ bytes = '' }, m4_sram_alias(alias));
    end);

    if not ok then
        diag('m4.sram_store', tostring(store));
        return nil;
    end

    return store;
end


local function m4_save_active_state()
    local identity = Adapter.get_active_rom_identity();

    if not identity then
        return true, 'no active ROM';
    end

    local state_chunk, state_err = Adapter.serialize();
    local sram_bytes, sram_err = Adapter.save_sram();

    local failed = nil;
    local saved_any = false;

    if type(state_chunk) == 'string' and #state_chunk > 0 then
        local store = m4_load_state_store(identity);

        if not store then
            failed = 'state store unavailable';
        else
            store.chunk = state_chunk;

            local ok, err = pcall(function()
                settings.save(m4_state_alias(identity));
            end);

            if not ok then
                failed = ('state save: %s'):format(tostring(err));
            else
                saved_any = true;
            end
        end
    else
        failed = ('serialize: %s'):format(tostring(state_err or state_chunk));
    end


    if type(sram_bytes) == 'string' then
        local store = m4_load_sram_store(identity);

        if not store then
            local err = 'SRAM store unavailable';
            failed = failed and (failed .. '; ' .. err) or err;
        else
            store.bytes = sram_bytes;

            local ok, err = pcall(function()
                settings.save(m4_sram_alias(identity));
            end);

            if not ok then
                local err2 = ('SRAM save: %s'):format(tostring(err));
                failed = failed and (failed .. '; ' .. err2) or err2;
            else
                saved_any = true;
            end
        end
    else
        local err = ('save_sram: %s'):format(tostring(sram_err or sram_bytes));
        failed = failed and (failed .. '; ' .. err) or err;
    end


    if type(sram_bytes) == 'string' and #sram_bytes > 0 then   -- (2026-12-14) for the XIFO app's Crystal Boy
        pcall(XIFO.export_save, sram_bytes);
    end

    if failed then
        diag('m4.close.save', tostring(failed));
        print('[crystalboy] save state failed');
        return false, failed;
    end

    --print(('[crystalboy] saved state=%d bytes sram=%d bytes')
    --    :format(#state_chunk or 0, #sram_bytes or 0));
    return true, nil;
end



local function m4_restore_after_load(alias)
    local identity = Adapter.get_active_rom_identity();

    if not identity or identity ~= tostring(alias or ''):lower() then
        return;
    end

    local store = m4_load_state_store(identity);
    local chunk = store and store.chunk or nil;


    if type(chunk) == 'string' and #chunk > 0 then
        local ok, err = Adapter.deserialize(chunk);

        if not ok then
            diag('m4.restore.state', tostring(err));
        end

        return;
    end


    local sram_store = m4_load_sram_store(identity);
    local bytes = sram_store and sram_store.bytes or nil;

    if type(bytes) == 'string' and #bytes > 0 then
        local ok, err = Adapter.load_sram(bytes);

        if not ok then
            diag('m4.restore.sram', tostring(err));
        end
    end
end


local m4_playtime_start = nil;
local m4_playtime_alias = nil;


local function m4_set_active_playtime(alias)
    local identity = Adapter.get_active_rom_identity();

    if not identity then
        return;
    end

    m4_playtime_alias = identity;
    m4_playtime_start = os.time();
end


local function m4_flush_playtime()
    local identity = m4_playtime_alias;

    if not identity or type(m4_playtime_start) ~= 'number' then
        return;
    end

    local elapsed = (os.time() - m4_playtime_start);
    if elapsed < 0 then elapsed = 0 end;

    if type(cfg.playtime) ~= 'table' then
        cfg.playtime = T{};
    end

    cfg.playtime[identity] = (tonumber(cfg.playtime[identity]) or 0) + elapsed;

    m4_playtime_alias = nil;
    m4_playtime_start = nil;
end

---------------------------------------------------------------------
-- (XI: Forever Offline, 2026-12-02) switching cartridges keeps the game you were playing: it is saved first, as
-- /cb close does. And a game started for the first time here picks up the old Crystal Boy's battery save.
---------------------------------------------------------------------
local function xifo_before_load()
    if Adapter.get_active_rom_identity() then
        pcall(m4_save_active_state);
        pcall(function() m4_flush_playtime(); end);
        pcall(XIFO.stopped);
    end
end

-- (2026-12-14) a newer save from the XIFO app (the launcher left it in sync\<Character>\incoming): it replaces this
-- game's battery save, and the PC's own save state goes, so the game starts from the app's save.
local function xifo_import_phone_save(alias, raw_title, rom_file)
    local identity = tostring(alias or ''):lower();
    local ok, bytes = pcall(XIFO.take_phone_save, raw_title, rom_file, 128 * 1024);
    if not ok or type(bytes) ~= 'string' then return; end
    local sr = m4_load_sram_store(identity);
    if not sr then return; end
    sr.bytes = bytes;
    pcall(function() settings.save(m4_sram_alias(identity)); end);
    local st = m4_load_state_store(identity);
    if st then
        st.chunk = '';
        pcall(function() settings.save(m4_state_alias(identity)); end);
    end
    print('[crystalboy] Your save from the XIFO app was loaded.');
end

local function xifo_import_old_save(alias, rom_file)
    local identity = tostring(alias or ''):lower();
    local st = m4_load_state_store(identity);
    if st and type(st.chunk) == 'string' and #st.chunk > 0 then return; end
    local sr = m4_load_sram_store(identity);
    if sr and type(sr.bytes) == 'string' and #sr.bytes > 0 then return; end
    local ok, bytes = pcall(XIFO.old_battery_save, rom_file, 128 * 1024);
    if ok and bytes then
        local loaded = Adapter.load_sram(bytes);
        if loaded then
            print('[crystalboy] Your save from the old Crystal Boy was brought over.');
        end
    end
end


-- (XI: Forever Offline) what the controls window (keys.lua) works on: the saved binds, the defaults, and how to apply
-- a change (input rebuilt, settings saved at once)
local function xifo_keys_ctx()
    return {
        binds = cfg.keybinds,
        defaults = defaults.keybinds,
        apply = function()
            gp = cfg.keybinds.gamepad;
            Input.rebuild();
            settings.save();
        end,
    };
end

---------------------------------------------------------------------
-- Shared close path: used by /cb close and by the X in the window header.
---------------------------------------------------------------------
local function close_window()
    local ok, err = pcall(function()
        local identity = Adapter.get_active_rom_identity();

        if identity then
            local saved, save_err = m4_save_active_state();
            if saved then
                print('[crystalboy] window closed (state saved)');
            else
                print(('[crystalboy] window closed (save failed: %s)'):format(tostring(save_err)));
            end
        else
            print('[crystalboy] window closed (no active ROM)');
        end

        m4_flush_playtime();
        pcall(XIFO.stopped);

        if type(Adapter.close_audio) == 'function' then
            Adapter.close_audio();
        end

        local unloaded, unload_err = Adapter.unload_active_rom();
        if not unloaded then
            diag('m4.close.unload', tostring(unload_err));
        end
    end);

    if not ok then
        diag('m4.close.teardown', tostring(err));
        print(('[crystalboy] close error: %s'):format(tostring(err)));
    end

    cfg.show_window = false;
    Input.set_active(false);
    settings.save();
end

-- TEMPORARY DEV_BUILD DIRECT-BOOT BLOCK START
-- Option B: kept for local development only.
-- This block, the direct-boot branch in boot_selected_rom(), and the
-- /cb devmodeon/devmodeoff command branches must all be removed before
-- release packaging.
local dev_mode_enabled = false;
local dev_mode = false;
-- TEMPORARY DEV_BUILD DIRECT-BOOT BLOCK END


--=====================================================================
-- Cached texture fallback state + TGA wrapper.
-- tex_cache serves the recreate-from-TGA fallback path; the persistent
-- LockRect path keeps its own state in persistent_tex.
--=====================================================================
local tex_cache = {
    id      = nil,
    marker  = nil,   -- mode marker or frame number for the fallback cache
};

-- Wraps a raw BGRA buffer in a minimal uncompressed 32-bit TGA
-- (18-byte header, descriptor 0x20 = top-left origin).
local function tga_wrap(width, height, pixels)
    return string.char(
        0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        bit.band(width, 0xFF), bit.rshift(width, 8),
        bit.band(height, 0xFF), bit.rshift(height, 8),
        32, 0x20
    ) .. pixels;
end

local function create_texture_from_rgba(width, height, pixels)
    if d3d8dev == nil then
        return nil, 'no d3d device';
    end
    local blob = tga_wrap(width, height, pixels);
    local tex_out = ffi.new('IDirect3DTexture8*[1]');
    local ok, hr = pcall(function()
        return ffi.C.D3DXCreateTextureFromFileInMemory(d3d8dev, blob, #blob, tex_out);
    end);
    if not ok then
        return nil, 'call threw: ' .. tostring(hr);
    end
    if hr ~= ffi.C.S_OK or tex_out[0] == nil then
        return nil, ('hr=0x%08X'):fmt(tonumber(hr) or 0);
    end
    local ptr = d3d.gc_safe_release(ffi.cast('IDirect3DTexture8*', tex_out[0]));
    return tonumber(ffi.cast('uint32_t', ptr));
end
--=====================================================================
-- Texture: persistent texture updated via LockRect (perf fix).
-- The original path recreated a full D3DX texture from a TGA blob on
-- every present. New model: create once, update pixels in place.
-- Falls back to the original recreate path if LockRect is unavailable.
--=====================================================================
local persistent_tex = {
    id  = nil,
    ptr = nil,
};

-- Must be declared BEFORE acquire_persistent_texture so that function
-- assigns the locals (not globals) when invalidating stale vtable caches.
local lockrect_fn   = nil;
local unlockrect_fn = nil;

-- Resolve/define D3DLOCKED_RECT without colliding with host declarations.
local LOCKED_RECT_TYPE = 'D3DLOCKED_RECT';
do
    local ok = pcall(function() return ffi.typeof(LOCKED_RECT_TYPE); end);
    if not ok then
        pcall(function()
            ffi.cdef[[ typedef struct { int Pitch; void* pBits; } D3DLOCKED_RECT; ]];
        end);
    end
end
-- Explicit D3DXCreateTexture declaration, guarded because redefining a
-- cdef throws in LuaJIT.
local D3DX_CREATE_TEXTURE_DECLARED = false;
do
    local ok = pcall(function()
        ffi.cdef[[
            int __stdcall D3DXCreateTexture(
                void* device,
                uint32_t width,
                uint32_t height,
                uint32_t miplevels,
                uint32_t usage,
                uint32_t format,
                uint32_t pool,
                void** texture_out
            );
        ]];
    end);
    D3DX_CREATE_TEXTURE_DECLARED = ok;
    -- diag('tex d3dxdecl', 'own cdef declared=' .. tostring(ok));
end

-- Creation that keeps the COM reference (no gc_safe_release), so the
-- texture outlives this frame. Released in cb_unload.
local function create_texture_keep_ref(width, height, pixels)
    if d3d8dev == nil then
        return nil, nil, 'no d3d device';
    end
    local blob = tga_wrap(width, height, pixels);
    local tex_out = ffi.new('IDirect3DTexture8*[1]');
    local ok, hr = pcall(function()
        return ffi.C.D3DXCreateTextureFromFileInMemory(d3d8dev, blob, #blob, tex_out);
    end);
    if not ok then
        return nil, nil, 'call threw: ' .. tostring(hr);
    end
    if hr ~= ffi.C.S_OK or tex_out[0] == nil then
        return nil, nil, ('hr=0x%08X'):fmt(tonumber(hr) or 0);
    end
    local ptr = ffi.cast('IDirect3DTexture8*', tex_out[0]);
    return tonumber(ffi.cast('uint32_t', ptr)), ptr, nil;
end
-- Explicit texture creation: 160x144, one level, no usage flags,
-- A8R8G8B8, D3DPOOL_MANAGED. MANAGED textures are guaranteed lockable,
-- unlike whatever D3DXCreateTextureFromFileInMemory picks for us.
local function create_texture_explicit(width, height)
    if d3d8dev == nil then
        return nil, nil, 'no d3d device';
    end

    local D3DFMT_A8R8G8B8 = 21;   -- from the D3D8 FORMAT enum
    local D3DPOOL_MANAGED = 1;    -- from the D3D8 POOL enum

    local tex_out = ffi.new('IDirect3DTexture8*[1]');
    local ok, hr = pcall(function()
        return ffi.C.D3DXCreateTexture(
            d3d8dev,
            width,
            height,
            1,          -- exactly one level, no mipmaps
            0,          -- no usage flags
            D3DFMT_A8R8G8B8,
            D3DPOOL_MANAGED,
            tex_out
        );
    end);

    if not ok then
        return nil, nil, 'call threw: ' .. tostring(hr);
    end
    if hr ~= ffi.C.S_OK or tex_out[0] == nil then
        return nil, nil, ('hr=0x%08X'):fmt(tonumber(hr) or 0);
    end

    local ptr = ffi.cast('IDirect3DTexture8*', tex_out[0]);
    return tonumber(ffi.cast('uint32_t', ptr)), ptr, nil;
end
local function acquire_persistent_texture(width, height)
    if persistent_tex.ptr ~= nil then
        return persistent_tex.ptr;
    end

    local id, ptr, err = create_texture_explicit(width, height);
    if ptr == nil then
        diag('tex acquire', tostring(err));
        return nil;
    end

    -- New texture object => its vtable address may differ from the one the
    -- cached function pointers came from. Any cached pointers pointing at a
    -- destroyed texture's vtable are dangling; reset them so the next
    -- texture_update_lockrect re-resolves against THIS texture.
    lockrect_fn   = nil;
    unlockrect_fn = nil;

    persistent_tex.id  = id;
    persistent_tex.ptr = ptr;
    return ptr;
end

-- Raw vtable resolution, bypassing Ashita's interface declaration, whose
-- LockRect signature rejects our D3DLOCKED_RECT argument (DIAG tex lockrect).
-- Slot order is fixed by the documented D3D8 COM ABI:
--   0 QueryInterface, 1 AddRef, 2 Release,
--   3 GetLevelDesc, 4 GetSurfaceLevel, 5 LockRect, 6 UnlockRect

-- TEMPORARY M3A LOCKRECT FAIL-SAFE START
local lockrect_failed = false

local CB_RECT_TYPE = 'CB_D3D8_RECT'
do
    local ok = pcall(function() return ffi.typeof(CB_RECT_TYPE); end)
    if not ok then
        pcall(function()
            ffi.cdef[[ typedef struct { int Left; int Top; int Right; int Bottom; } CB_D3D8_RECT; ]];
        end)
    end
end
-- TEMPORARY M3A LOCKRECT FAIL-SAFE END

local function resolve_texture_fns(tex_ptr)
    if lockrect_fn ~= nil then return true, nil; end

    local ok, err = pcall(function()
        local vtbl = ffi.cast('void***', ffi.cast('void*', tex_ptr))[0];

        -- Slot 6: LockRect(UINT Level, D3DLOCKED_RECT*, const RECT*, DWORD)
        lockrect_fn = ffi.cast(
            'uint32_t (__stdcall *)(void*, uint32_t, void*, const void*, uint32_t)',
            vtbl[5]);

        -- Slot 7: UnlockRect(UINT Level)
        unlockrect_fn = ffi.cast(
            'uint32_t (__stdcall *)(void*, uint32_t)',
            vtbl[6]);
    end);

    if not ok then
        return false, tostring(err);
    end

    return true, nil;
end
-- TEMPORARY M3A VTABLE LOCKRECT END

local function texture_update_lockrect(tex_ptr, width, height, pixels)
    local expected = width * height * 4;
    if #pixels ~= expected then
        return false, ('buffer len=%d, expected=%d'):fmt(#pixels, expected);
    end

    local resolved, res_err = resolve_texture_fns(tex_ptr);
    if not resolved then
        return false, ('vtable resolve failed: %s'):format(tostring(res_err));
    end

    local ok, err = pcall(function()
        local lr = ffi.new('D3DLOCKED_RECT');

        local rect = ffi.new(CB_RECT_TYPE);
        rect.Left   = 0;
        rect.Top    = 0;
        rect.Right  = width;
        rect.Bottom = height;

        local hr = lockrect_fn(tex_ptr, 0, lr, rect, 0);
        if tonumber(hr) ~= 0 then
            -- TEMPORARY NULL-RECT RETRY START
            -- Retry with NULL rect: rules out our RECT struct as the cause.
            -- NULL means "lock the entire texture"; the copy loop below is
            -- unaffected because width == texture width.
            lr = ffi.new('D3DLOCKED_RECT');
            hr = lockrect_fn(tex_ptr, 0, lr, nil, 0);
            if tonumber(hr) ~= 0 then

            -- error(('LockRect hr=0x%08X'):fmt(tonumber(hr) or 0));
            end
--            -- TEMPORARY NULL-RECT RETRY END
        end

        local pitch = tonumber(lr.Pitch) or 0;
        if lr.pBits == nil or pitch <= 0 then
            --pcall(function() unlockrect_fn(tex_ptr, 0); end);
            error(('LockRect returned invalid rect: pitch=%d'):format(pitch)); 
        end

        local copy_ok, copy_err = pcall(function()
            local dst = ffi.cast('uint8_t*', lr.pBits);
            for y = 0, height - 1 do
                local src_off = y * width * 4;
                ffi.copy(dst + y * pitch, pixels:sub(src_off + 1, src_off + width * 4), width * 4);
            end
        end);

        local unlock_ok, unlock_err = pcall(function()
            local uhr = unlockrect_fn(tex_ptr, 0);
            if tonumber(uhr) ~= 0 then
                error(('UnlockRect hr=0x%08X'):fmt(tonumber(uhr) or 0));
            end
        end);

        if not copy_ok then
            error(tostring(copy_err));
        end;

        if not unlock_ok then
            error(tostring(unlock_err));
        end;
    end);


    if not ok then
        return false, tostring(err);
    end

    return true, nil;
end
-- TEMPORARY M3A LOCKRECT DISABLED START
local lockrect_enabled = true
-- TEMPORARY M3A LOCKRECT DISABLED END

local function get_or_create_texture()
    local data, fw, fh = Adapter.get_framebuffer();

    -- TEMPORARY M3A LOCKRECT DISABLED START
    if not lockrect_enabled then
        if persistent_tex.ptr ~= nil then
            pcall(function() d3d.gc_safe_release(persistent_tex.ptr); end);
            persistent_tex.ptr = nil;
            persistent_tex.id  = nil;
        end

        tex_cache.id     = nil;
        tex_cache.marker = 'tga-fallback';
        diag('tex lockrect-disabled', 'raw LockRect path disabled; using TGA fallback');
    else
        if not lockrect_failed then
            local tex_ptr = acquire_persistent_texture(fw, fh);
            if tex_ptr ~= nil then
                local ok, err = texture_update_lockrect(tex_ptr, fw, fh, data);
                if ok then
                    if tex_cache.marker ~= 'lockrect' then
                        tex_cache.marker = 'lockrect';
                        diag('tex mode', 'persistent LockRect path active');
                    end
                    return persistent_tex.id, fw, fh;
                end

                lockrect_failed = true;
                diag('tex lockrect', tostring(err));
                tex_cache.marker = 'tga-fallback';
            end
        else
            tex_cache.marker = 'tga-fallback';
        end
    end

    -- TEMPORARY M3A LOCKRECT DISABLED END

    -- Original fallback: recreate from TGA when the buffer changes.
    local marker = ('%d:%dx%d'):fmt(Adapter.frame_number, fw, fh);
    if tex_cache.id ~= nil and tex_cache.marker == marker then
        return tex_cache.id, fw, fh;
    end

    local tex_id, err = create_texture_from_rgba(fw, fh, data);
    if tex_id == nil then
        diag('tex create', err);
        return nil, fw, fh;
    end
    tex_cache.id     = tex_id;
    tex_cache.marker = marker;
    return tex_id, fw, fh;
end


local function render_texture(win_w, win_h)
    local tex_id, fw, fh = get_or_create_texture();
    if tex_id == nil then
        return false;
    end
    imgui.Image(tex_id, { win_w, win_h }, { 0, 0 }, { 1, 1 }, { 1, 1, 1, 1 });
    return true;
end

local function render_tiles(win_w, win_h)
    local data, fw, fh = Adapter.get_framebuffer();
    local expected = fw * fh * 4;
    if #data ~= expected then
        diag('tile buffer', ('len=%d, expected=%d -- refusing to sample'):fmt(#data, expected));
        return;
    end
    local ok, err = pcall(function()
        local draw = imgui.GetWindowDrawList();
        local pos  = imgui.GetWindowPos();
        local cw, ch = win_w / fw, win_h / fh;
        for y = 0, fh - 1 do
            local rowbase = y * fw;
            local y0 = pos.y + y * ch;
            for x = 0, fw - 1 do
                local px = rowbase + x;
                local bb, gg, rr = data:byte(px + 1, px + 2, px + 3);
                local col = imgui.GetColorU32({ rr / 255, gg / 255, bb / 255, 1 });
                local x0 = pos.x + x * cw;
                draw:AddRectFilled({ x0, y0 }, { x0 + cw, y0 + ch }, col);
            end
        end
    end);
    if not ok then
        diag('tile draw loop', tostring(err));
    end
end

--=====================================================================
-- Frame render (d3d_present).
--=====================================================================
ashita.events.register('d3d_present', 'cb_d3d_present', function()
    local show = cfg ~= nil and cfg.show_window == true;
    Input.set_active(show);

    -- TEMPORARY M3 SANITY GUARD START
    -- Do not advance the core before Adapter.init() has completed.
    if show then-- Guard against a stale/missing Adapter.is_ready() while updating files.
        if type(Adapter.is_ready) == 'function' and Adapter.is_ready() then
            local input_state = Input.poll();
            Adapter.advance_realtime(input_state);
            -- (XI: Forever Offline) play time for the rewards counts while keys are being pressed (xifo.lua)
            for _, down in pairs(input_state) do
                if down then pcall(XIFO.input); break; end
            end
            pcall(XIFO.tick);
        end
    end
    -- TEMPORARY M3 SANITY GUARD END


    -- (XI: Forever Offline) the controls window, open or not the game is
    if cfg ~= nil then
        pcall(Keys.draw, xifo_keys_ctx());
    end

    if not show then return; end


    local win_w, win_h = 160 * (cfg.scale or defaults.scale), 144 * (cfg.scale or defaults.scale);


    local clicked_close = false;

    local opened_ok = pcall(function()
        imgui.SetNextWindowSize({ win_w + 16, win_h + 40 });

        open_state[1] = true;   -- we own the open state in cfg; reset each frame

        local open = imgui.Begin('Crystalboy###CBWin', open_state, 2 + 16);

        clicked_close = not open_state[1];   -- X was clicked this frame

        if open then
            if not render_texture(win_w, win_h) then
                render_tiles(win_w, win_h);
            end
        end
        imgui.End();
    end);

    if not opened_ok then
        diag('begin window', 'imgui.Begin rejected the call shapes');
    end

    if opened_ok and clicked_close then
        close_window();   -- ends with cfg.show_window = false
    end
end);

--=====================================================================
-- M3 ROM selection helpers.
--=====================================================================

-- Verified Ashita v4 inventory accessor, adapted from the reference project.
-- The returned object may be a C-side proxy/cdata, not necessarily a Lua table.
local function get_inventory()
    local ok, inv = pcall(function()
        return AshitaCore:GetMemoryManager():GetInventory();
    end);

    if not ok then
        diag('m3.inventory', ('accessor failed: %s'):format(tostring(inv)));
        return nil;
    end

    if inv == nil then
        diag('m3.inventory', 'accessor returned nil');
        return nil;
    end

    return inv;
end



local function scan_owned_items(inv)
    local owned = {
        crystal_boy = false,
        carts = {},
    };

    if inv == nil then
        return owned;
    end

    for _, bag in ipairs(Cartridges.BAGS or { 0 }) do
        local okmax, max = pcall(function()
            return inv:GetContainerCountMax(bag);
        end);

        max = (okmax and tonumber(max)) or 80;

        if max > 0 then
            for slot = 0, math.min(max, 80) do
                local okitem, item = pcall(function()
                    return inv:GetContainerItem(bag, slot);
                end);

                -- Inventory items may be userdata/cdata, not Lua tables.
                if okitem and item ~= nil then
                    local okid, id = pcall(function()
                        return tonumber(item.Id);
                    end);

                    if okid and type(id) == 'number' and id > 0 and id ~= 65535 then
                        if Cartridges.is_crystalboy(id) then
                            owned.crystal_boy = true;
                        elseif Cartridges.is_cartridge(id) then
                            owned.carts[id] = true;
                        end
                    end
                end
            end
        end
    end

    return owned;
end


local function select_packaged_rom(owned, roms)
    -- Cartridges.select_rom expects:
    --   owned = { crystal_boy = bool, carts = { [id] = true } }
    --   roms  = list of ROM entries with .header.title or normalized title.
    --
    -- Our adapter scan currently provides header_title_norm directly, so we
    -- adapt the entries into the shape cartridges.lua expects.
    local adapted_roms = {};
    for _, r in ipairs(type(roms) == 'table' and roms or {}) do
        if type(r) == 'table' then
            adapted_roms[#adapted_roms + 1] = {
                alias      = r.alias,
                file_name  = r.file_name,
                path       = r.path,
                header     = {
                    title = r.header_title_raw or '',
                },
                norm_title = r.header_title_norm,
            };
        end
    end

    local rom, cart_id, cart_name = Cartridges.select_rom(owned, adapted_roms);
    if not rom then
        return nil;
    end

    return rom, cart_id, cart_name;
end

local function boot_selected_rom()
    local inv = get_inventory();
    local owned = scan_owned_items(inv);
    local roms = Adapter.scan_packaged_roms();



    local rom, cart_id, cart_name = select_packaged_rom(owned, roms);
    if not rom then
--        diag('m3.gated_boot', 'no owned cartridge matched a packaged ROM');
        return false;
    end

    local data, err = Adapter.read_packaged_rom(rom.alias);
    if not data then
        diag('m3.gated_boot', tostring(err));
        return false;
    end

    xifo_before_load();
    local identity, load_err = Adapter.load_rom(data, rom.alias);
    if not identity then
        diag('m3.gated_boot', tostring(load_err or 'unknown'));
        return false;
    end

    pcall(xifo_import_phone_save, rom.alias, rom.header and rom.header.title, rom.file_name);
    m4_restore_after_load(rom.alias);
    xifo_import_old_save(rom.alias, rom.file_name);
    m4_set_active_playtime(rom.alias);
    pcall(XIFO.started, rom.header and rom.header.title, rom.file_name);

    print(('[crystalboy] ROM loaded: %s (cart %s / %s)')
        :format(identity, tostring(cart_id), tostring(cart_name or 'unknown')));
    return true;
end


--=====================================================================
-- In-fiction item use trigger.
--
-- Using the Crystal Boy or a cartridge from the item menu sends packet 0x37.
-- We intercept it locally so the item is not consumed by the server.
--
-- Packet layout used here, adapted from the reference project:
--   byte offset 0x0E = slot
--   byte offset 0x10 = bag
--=====================================================================
ashita.events.register('packet_out', 'cb_packet_out', function(e)
    local ok, err = pcall(function()
        if e.id ~= 0x37 then return end;

        local data = e.data_modified or e.data;

        if type(data) ~= 'string' then
--            diag('m3.packet.data_type', ('expected string, got %s'):format(tostring(type(data))));
            return;
        end

        if #data < 0x11 then
--            diag('m3.packet.short', ('len=%d, expected >= 17'):format(#data));
            return;
        end

        local slot = data:byte(0x0E + 1);
        local bag  = data:byte(0x10 + 1);

        local inv = get_inventory();
        if inv == nil then
            diag('m3.packet.inventory', 'inventory object is nil');
            return;
        end

        local id = Cartridges.item_at(inv, bag, slot);

        if not id then
            diag('m3.packet.id_nil', ('no item ID found at bag=%d slot=%d'):format(bag or -1, slot or -1));
            return;
        end

        -- Using the Crystal Boy device opens the window.
        if Cartridges.is_crystalboy(id) then
            e.blocked = true;

            cfg.show_window = true;
            Input.set_active(true);
            boot_selected_rom();

            print('[crystalboy] opened from item use');
            return;
        end

        -- Using a cartridge attempts to play that specific cartridge.
        if Cartridges.is_cartridge(id) then
            e.blocked = true;

            local owned = scan_owned_items(get_inventory());
            if not owned.crystal_boy then
                diag('m3.item_use', 'cartridge used but Crystal Boy device is not in main inventory');
                return;
            end

            local roms = Adapter.scan_packaged_roms();

            local adapted_roms = {};
            for _, r in ipairs(roms) do
                if type(r) == 'table' then
                    adapted_roms[#adapted_roms + 1] = {
                        alias       = r.alias,
                        file_name   = r.file_name,
                        path        = r.path,
                        header      = { title = r.header_title_raw or '' },
                        norm_title  = r.header_title_norm,
                    };
                end
            end

            local rom = Cartridges.rom_for(id, adapted_roms);
            if not rom then
                diag(
                    ('m3.item_use.cart_%d'):format(id),
                    'no packaged ROM matched this cartridge'
                );
                return;
            end

            local data_rom, err = Adapter.read_packaged_rom(rom.alias);
            if not data_rom then
--                diag('m3.item_use.load', tostring(err));
                return;
            end

            xifo_before_load();
            local identity, load_err = Adapter.load_rom(data_rom, rom.alias);
            if not identity then
--                diag('m3.item_use.load', tostring(load_err or 'unknown'));
                return;
            end

            pcall(xifo_import_phone_save, rom.alias, rom.header and rom.header.title, rom.file_name);
            m4_restore_after_load(rom.alias);
            xifo_import_old_save(rom.alias, rom.file_name);
            m4_set_active_playtime(rom.alias);
            pcall(XIFO.started, rom.header and rom.header.title, rom.file_name);

            cfg.show_window = true;
            Input.set_active(true);

            print(('[crystalboy] playing cartridge %d: %s'):format(id, identity));

        end
    end);

    if not ok then
 --       diag('m3.packet.handler', tostring(err));
    end
end);


--=====================================================================
-- Commands:
--   /cb
--   /cb toggle
--   /cb open
--   /cb close
--   /cb scale <1-4>
--   /cb devmodeon      hidden/undocumented
--   /cb devmodeoff     hidden/undocumented
--=====================================================================
ashita.events.register('command', 'cb_command', function(e)
    local parts = {};
    for token in e.command:gmatch('%S+') do
        parts[#parts + 1] = token;
    end

    if #parts == 0 then return end;

    local cmd = parts[1]:lower();
    if cmd ~= '/cb' and cmd ~= '/crystalboy' and cmd ~= '/crystalboy_lua' then return end;
    e.blocked = true;

    local sub = (parts[2] or ''):lower();

    -- (2026-12-07) /cb diag on|off: the debugging notes in chat (off by default)
    if sub == 'diag' then
        rawset(_G, 'CB_DIAG', (parts[3] or ''):lower() == 'on' or nil);
        print('[crystalboy] diagnostic notes ' .. (rawget(_G, 'CB_DIAG') and 'on' or 'off'));
        return;
    end

    if sub == 'scale' then
        local n = tonumber(parts[3]);
        if n and n >= 1 and n <= 4 and math.floor(n) == n then
            cfg.scale = n;              -- mutate the tracked table

            -- TEMPORARY M2 DIAGNOSTIC:
            settings.save();
            
        else
            print('[crystalboy] usage: /cb scale <1-4>');
        end


--    elseif sub == 'jitoff' then --only uncomment when diagnosing slowdown on a particular rom
--        local ok, jlog = pcall(require, 'jitlog');
--        if ok then
--            jlog.off();
--            print('[crystalboy] jitlog OFF');
--        else
--            print('[crystalboy] jitlog OFF FAILED: ' .. tostring(jlog));
--        end
    elseif sub == 'audio' then
        local v = Audio.cycle_volume();
        cfg.audio_volume = v;
        settings.save();
        print(('[crystalboy] audio volume %d%%'):format(math.floor(v * 100 + 0.5)));
    elseif sub == 'keys' or sub == 'controls' then
        Keys.open();
    elseif sub == 'close' then
         close_window();
    elseif sub == '' and cfg ~= nil and cfg.show_window ~= true then
        -- (2026-12-03, Ewitt Rainbow: "everytime I do /cb ... no window pops up") the old Crystal Boy opened with /cb;
        -- this one opens when you use the Crystal Boy or a cartridge from your items
        print('[crystalboy] To play, use the Crystal Boy or a game cartridge from your items (Items > use it).');
        print('[crystalboy] /cb keys: controls  /cb audio: volume  /cb scale <1-4>: size  /cb close: save and close');
    else
        print('[crystalboy] usage: /cb [keys|audio|close|scale <1-4>]');
    end

end);





--=====================================================================
-- Lifecycle.
--=====================================================================
ashita.events.register('load', 'cb_load', function()
    d3d8dev = d3d.get_device();
    Adapter.init();

    -- JIT PROFILING START, only uncomment when diagnosing slowdown on a particular rom
--    do
--        local ok, jlog = pcall(require, 'jitlog');
--        if ok then
--            jlog.start('S:/Ashita/addons/crystalboy_lua/jitlog.txt');
--            print('[crystalboy] jitlog ON');
--        else
--            print('[crystalboy] jitlog unavailable: ' .. tostring(jlog));
--        end
--    end
    --  JIT PROFILING END

    cfg = settings.load(defaults, 'settings');   -- tracked table; never overwrite

    -- This avoids relying on Ashita's settings library to preserve nested values.
    if type(cfg.keybinds) ~= 'table' then
        cfg.keybinds = T{};
    end

    if type(cfg.keybinds.gamepad) ~= 'table' then
        cfg.keybinds.gamepad = T{};
    end

    if type(cfg.playtime) ~= 'table' then
        cfg.playtime = T{};
    end


    local forced_gp = {
        up     = 0,
        down   = 1,
        left   = 2,
        right  = 3,
        a      = 12,
        b      = 13,
        select = 5,
        start  = 4,
    };

    -- (XI: Forever Offline) the observed button ids are put in once (they replace older saved values); after that
    -- the player's own choices from /cb keys stay
    if cfg.keybinds.gamepad_ids ~= 2 then
        for control, id in pairs(forced_gp) do
            cfg.keybinds.gamepad[control] = id;
        end
        cfg.keybinds.gamepad_ids = 2;
    end
    if type(cfg.keybinds.keyboard) ~= 'table' then
        cfg.keybinds.keyboard = T{};
    end
    for control, code in pairs(defaults.keybinds.keyboard) do
        if cfg.keybinds.keyboard[control] == nil then cfg.keybinds.keyboard[control] = code; end
    end
    Input.on_press = function(kind, code)
        return Keys.waiting() and Keys.press(kind, code, xifo_keys_ctx());
    end

    gp = cfg.keybinds.gamepad;

    Input.init(cfg.keybinds, cfg.stick_deadzone);

    print(('[crystalboy] render pipeline %s; core adapter %s; audio adapter %s'):fmt(addon.version, Adapter.VERSION, Audio.VERSION));
end);

ashita.events.register('unload', 'cb_unload', function()
    if cfg ~= nil then
        pcall(function()
            local identity = Adapter.get_active_rom_identity();

            if identity then
                -- (XI: Forever Offline) logging out or closing the game with a cartridge in: save it, as /cb close does
                pcall(m4_save_active_state);
                m4_flush_playtime();
                pcall(XIFO.stopped);
                settings.save();
            end
        end);
    end

    if type(Adapter.close_audio) == 'function' then
        Adapter.close_audio();
    end

    if persistent_tex.ptr ~= nil then
        pcall(function() d3d.gc_safe_release(persistent_tex.ptr); end);
        persistent_tex.ptr = nil;
        persistent_tex.id = nil;
    end


    d3d8dev = nil;
    tex_cache.id = nil;
    tex_cache.marker = nil;
end);



