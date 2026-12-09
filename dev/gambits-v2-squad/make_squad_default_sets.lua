-- Gambits-only plan, phase 2 (D6): the server's default Rule Sets, made from the editor's Stock starters.
--
-- The Gambits editor's "Stock <job>" starters (addons-src/Gambits/squad_editor.lua M.STOCK_TEMPLATES) are the one place
-- the squad's standard rules are written. This script turns them into the file the server reads for a member with no Rule
-- Set of its own (modules/custom/lua/squad_default_sets.lua): every starter row goes through the editor's own encoder and
-- the server's own decoder (M.encode_rule -> G.decodeRule), so the file holds exactly the rules a player gets from the
-- Starter button.
--
--   luajit make_squad_default_sets.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--          <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <server root> [--check]
-- Without --check the file is written; with it the file is only compared (exit 1 when it differs or is missing).
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, SERVER_ROOT, MODE = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and SERVER_ROOT,
       'usage: make_squad_default_sets.lua lua-dir gambits.lua job_ability.lua addon-dir server-root [--check]')
package.path = ADDON_DIR .. '/?.lua;' .. package.path

-- ---------------------------------------------------------------- the server's own names
dofile(GAMBITS)
xi = rawget(_G, 'xi') or {}
dofile(SERVER_ROOT .. '/scripts/enum/effect.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/mod.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/magic.lua')
dofile(JA_ENUM)
xi.msg = { channel = { SYSTEM_3 = 121 } }
xi.settings = { main = {} }
package.preload['modules/custom/lua/squad_rulesets'] = function() return dofile(LUA_DIR .. '/squad_rulesets.lua') end
package.preload['modules/custom/lua/squad_ability_rules'] = function() return dofile(LUA_DIR .. '/squad_ability_rules.lua') end
package.preload['modules/custom/lua/squad_ja_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_ja_jobs_data.lua') end
package.preload['modules/custom/lua/squad_rulesets_store'] = function() return dofile(LUA_DIR .. '/squad_rulesets_store.lua') end
package.preload['modules/custom/lua/squad_rulesets_data'] = function() return { format = 'xifo-ruleset-store', version = 1, sets = {} } end
local G = dofile(LUA_DIR .. '/gambits_squad.lua')
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
M.init({ now = function() return 0 end, queue_command = function() end })
M._S.server = { version = 99, maxRules = 32, maxLine = 120, maxChunks = 64 }

-- ---------------------------------------------------------------- a rule table as Lua text, always in the same order
local KEY_ORDER = { 'id', 'on', 'target', 'include', 'exclude', 'cond', 'cond2', 'conds', 'wake', 'ooc', 'early', 'action', 'retry', 'level' }
local function lit(v)
    if type(v) == 'string' then
        return string.format('%q', v):gsub('^"', "'"):gsub('"$', "'")
    elseif type(v) ~= 'table' then
        return tostring(v)
    end

    local parts, seen = {}, {}
    for i = 1, #v do
        parts[#parts + 1] = lit(v[i])
        seen[i] = true
    end

    local keys = {}
    for k in pairs(v) do
        if not seen[k] then
            keys[#keys + 1] = k
        end
    end

    local rank = {}
    for i, k in ipairs(KEY_ORDER) do rank[k] = i end
    table.sort(keys, function(a, b)
        local ra, rb = rank[a] or 99, rank[b] or 99
        if ra ~= rb then return ra < rb end
        return tostring(a) < tostring(b)
    end)
    for _, k in ipairs(keys) do
        assert(type(k) == 'string' and k:match('^[%a_][%w_]*$'), 'unexpected key ' .. tostring(k))
        parts[#parts + 1] = k .. ' = ' .. lit(v[k])
    end

    return '{ ' .. table.concat(parts, ', ') .. ' }'
end

local JOBS = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'SMN', 'BLU', 'COR', 'PUP' }
local out = {
    '-- GENERATED from the Gambits editor\'s Stock starters (kit: addons-src/Gambits/squad_editor.lua M.STOCK_TEMPLATES) by',
    '-- kit dev/gambits-v2-squad/make_squad_default_sets.lua. Do not edit by hand: change the starter and run the script.',
    '--',
    '-- The default Rule Set of each main job: what a squad mate, a bot of your party or you yourself (!gambits on) runs when no',
    '-- Rule Set is chosen for it (squad_rulesets.lua R.stockSet / R.forMob). Rows for a sub job come last; a row the member',
    '-- cannot use (another sub job, its level, an older map server) is left out when the rules are put in.',
    'return {',
    "    format = 'xifo-default-sets', version = 1,",
    '    sets = {',
}
for _, job in ipairs(JOBS) do
    local t = assert(M.STOCK_TEMPLATES[job], 'no Stock starter for ' .. job)
    out[#out + 1] = string.format('        %s = { name = %s,%s', job, lit(t.name),
        t.smnSettings and (' smnSettings = ' .. lit(t.smnSettings) .. ',') or '')
    out[#out + 1] = '            rules = {'
    for i, row in ipairs(t.rules) do
        local wire = M.encode_rule(row)
        local rule, why = G.decodeRule(wire, i)
        assert(rule, string.format('%s rule %d (%s): %s', job, i, wire, tostring(why)))
        out[#out + 1] = '                ' .. lit(rule) .. ','
    end

    out[#out + 1] = '            } },'
end

out[#out + 1] = '    },'
out[#out + 1] = '}'
local text = table.concat(out, '\n') .. '\n'
local path = LUA_DIR .. '/squad_default_sets.lua'
local function readAll(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return (s:gsub('\r\n', '\n')) end
if MODE == '--check' then
    if readAll(path) ~= text then
        io.write('squad_default_sets.lua is not up to date with the Stock starters: run make_squad_default_sets.lua\n')
        os.exit(1)
    end

    io.write('squad_default_sets.lua is up to date\n')
else
    local f = assert(io.open(path, 'wb'))
    f:write(text)
    f:close()
    io.write('wrote ' .. path .. '\n')
end
