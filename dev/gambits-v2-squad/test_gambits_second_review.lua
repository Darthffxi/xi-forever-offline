-- Gambits 0.4.9 / the second conditions review (2026-12-01): one party role per job and several per member (Party roles as
-- checkboxes, !squad partyrole tank mage, prs 17-31), "Party role is not", conditions offered only where they can be true,
-- (remove) on the first row, groups, names, MP merged, everyday examples, the default Erase rules. Stand-in tests, no game.
--   luajit test_gambits_second_review.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                         <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, WORK, SERVER_ROOT = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and WORK and SERVER_ROOT,
       'usage: test_gambits_second_review.lua lua-dir gambits.lua job_ability.lua addon-dir work-dir server-root')
package.path = ADDON_DIR .. '/?.lua;' .. package.path
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', l, '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function readAll(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local loadChunk = loadstring or load

-- ---------------------------------------------------------------- the server bits, from the server's own files
dofile(GAMBITS)
xi = rawget(_G, 'xi') or {}
for _, e in ipairs({ 'effect', 'mod', 'job', 'merit', 'skill', 'inv', 'element', 'msg_basic' }) do
    dofile(SERVER_ROOT .. '/scripts/enum/' .. e .. '.codegen.lua')
end
dofile(SERVER_ROOT .. '/scripts/enum/magic.lua')
dofile(SERVER_ROOT .. '/scripts/enum/item.lua')
dofile(JA_ENUM)
xi.effectFlag = xi.effectFlag or { DISPELABLE = 1, ERASABLE = 2, ROLL = 0x200 }
xi.mobFamily = { GOBLIN = 58 }
xi.objType = { PC = 1, TRUST = 0x20 }
xi.msg = xi.msg or {}
xi.msg.channel = { SYSTEM_3 = 121 }
xi.settings = { main = { RESTRICT_CONTENT = 1, ENABLE_COP = 1, ENABLE_ROTZ = 1, ENABLE_TOAU = 1, ENABLE_WOTG = 0 } }
SquadJobExpansionEngine = function() return 1 end
SquadRoleFilterEngine = function() return 1 end
SquadApplyWeaponSkills = function() return true end
SquadStatusTierEngine = function() return 1 end
SquadFeedbackEngine = function() return 1 end
SquadCondSubjectEngine = function() return 1 end
SquadPartyCountHp = function() return 1 end
SquadEcosystemEngine = function() return 1 end
local function corOn() SquadCorEngine = function() return 1 end end
local function corOff() SquadCorEngine = nil end
corOn()
GetAbility = function(id) return { id = id } end
GetSpell = function() return { getSpellFamily = function() return 0 end } end

package.preload['modules/custom/lua/squad_rulesets'] = function() return dofile(LUA_DIR .. '/squad_rulesets.lua') end
package.preload['modules/custom/lua/squad_ability_rules'] = function() return dofile(LUA_DIR .. '/squad_ability_rules.lua') end
package.preload['modules/custom/lua/squad_ja_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_ja_jobs_data.lua') end
package.preload['modules/custom/lua/squad_rulesets_store'] = function() return dofile(LUA_DIR .. '/squad_rulesets_store.lua') end
package.preload['modules/custom/lua/squad_spell_jobs_data'] = function() return dofile(LUA_DIR .. '/squad_spell_jobs_data.lua') end
package.preload['modules/custom/lua/squad_ws'] = function() return dofile(LUA_DIR .. '/squad_ws.lua') end
package.preload['modules/custom/lua/squad_rulesets_data'] = function() return { format = 'xifo-ruleset-store', version = 1, sets = {} } end
local R = require('modules/custom/lua/squad_rulesets')

do -- xi.squad.levelsFor from squad.lua itself (the catalog asks it for a mate's levels)
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('local function jobLevel%('))
    local b = assert(src:find('\nxi%.squad%.levelsFor = levelsFor', a))
    xi.squad = xi.squad or {}
    xi.squad.levelsFor = assert(loadChunk('local SUB_UNLOCK_LEVEL = ' .. src:match('local SUB_UNLOCK_LEVEL = (%d+)')
        .. '\n' .. src:sub(a, b) .. '\nreturn levelsFor', '=squad.lua levelsFor'))()
end

-- squad.lua's rule builder: ruleArg .. applyRules, as the file has them, with stand-ins for what they call
local gambits = {}
local builder
do
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('local function ruleArg%('))
    local b = assert(src:find('\n%-%- Runs one part', a))
    local function cond(id, arg) return { id, type(arg) == 'string' and xi.effect[arg] or (arg or 0) } end
    local function both(x, y) if x == nil or y == nil then return nil end return { x, y } end
    local env = setmetatable({
        cond = cond, both = both, profileLevel = 75,
        spell = function(name) return xi.magic.spell[name] and { ai.r.MA, ai.s.SPECIFIC, xi.magic.spell[name] } or nil end,
        family = function(name) return { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily[name] or 0 } end,
        addGambit = function(mob, target, condition, action, retry)
            if condition == nil or action == nil then
                return
            end

            gambits[#gambits + 1] = { target = target, condition = condition, action = action, retry = retry }
        end,
    }, { __index = _G })
    local text = src:sub(a, b) .. '\nreturn { ruleCondition = ruleCondition, ruleAction = ruleAction, applyRules = applyRules }'
    local chunk
    if setfenv then
        chunk = assert(loadChunk(text, '=squad.lua rules'))
        setfenv(chunk, env)
    else
        chunk = assert(load(text, '=squad.lua rules', 't', env))
    end
    builder = chunk()
end
squadScrollsOn = function() return false end
GetSquadUnlocks = function() return {} end

local srv = { cv = {}, lv = {}, printed = {}, party = {} }
function srv:getID() return 1 end
function srv:getCharVar(k) return self.cv[k] or 0 end
function srv:setCharVar(k, v) self.cv[k] = v end
function srv:getLocalVar(k) return self.lv[k] or 0 end
function srv:setLocalVar(k, v) self.lv[k] = v end
function srv:printToPlayer(text) self.printed[#self.printed + 1] = text end
function srv:getPartyWithTrusts() return self.party end
function srv:getMainLvl() return 75 end
function srv:getMainJob() return 1 end
function srv:hasJob() return true end
function srv:getObjType() return xi.objType.PC end
GetSquad = function() return { { slot = 1, id = 101, name = 'Ruri', mjob = 17, sjob = 0, jobs = { [17] = { level = 75 } } } } end

local G = dofile(LUA_DIR .. '/gambits_squad.lua')
local function run(line) srv.printed = {}; G.handle(srv, line); return srv.printed end
local function F(line) return G.splitPlain(line, '|') end
local function problems(rule) return table.concat(R.ruleProblems(rule), '; ') end
local function has(text, part) return text ~= nil and string.find(text, part, 1, true) ~= nil end
local function r(t) t.id, t.on = t.id or 'r1', true; return t end

SquadRoleCondEngine = function() return 1 end
SquadRoleNotEngine = function() return 1 end
local DATA = dofile(ADDON_DIR .. '/gambits_data.lua')
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
M.init({ now = function() return 100 end, queue_command = function() end, addon_data = DATA,
         get_pref = function() return nil end, set_pref = function() end })
local S = M._S
S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64,
             caps = { live = true, subj = true, pchp = true, ecosys = true, cor1 = true, rcond = true, prmulti = true } }
local function catalogFor(flags)
    local lines = run('catm 30 1' .. (flags and (' ' .. flags) or ''))
    local items, endF = {}, nil
    for _, l in ipairs(lines) do local ff = F(string.sub(l, 1, 150)); if ff[3] == 'end' then endF = ff else items[#items + 1] = ff end end
    return M.parse_catalog(items, endF)
end
local cat = catalogFor('jmfso')
local J = dofile(LUA_DIR .. '/squad_jobs.lua')
package.preload['modules/custom/lua/squad_jobs'] = function() return J end
package.loaded['modules/custom/lua/squad_jobs'] = J

-- ================================================================= roles: one per job, several per member
section('party roles: one role per job, several per member, "is not" (the owner, 2026-12-01)')
do
    check(J.autoTargets(7) == 'T' and J.autoTargets(22) == 'T' and J.autoTargets(16) == 'C' and J.autoTargets(1) == 'M'
        and J.autoTargets(17) == 'R', 'by job: PLD and RUN Tank, BLU Mage, WAR Melee, COR Ranged')
    check(J.roleValue(1 + 4) == 21 and J.roleValue(4) == 3 and J.roleValue(0) == 0, 'Tank + Mage = 21; Mage alone = 3 (as before); none = 0')
    check(M.role_value(1 + 4) == 21 and M.role_value(2) == 2 and M.role_mask(21) == 5 and M.role_letters(21) == 'TC'
        and M.role_name(21) == 'Tank + Mage' and M.role_name(0) == 'Auto' and M.role_effective(21, 'T') == 'TC'
        and M.role_effective(0, 'C') == 'C', 'the editor reads the same values: 21 = Tank + Mage, letters TC')
    check(M.role_valid(21) and M.role_valid(3) and not M.role_valid(16) and not M.role_valid(7) and M.role_valid(5) and M.role_valid(32) and not M.role_valid(48), 'valid stored roles: 0-5, 17-47 (Healer, 2026-12-03)')
    check(M.roles_multi(), 'the checkboxes need the cap prmulti')
    check(has(G.caps(), 'prmulti'), 'hello caps carry prmulti with the map server')

    -- the !squad partyrole command with several words
    local said = {}
    local player = { cv = {}, lv = {} }
    function player:getCharVar(k) return self.cv[k] or 0 end
    function player:setCharVar(k, v) self.cv[k] = v end
    function player:getLocalVar(k) return self.lv[k] or 0 end
    function player:setLocalVar(k, v) self.lv[k] = v end
    function player:getID() return 1 end
    function player:getPartyWithTrusts() return {} end
    function player:getMainJob() return 3 end
    local squad = { { slot = 2, id = 102, name = 'Lyra', mjob = 22 } }
    local h = { say = function(_, t) said[#said + 1] = t end, findMate = function(sq, slot) for _, m in ipairs(sq) do if m.slot == slot then return m end end end,
                more = { 'mage' } }
    J.partyRoleCommand(player, squad, '2', 'tank', h)
    check(player.cv.SQUAD_PROLE_102 == 21 and said[#said]:find('tank + mage', 1, true), '!squad partyrole 2 tank mage: stored 21, said "tank + mage": ' .. tostring(said[#said]))
    h.more = {}
    J.partyRoleCommand(player, squad, '2', 'auto', h)
    check(player.cv.SQUAD_PROLE_102 == 0, '... auto: back to by job')

    -- !gsq prs takes several roles
    local o = run('prs 501 0 21')
    check(o[1] and o[1]:find('|pr|0|', 1, true) and o[1]:find('|21|', 1, true), 'prs 0 21 (you as Tank + Mage): accepted: ' .. tostring(o[1]))
    local bad = run('prs 502 0 16')
    check(bad[1] and bad[1]:find('|err|', 1, true), 'prs 16 (no role ticked) is refused: the editor sends 0 for that')

    -- the conditions
    check(problems(r({ target = 'TARGET', conds = { { 'NOT_HAS_TOP_ENMITY' }, { 'NOT_IN_ROLE_TANK', nil, of = 'ENEMY_TARGET' } },
        action = { 'ja', 'PROVOKE' } })) == '', 'Its enemy\'s target is not a Tank -> Provoke is valid')
    check(ai.c.NOT_IN_ROLE_TANK == 60 and ai.c.NOT_IN_ROLE_RANGED == 63, 'NOT_IN_ROLE_* 60-63')
    check(cat.conds.NOT_IN_ROLE_MAGE ~= nil, 'offered in the catalog with the map server')
    SquadRoleNotEngine = nil
    check(has(problems(r({ target = 'TARGET', cond = { 'NOT_IN_ROLE_TANK' }, action = { 'ja', 'PROVOKE' } })), 'updated map server'),
        'an older xi_map: refused')
    local catOld = catalogFor('jmfso')
    check(catOld.conds.NOT_IN_ROLE_MAGE == nil and catOld.conds.IN_ROLE_MAGE ~= nil, '... and not offered (the positive roles still are)')
    SquadRoleNotEngine = function() return 1 end
    check(M.cond_label('NOT_IN_ROLE_TANK') == 'Party role is not Tank', 'its label')

    local h2 = readAll(SERVER_ROOT .. '/src/map/ai/helpers/squad_party_role.h') or ''
    check(h2:find('case 16: // BLU', 1, true) and h2:find('inline constexpr uint32_t MultiBase = 16;', 1, true), 'squad_party_role.h: BLU in the Mage cases, MultiBase 16')
end

-- ================================================================= Step A: where a condition can be true
section('editor 0.4.9: conditions only where they can be true (second review N1 / N4 / N5)')
do
    local function offered(target, of, job)
        S.draft = { job = job or 'PLD', rules = {} }
        local out = {}
        for _, s in ipairs(M.subjects_for(2, target, cat, true, of)) do out[s.key] = true end
        return out
    end
    check(not offered('TARGET', nil).ROLE, 'Party role is not offered about the enemy (a monster has none)')
    check(offered('TARGET', 'ENEMY_TARGET').ROLE and offered('PARTY', nil).ROLE and offered('TARGET', 'SELF').ROLE,
        '... it is about Its enemy\'s target, a party member, This mate')
    check(not offered('TARGET', 'ENEMY').ROLE, '... not about Its enemy')
    check(offered('SELF', nil, 'COR').ROLL and offered('TARGET', 'SELF', 'COR').ROLL and not offered('PARTY', nil, 'COR').ROLL
        and not offered('TARGET', nil, 'COR').ROLL, 'Phantom Roll only about the Corsair itself')
    check(offered('TARGET', nil).AGGRO and offered('SELF', nil).AGGRO and offered('PARTY', 'SELF').AGGRO and offered('ENEMY_ADD', nil).AGGRO,
        'Aggro about the monster, an Add, or This mate')
    check(not offered('PARTY', nil).AGGRO and not offered('TARGET', 'ENEMY_TARGET').AGGRO and not offered('TANK', nil).AGGRO,
        '... not about a party member or Its enemy\'s target')
    check(M.subject_misfit(M.SUBJECT_OF.IN_ROLE_TANK.subj, 'TARGET', nil):find('monster has no party role', 1, true),
        'a saved "Target: Party role" on the enemy says why it never fires')
    check(M.SUBJECT_HELP.AGGRO:find('THIS squad mate', 1, true), 'the Aggro help says it is about this mate')

    -- (remove) on the first row
    local row = { on = true, target = 'TARGET', cond = 'ALWAYS', cond2 = 'ROLL_BELOW', arg2 = '6', cond3 = 'ROLL_NOT_LUCKY', kind = 'ja', name = 'DOUBLE_UP' }
    M.set_condition(row, 1, nil, cat)
    check(row.cond == 'ROLL_BELOW' and row.arg == '6' and row.cond2 == 'ROLL_NOT_LUCKY' and row.cond3 == nil, 'removing the first row moves the others up')
    local one = { on = true, target = 'SELF', cond = 'HPP_LT', arg = '50', kind = 'ja', name = 'X' }
    M.set_condition(one, 1, nil, cat)
    check(one.cond == 'HPP_LT', 'a single condition cannot be removed (a rule needs one)')
end

-- ================================================================= Step B: groups, names, merges, examples
section('editor 0.4.9: groups, names, MP merged, examples (second review step B)')
do
    S.draft = { job = 'WHM', rules = {} }
    local keys = M.grouped_keys(M.subjects_for(1, 'PARTY', cat, false, nil))
    check(keys[1] == 'HDR:Basics' and M.is_group_header(keys[1]) and not M.is_group_header('HP'), 'the list starts with the Basics header')
    local seen, n = {}, 0
    for _, k in ipairs(keys) do if not M.is_group_header(k) then n = n + 1; seen[k] = true end end
    check(seen.HP and seen.MP and seen.STATUS and not seen.MISSING and not seen.FAMILY and not seen.PCOUNT and not seen.MPUSER and not seen.HASMP,
        'Missing HP, Enemy family and the counts are under Advanced; MP (mages) and Uses MP are part of MP')
    check(n <= 14, 'the common list is short: ' .. n .. ' types')
    local mp = M.SUBJECT_OF.HAS_MP_MPP_LT
    check(mp and mp.subj.key == 'MP' and M.SUBJECT_OF.HAS_MP.subj.key == 'MP' and M.SUBJECT_OF.MPP_LT.subj.key == 'MP',
        'MP, MP only if it has MP, and Uses MP are one type (the same five conditions)')
    local r1 = { on = true, target = 'CASTER', cond = 'HAS_MP_MPP_LT', arg = '50', kind = 'spell', name = 'REFRESH' }
    check(G.decodeRule(M.encode_rule(r1), 1) and problems(G.decodeRule(M.encode_rule(r1), 1)) == '', 'a saved "MP (mages)" rule travels unchanged')
    check(M.SUBJECT_NAMES.SELF == 'This mate' and M.target_label('TRIGGER_SELF_ACTION_TARGET') == 'Enemy, checked on this mate (old)'
        and M.kind_label('spell') == 'Specific spell', 'the new words')
    check(M.rule_summary({ on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE' }, cat):find('^Party member: ') ~= nil,
        'the rule list keeps the short "Party member:"')
    local ex = {}
    for _, e in ipairs(M.examples_for(cat)) do ex[e.key] = e end
    check(ex.cure and ex.notank and ex.utsusemi and ex.refresh and ex.provmage and ex.provshadow, 'the everyday examples and the two Provoke rules are offered')
    for key, e in pairs(ex) do
        for i, rule in ipairs(e.rules) do
            local back = G.decodeRule(M.encode_rule(rule), i)
            check(back and problems(back) == '', string.format('example %s rule %d: the server accepts it %s', key, i, back and problems(back) or 'not decoded'))
        end
    end
    S.server.caps.rcond = nil
    local without = {}
    for _, e in ipairs(M.examples_for(cat)) do without[e.key] = true end
    check(not without.provmage and without.cure, 'without rcond the Provoke-by-role examples are not offered')
    S.server.caps.rcond = true
end

-- ================================================================= the default job rules
section('squad.lua: the default Erase rules use ERASABLE (no loop on a permanent effect)')
do
    -- (the sweep, 2026-12-07) the built-in lists are gone: the Erase rules are rows of the Stock sets (WHM and SCH-less: two jobs)
    local sq = readAll(LUA_DIR .. '/squad_default_sets.lua') or ''
    local _, n = sq:gsub("cond = { 'ERASABLE' }, action = { 'spell', 'ERASE' }", '')
    check(n == 4, 'all four Stock Erase rules use ERASABLE (' .. n .. ')')
end

section('squad.cpp: a grip is never a second weapon (Discord Syfin, 2026-12-01)')
do
    local sc = readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp') or ''
    check(sc:find('subItem->getDamage() == 0 || subItem->getSkillType() == xi::SkillType::None ||', 1, true), 'a sub item without a weapon skill (grip, strap) is skipped for dual wield')
end

io.write(string.format('\n%d passed, %d failed\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
