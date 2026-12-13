-- Cartridge registry for Crystalboy Lua.
-- Maps in-fiction cartridge item IDs to accepted ROM header titles.
--
-- ROMs are matched by internal title, not file name.
-- The title is read from the ROM header bytes 0x134 through 0x143 elsewhere
-- and normalized before comparison.

local M = {}

-- Crystalboy device item ID required in main inventory.
M.CRYSTAL_BOY = 8100

-- Only the main inventory bag counts for playability.
M.BAGS = { 0 }

-- Cartridge registry.
-- Each entry maps an FFXI item ID to one or more accepted ROM header titles.
-- Titles are normalized before comparison, so spacing/case/punctuation do not matter.
M.list = {
    [8101] = { name = 'Jueno Recollection I', titles = { 'SEIKEN DENSETSU', 'FINAL FANTASY ADV', 'FF ADVENTURE', 'MYSTIC QUEST', 'JUENO LEG 1JUNO', }, },
    [8102] = { name = 'Jueno Recollection II', titles = { 'SAGA', 'JUENO LEG 2JUNO', }, },
    [8103] = { name = 'Jueno Recollection III', titles = { 'SAGA2 DX', 'SAGA2', 'JUENO LEG 3JUNO', }, },
    [8104] = { name = 'Jueno Recollection IV', titles = { 'SAGA3 DX', 'SAGA3', 'JUENO LEG 4JUNO', }, },
    -- Horro's Visit (the Dragon Quest X event): handed out and sold by the slimes.
    [8105] = {name = 'Dragonland I', titles = {'DRAGONLAND 1',},},
    [8106] = {name = 'Dragonland II', titles = { 'DRAGONLAND 2', }, },
    [8107] = {name = 'Dragonland III', titles = { 'DRAGONLAND 3', }, },
    [8108] = {name = 'Dragonland IV', titles = { 'DRAGONLAND 4', }, },
    [8109] = {name = 'Dragonland V',   titles = { 'DRAGONLAND 5', }, },  
    -- Forever XI Duel: our own fighting game.
    [8110] = { name = 'Duel Recollection', titles = { 'FOREVER XI DUEL', }, },
}

--- True if the item ID is the Crystalboy device.
function M.is_crystalboy(id)
    return tonumber(id) == M.CRYSTAL_BOY
end

--- True if the item ID is a known cartridge.
function M.is_cartridge(id)
    id = tonumber(id)
    return id ~= nil and M.list[id] ~= nil
end

--- Return the item ID at a bag slot, or nil.
-- Adapted from the proven reference carts.lua behavior.
function M.item_at(inv, bag, slot)
    if inv == nil then return nil end;

    local ok, item = pcall(function()
        return inv:GetContainerItem(bag, slot);
    end);

    if not ok or item == nil then
        return nil;
    end

    local okid, id = pcall(function()
        return tonumber(item.Id);
    end);

    if okid and type(id) == 'number' and id > 0 and id ~= 65535 then
        return id;
    end

    return nil;
end



--- Return the cartridge definition for an item ID, or nil.
function M.cartridge_for(id)
    id = tonumber(id)
    if not id then return nil end
    return M.list[id]
end

--- Normalize a ROM/cartridge title for comparison.
-- Upper-cases and removes all non-alphanumeric characters.
function M.norm_title(s)
    return (tostring(s or ''):upper():gsub('[^%w]', ''))
end

--- Return owned cartridge IDs from an inventory scan result.
-- Expected shape:
--   carts = { [item_id] = true }
-- Returns a sorted list of owned cartridge IDs.
function M.sorted_owned(carts)
    local out = {}
    for id in pairs(type(carts) == 'table' and carts or {}) do
        id = tonumber(id)
        if id and M.list[id] then
            out[#out + 1] = id
        end
    end
    table.sort(out)
    return out
end

--- Match a cartridge ID against scanned packaged ROM entries.
-- Expected roms shape:
--   {
--       { header = { title = 'DRAGONLAND 1' }, ... },
--       { header = { title = 'SAGA' }, ... },
--   }
-- Returns the first matching ROM entry, or nil.
function M.rom_for(id, roms)
    local cart = M.cartridge_for(id)
    if not cart then return nil end

    for _, title in ipairs(cart.titles or {}) do
        local want = M.norm_title(title)
        if want == '' then goto continue_title end

        for _, rom in ipairs(type(roms) == 'table' and roms or {}) do
            if type(rom) == 'table'
                and type(rom.header) == 'table'
                and rom.header.title ~= nil
                and M.norm_title(rom.header.title) == want then
                return rom
            end
        end

        ::continue_title::
    end

    return nil
end

--- Select the first bootable ROM for owned cartridges.
-- Expected owned shape:
--   { crystal_boy = true, carts = { [8105] = true } }
-- Returns:
--   rom_entry, cartridge_id, cartridge_name
-- Or nil if no bootable ROM is found.
function M.select_rom(owned, roms)
    if type(owned) ~= 'table' then return nil end
    if not owned.crystal_boy then return nil end

    for _, id in ipairs(M.sorted_owned(owned.carts)) do
        local rom = M.rom_for(id, roms)
        if rom then
            local cart = M.cartridge_for(id)
            return rom, id, cart and cart.name or nil
        end
    end

    return nil
end

return M
