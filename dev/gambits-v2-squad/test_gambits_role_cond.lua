-- Lucky / not lucky (Discord Syfin), the role conditions and the subject "its enemy's target" (Discord Neet / Jaymz), 2026-12-01.
-- Stand-in tests, no game, no server, no Ashita. The same set-up as test_gambits_cor.lua.
--   luajit test_gambits_role_cond.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                     <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
-- What does NOT run here: the C++ (squad_roll_pick_tests.cpp, squad_feedback_b7_tests.cpp; who the enemy attacks): checked in game on DEV.
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, WORK, SERVER_ROOT = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and WORK and SERVER_ROOT,
       'usage: test_gambits_role_cond.lua lua-dir gambits.lua job_ability.lua addon-dir work-dir server-root')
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

local function roleOn() SquadRoleCondEngine = function() return 1 end end
local function roleOff() SquadRoleCondEngine = nil end
roleOn()

-- ================================================================= the engine's numbers
section('gambits.lua: lucky / not lucky, the role conditions, the subject ENEMY_TARGET (as gambits_container.h)')
check(ai.c.ROLL_LUCKY == 54 and ai.c.ROLL_NOT_LUCKY == 55, 'ROLL_LUCKY 54, ROLL_NOT_LUCKY 55')
check(ai.c.IN_ROLE_TANK == 56 and ai.c.IN_ROLE_MELEE == 57 and ai.c.IN_ROLE_MAGE == 58 and ai.c.IN_ROLE_RANGED == 59, 'IN_ROLE_* 56-59')
check(ai.subject.ENEMY_TARGET == 3 and R.SUBJECTS.ENEMY_TARGET == 3, 'subject ENEMY_TARGET = 3 (gambits.lua and squad_rulesets.lua)')
do
    local h = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_container.h') or ''
    check(h:find('ROLL_LUCKY         = 54', 1, true) and h:find('ROLL_NOT_LUCKY     = 55', 1, true)
        and h:find('IN_ROLE_TANK       = 56', 1, true) and h:find('IN_ROLE_RANGED     = 59', 1, true), 'gambits_container.h has the same numbers')
    local s = readAll(SERVER_ROOT .. '/src/map/ai/helpers/squad_cond_subject.h') or ''
    check(s:find('EnemyTarget = 3', 1, true), 'squad_cond_subject.h: EnemyTarget = 3')
    local cpp = readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp') or ''
    check(cpp:find('"SquadRoleCondEngine"', 1, true), 'squad.cpp registers the marker SquadRoleCondEngine')
end

-- ================================================================= the Rule Set checks
section('squad_rulesets.lua: the new conditions and the subject')
do
    local syfin = r({ target = 'SELF', conds = { { 'ROLL_BELOW', 6 }, { 'ROLL_NOT_LUCKY' } }, action = { 'ja', 'DOUBLE_UP' } })
    check(problems(syfin) == '', 'Syfin: Roll below 6 + not lucky -> Double-Up is valid: ' .. problems(syfin))
    check(problems(r({ target = 'SELF', cond = { 'ROLL_LUCKY' }, action = { 'ja', 'DOUBLE_UP' } })) == '', 'lucky is valid')
    check(has(problems(r({ target = 'SELF', cond = { 'ROLL_LUCKY', 4 }, action = { 'ja', 'DOUBLE_UP' } })), 'takes no value'), 'lucky takes no value')

    local neet = r({ target = 'TARGET', conds = { { 'IN_ROLE_MAGE', nil, of = 'ENEMY_TARGET' } }, action = { 'ja', 'PROVOKE' } })
    check(problems(neet) == '', 'Neet: Enemy | its enemy\'s target is a Mage -> Provoke is valid: ' .. problems(neet))
    local jaymz = r({ target = 'TARGET', conds = { { 'NOT_STATUS', 'COPY_IMAGE', of = 'ENEMY_TARGET' } }, action = { 'ja', 'PROVOKE' } })
    check(problems(jaymz) == '', 'Jaymz: its enemy\'s target is missing Copy Image -> Provoke is valid: ' .. problems(jaymz))
    for _, n in ipairs({ 'IN_ROLE_TANK', 'IN_ROLE_MELEE', 'IN_ROLE_RANGED' }) do
        check(problems(r({ target = 'PARTY', cond = { n }, action = { 'family', 'CURE' } })) == '', n .. ' is valid on the rule\'s target')
    end

    check(has(problems(r({ target = 'TARGET', conds = { { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 2 }, of = 'ENEMY_TARGET' } },
        action = { 'ja', 'PROVOKE' } })), 'does not read a subject'), 'a subjectless condition about its enemy\'s target is refused')

    roleOff()
    check(has(problems(syfin), 'updated map server'), 'an older xi_map: ROLL_NOT_LUCKY is refused')
    check(has(problems(neet), 'updated map server'), 'an older xi_map: the role condition is refused')
    check(has(problems(jaymz), 'updated map server'), 'an older xi_map: a condition about ENEMY_TARGET is refused')
    roleOn()
end

-- ================================================================= squad.lua builds them
section('squad.lua: the rules reach the engine')
do
    local function build(rule)
        gambits = {}
        builder.applyRules({}, { rule }, false)
        return gambits[1]
    end

    local g = build({ on = true, target = 'SELF', cond = { 'ROLL_NOT_LUCKY' }, action = { 'ja', 'DOUBLE_UP' } })
    check(g and g.condition[1] == 55 and g.action[3] == 123, 'not lucky -> Double-Up: condition 55, job ability 123')
    local n = build({ on = true, target = 'TARGET', conds = { { 'IN_ROLE_MAGE', nil, of = 'ENEMY_TARGET' } }, action = { 'ja', 'PROVOKE' } })
    local first = n and n.condition
    if type(first) == 'table' and type(first[1]) == 'table' then
        first = first[1]
    end
    check(first and first[1] == 58 + 3 * 0x1000, 'its enemy\'s target is a Mage: condition 58 + 3 * 0x1000 (' .. tostring(first and first[1]) .. ')')
end

-- ================================================================= the wire and the catalog
section('!gsq: the subject ".T" and the catalog')
do
    local function cEntries(lines)
        local out = {}
        for _, l in ipairs(lines) do
            local ff = F(l)
            if ff[3] == 'cat' and ff[5] == 'c' then for e in (ff[6] .. ','):gmatch('([^,]+),') do out[e] = true end end
        end
        return out
    end

    local o = cEntries(run('catm 2 1 jmfso'))
    check(o['ROLL_LUCKY:n'] and o['ROLL_NOT_LUCKY:n'] and o['IN_ROLE_TANK:n'] and o['IN_ROLE_MAGE:n'], 'catm "jmfso" offers lucky, not lucky and the roles')
    local hasCap = false
    for c in (G.caps() .. ','):gmatch('([^,]+),') do hasCap = hasCap or c == 'rcond' end
    check(hasCap, 'hello caps carry rcond with the map server')
    roleOff()
    local off = cEntries(run('catm 4 1 jmfso'))
    check(not off['ROLL_NOT_LUCKY:n'] and not off['IN_ROLE_MAGE:n'], 'an older xi_map: not offered')
    check(off['ROLL_UNLUCKY:n'], '... the older roll conditions still are')
    local noCap = true
    for c in (G.caps() .. ','):gmatch('([^,]+),') do noCap = noCap and c ~= 'rcond' end
    check(noCap, '... and no rcond cap')
    roleOn()
end

-- ================================================================= the editor
section('editor 0.4.6: lucky / not lucky, Party role, Its enemy\'s target')
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
M.init({ now = function() return 100 end, queue_command = function() end })
local S = M._S
local function catalogFor(flags)
    local lines = run('catm 30 1' .. (flags and (' ' .. flags) or ''))
    local items, endF = {}, nil
    for _, l in ipairs(lines) do local ff = F(string.sub(l, 1, 150)); if ff[3] == 'end' then endF = ff else items[#items + 1] = ff end end
    return M.parse_catalog(items, endF)
end
do
    S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64,
                 caps = { live = true, subj = true, pchp = true, ecosys = true, cor1 = true, rcond = true } }
    local cat = catalogFor('jmfso')
    check(cat ~= nil and cat.conds.ROLL_NOT_LUCKY ~= nil and cat.conds.IN_ROLE_MAGE ~= nil, 'the catalog parses with the new conditions')

    local function subjKeys(target, of, job)
        S.draft = { job = job or 'PLD', rules = {} }
        local out = {}
        for _, subj in ipairs(M.subjects_for(1, target, cat, false, of)) do out[subj.key] = true end
        return out
    end
    check(subjKeys('TARGET', 'ENEMY_TARGET').ROLE, 'Party role is offered for "Its enemy\'s target"')
    check(subjKeys('TARGET', 'ENEMY_TARGET').STATUS, 'Status is offered for "Its enemy\'s target" (Jaymz: Copy Image)')
    check(not subjKeys('TARGET', 'ENEMY_TARGET').ENEMY, 'enemy-only subjects (readying a WS ...) are not')
    -- (0.4.29, Discord TinyRhino) with no subject of its own an enemy-only subject is offered for any target
    check(subjKeys('SELF', nil).ENEMY == (M.f22_ready() == true) and subjKeys('TARGET', nil).ENEMY, 'enemy-only subjects for Self: only when the server reads subjects')
    check(not subjKeys('TARGET', 'ENEMY_TARGET').PCOUNT, 'counts (subjectless) are not')
    check(subjKeys('SELF', nil, 'COR').ROLL, 'a Corsair Rule Set still offers Phantom Roll')

    local order = M.subject_order(nil)
    check(order[#order] == 'ENEMY_TARGET' and M.subject_label('ENEMY_TARGET') == 'Its enemy\'s target', 'the subject picker offers "Its enemy\'s target" with rcond')
    S.server.caps.rcond = nil
    order = M.subject_order(nil)
    check(order[#order] == 'ENEMY', '... not without rcond')
    check(M.subject_order('ENEMY_TARGET')[4] == 'ENEMY_TARGET', '... unless the rule already has it (shown, then refused by the check)')
    S.server.caps.rcond = true

    -- Neet's rule through the editor and the server
    local row = { on = true, target = 'TARGET', cond = 'IN_ROLE_MAGE', cond_of = 'ENEMY_TARGET', kind = 'ja', name = 'PROVOKE' }
    local keys = M.COND_SLOTS[1]
    row[keys[3]] = 'ENEMY_TARGET'
    local w = M.encode_rule(row)
    check(w ~= nil and has(w, 'IN_ROLE_MAGE.T'), 'on the wire: IN_ROLE_MAGE.T (' .. tostring(w) .. ')')
    local back = w and G.decodeRule(w, 1)
    check(back ~= nil and problems(back) == '', 'the server decodes and accepts it: ' .. tostring(back and problems(back)))
    local c1 = back and R.condList(back)[1]
    check(c1 and c1[1] == 'IN_ROLE_MAGE' and c1.of == 'ENEMY_TARGET', 'decoded: IN_ROLE_MAGE about ENEMY_TARGET')
    check(M.check_draft({ name = 'X', job = 'PLD', rules = { row } }, cat) == nil, 'the editor accepts it: ' .. tostring(M.check_draft({ name = 'X', job = 'PLD', rules = { row } }, cat)))
    check(has(M.rule_summary(row, cat), 'its enemy\'s target: '), 'the rule list says "its enemy\'s target: ..." (' .. M.rule_summary(row, cat) .. ')')
    S.server.caps.rcond = nil
    check(has(M.check_draft({ name = 'X', job = 'PLD', rules = { row } }, cat) or '', 'server update'), 'without rcond: the editor refuses it')
    S.server.caps.rcond = true

    -- Syfin's rule
    local du = { on = true, target = 'SELF', cond = 'ROLL_BELOW', arg = '6', kind = 'ja', name = 'DOUBLE_UP' }
    local k2 = M.COND_SLOTS[2]
    du[k2[1]] = 'ROLL_NOT_LUCKY'
    local w2 = M.encode_rule(du)
    local b2 = w2 and G.decodeRule(w2, 1)
    check(b2 ~= nil and problems(b2) == '', 'Roll below 6 + not lucky -> Double-Up: the server accepts it (' .. tostring(w2) .. ')')
    check(M.cond_label('ROLL_NOT_LUCKY') == 'Roll is not its lucky number' and M.cond_label('IN_ROLE_TANK') == 'Party role is Tank', 'labels')
    check(M.SUBJECT_OF.ROLL_NOT_LUCKY and M.SUBJECT_OF.ROLL_NOT_LUCKY.subj.key == 'ROLL', 'not lucky is a comparison of Phantom Roll')

    -- a server with the roll conditions but without rcond still offers Phantom Roll (the late comparisons do not count)
    local catOld = { conds = {} }
    for k, v in pairs(cat.conds) do if k ~= 'ROLL_LUCKY' and k ~= 'ROLL_NOT_LUCKY' then catOld.conds[k] = v end end
    S.draft = { job = 'COR', rules = {} }
    local found = false
    for _, subj in ipairs(M.subjects_for(1, 'SELF', catOld, false, nil)) do found = found or subj.key == 'ROLL' end
    check(found, 'Phantom Roll is offered on a server without lucky / not lucky')
end

io.write(string.format('\n%d passed, %d failed\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
