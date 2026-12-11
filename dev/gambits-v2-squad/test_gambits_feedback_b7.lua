-- Gambits feedback batch B7-F24 (2026-11-27): F22 more conditions with subjects, F10 the burst tier cap, F20 ERASABLE, F21 the
-- target ENEMY_ADD, F18 Wake to act, and the editor's examples. Stand-in tests, no game, no server, no Ashita.
--   luajit test_gambits_feedback_b7.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                       <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
--                                       [<base kit>/addons-src/Gambits]
-- What runs for real: squad_rulesets.lua (checks), gambits_squad.lua v12 (the codec, catm "jmfs", caps), squad.lua's rule
-- builder (ruleCondition / ruleAction / applyRules: what the engine is given), the editor (squad_editor.lua: rows, codec, checks,
-- texts, examples) and share_code.lua (format 1 unchanged, format 2). The optional last argument is an older Gambits folder:
-- its share_code.lua must refuse a format 2 code, and must write the same format 1 code as the new one.
-- What does NOT run here: the C++ (subjects in CheckTrigger, ERASABLE, ENEMY_ADD, the tier cap, WAKE): squad_feedback_b7_tests.cpp
-- tests their rules, the engine is checked in game.
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, WORK, SERVER_ROOT, OLD_ADDON = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6], arg[7]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and WORK and SERVER_ROOT,
       'usage: test_gambits_feedback_b7.lua lua-dir gambits.lua job_ability.lua addon-dir work-dir server-root [old-addon-dir]')
package.path = ADDON_DIR .. '/?.lua;' .. package.path
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', l, '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function readAll(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local loadChunk = loadstring or load

-- ---------------------------------------------------------------- the server bits, from the server's own files
dofile(GAMBITS)
xi = rawget(_G, 'xi') or {}
dofile(SERVER_ROOT .. '/scripts/enum/effect.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/mod.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/magic.lua')
dofile(JA_ENUM)
xi.effectFlag = xi.effectFlag or { DISPELABLE = 1, ERASABLE = 2 }
xi.mobFamily = { GOBLIN = 58 }
xi.objType = { PC = 1, TRUST = 2 }
xi.msg = { channel = { SYSTEM_3 = 121 } }
xi.settings = { main = { RESTRICT_CONTENT = 1, ENABLE_COP = 1, ENABLE_ROTZ = 1, ENABLE_TOAU = 1, ENABLE_WOTG = 0 } }
SquadOwnerMerit = function() return 0 end
SquadJobExpansionEngine = function() return 1 end
SquadRoleFilterEngine = function() return 1 end
SquadApplyWeaponSkills = function() return true end
SquadStatusTierEngine = function() return 1 end
SquadFeedbackEngine = function() return 1 end
local function engineOn() SquadCondSubjectEngine = function() return 1 end end
local function engineOff() SquadCondSubjectEngine = nil end
engineOn()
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
                return -- (as squad.lua's addGambit: a rule without both is never added)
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
GetSquad = function() return { { slot = 1, id = 101, name = 'Heala', mjob = 5, sjob = 0, jobs = { [5] = { level = 75 } } } } end

local G = dofile(LUA_DIR .. '/gambits_squad.lua')
local function run(line) srv.printed = {}; G.handle(srv, line); return srv.printed end
local function F(line) return G.splitPlain(line, '|') end
local function problems(rule) return table.concat(R.ruleProblems(rule), '; ') end
local function has(text, part) return text ~= nil and string.find(text, part, 1, true) ~= nil end

-- ================================================================= the engine's numbers
section('gambits.lua: the new numbers (as gambits_container.h)')
check(ai.c.ERASABLE == 47 and ai.c.WAKE == 48, 'ERASABLE 47, WAKE 48')
check(ai.t.ENEMY_ADD == 15, 'the target ENEMY_ADD 15')
check(ai.SUBJECT_STEP == 0x1000 and ai.subject.SELF == 1 and ai.subject.ENEMY == 2, 'a subject: condition + subject * 0x1000 (1 self, 2 enemy)')

-- ================================================================= F22 / F10 / F18 / F20 / F21: the Rule Set checks
section('squad_rulesets.lua: conds, subjects, burstcap, wake, ERASABLE, ENEMY_ADD')
do
    local function r(t) t.id, t.on = t.id or 'r1', true; return t end
    local selfMp = { 'MPP_GTE', 30, of = 'SELF' }
    check(problems(r({ target = 'TARGET', conds = { { 'MB_AVAILABLE' }, selfMp }, action = { 'burst' } })) == '',
        'a burst rule with "Self: MP at least 30%" is valid')
    check(problems(r({ target = 'PARTY', conds = { { 'HPP_LT', 50 }, { 'HPP_LT', 80, of = 'ENEMY' }, { 'MPP_GTE', 20, of = 'SELF' },
        { 'NOT_STATUS', 'SLEEP_I' } }, action = { 'family', 'CURE' } })) == '', 'four conditions on three subjects are valid')
    check(has(problems(r({ target = 'PARTY', conds = { { 'ALWAYS' }, { 'ALWAYS' }, { 'ALWAYS' }, { 'ALWAYS' }, { 'ALWAYS' } },
        action = { 'family', 'CURE' } })), 'list of 1-4'), 'five conditions are refused')
    check(has(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 50 }, conds = { { 'HPP_LT', 50 } }, action = { 'family', 'CURE' } })),
        'one or the other'), 'cond and conds together are refused')
    check(has(problems(r({ target = 'PARTY', conds = { { 'PARTY_COUNT', { cmp = 'AT_LEAST', count = 2 }, of = 'SELF' } },
        action = { 'family', 'CURAGA' } })), 'does not read a subject'), 'a subject on a condition that reads none is refused')
    check(has(problems(r({ target = 'PARTY', conds = { { 'HPP_LT', 50, of = 'BOSS' } }, action = { 'family', 'CURE' } })),
        'TARGET, SELF or ENEMY'), 'an unknown subject is refused')
    check(has(problems(r({ target = 'PARTY', conds = { { 'HPP_LT', 50, extra = 1 } }, action = { 'family', 'CURE' } })),
        'only'), 'a condition with another key is refused')
    check(has(problems(r({ target = 'TARGET', cond = { 'MB_AVAILABLE' }, cond2 = selfMp, action = { 'burst' } })), 'goes in conds'),
        'a subject in the old cond2 is refused (cond / cond2 always meant the target)')
    check(problems(r({ target = 'TARGET', conds = { { 'MB_AVAILABLE' } }, action = { 'burstcap', 3 } })) == '', 'burstcap 3 is valid')
    check(has(problems(r({ target = 'TARGET', cond = { 'MB_AVAILABLE' }, action = { 'burstcap', 7 } })), 'highest tier'), 'burstcap 7 is refused')
    check(problems(r({ target = 'PARTY', cond = { 'ERASABLE' }, action = { 'spell', 'ERASE' } })) == '', 'ERASABLE -> Erase is valid')
    check(problems(r({ target = 'ENEMY_ADD', cond = { 'ALWAYS' }, action = { 'family', 'SLEEP' } })) == '', 'ENEMY_ADD -> Sleep is valid')
    check(problems(r({ target = 'PARTY_LOWEST_HPP', cond = { 'HPP_LT', 40 }, action = { 'family', 'CURE' }, wake = true })) == '',
        'Wake to act is valid')
    check(has(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 40 }, action = { 'family', 'CURE' }, wake = 'yes' })), 'true or false'),
        'wake must be a boolean')

    engineOff()
    local why = problems(r({ target = 'TARGET', conds = { { 'MB_AVAILABLE' }, selfMp }, action = { 'burst' } }))
    check(has(why, 'updated map server'), 'an older xi_map: a subject is refused (never run without it): ' .. why)
    check(has(problems(r({ target = 'PARTY', cond = { 'ERASABLE' }, action = { 'spell', 'ERASE' } })), 'updated map server'), '... and ERASABLE')
    check(has(problems(r({ target = 'ENEMY_ADD', cond = { 'ALWAYS' }, action = { 'family', 'SLEEP' } })), 'updated map server'), '... and ENEMY_ADD')
    check(has(problems(r({ target = 'TARGET', cond = { 'MB_AVAILABLE' }, action = { 'burstcap', 3 } })), 'updated map server'), '... and burstcap')
    check(has(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 40 }, action = { 'family', 'CURE' }, wake = true })), 'updated map server'), '... and wake')
    check(problems(r({ target = 'PARTY', conds = { { 'HPP_LT', 50 }, { 'MPP_GTE', 10 }, { 'NOT_STATUS', 'SLEEP_I' } }, action = { 'family', 'CURE' } })) == '',
        'three conditions about the target need no new engine (the engine already ANDs any number)')
    engineOn()

    -- the shape: cond / cond2 when it fits, conds when it must
    local rule = R.setConds({ id = 'r1', target = 'PARTY', action = { 'family', 'CURE' } }, { { 'HPP_LT', 50 }, { 'MPP_GTE', 10 } })
    check(rule.cond[1] == 'HPP_LT' and rule.cond2[1] == 'MPP_GTE' and rule.conds == nil, 'two conditions about the target are written as cond / cond2')
    rule = R.setConds({ id = 'r1', target = 'TARGET', action = { 'burst' } }, { { 'MB_AVAILABLE' }, { 'MPP_GTE', 30, of = 'SELF' } })
    check(rule.cond == nil and #rule.conds == 2 and rule.conds[2].of == 'SELF', 'a subject is written as conds')
    check(#R.condList({ cond = { 'HPP_LT', 5 }, cond2 = { 'ALWAYS' } }) == 2 and #R.condList({ conds = { { 'ALWAYS' } } }) == 1, 'condList reads both shapes')
    check(R.subjectId(ai.c.MPP_GTE, 'SELF') == 4 + 0x1000 and R.subjectId(ai.c.HPP_LT, nil) == 1, 'the engine id of a subject')
end

-- ================================================================= the rules the engine gets (squad.lua)
section('squad.lua: what the engine is given')
do
    -- (a stand-in mate: applyRules counts its Wake to act rules in a local var for the Squads menu)
    local lastMob
    local function build(rule)
        gambits = {}
        lastMob = { vars = {} }
        function lastMob:getLocalVar(k) return self.vars[k] or 0 end
        function lastMob:setLocalVar(k, v) self.vars[k] = v end
        builder.applyRules(lastMob, { rule }, false)
        return gambits[1]
    end

    local old = build({ on = true, target = 'PARTY', cond = { 'HPP_LT', 50 }, cond2 = { 'MPP_GTE', 10 }, action = { 'family', 'CURE' } })
    check(old and type(old.condition[1]) == 'table' and old.condition[1][1] == ai.c.HPP_LT and old.condition[2][1] == ai.c.MPP_GTE
        and #old.condition == 2, 'an old cond / cond2 rule: the same two conditions as before, about the target')
    local one = build({ on = true, target = 'PARTY', cond = { 'HPP_LT', 50 }, action = { 'family', 'CURE' } })
    check(one and one.condition[1] == ai.c.HPP_LT and one.condition[2] == 50, 'one condition: the single { id, arg } form, as before')

    local burst = build({ on = true, target = 'TARGET', conds = { { 'MB_AVAILABLE' }, { 'MPP_GTE', 30, of = 'SELF' } }, action = { 'burstcap', 5 } })
    check(burst and burst.condition[2][1] == ai.c.MPP_GTE + 0x1000 and burst.condition[2][2] == 30, 'Self: MP at least 30% -> MPP_GTE + 0x1000')
    check(burst and burst.action[1] == ai.r.MA and burst.action[2] == ai.s.MB_ELEMENT and burst.action[3] == 5, 'burstcap 5 -> MB_ELEMENT with argument 5')
    local plain = build({ on = true, target = 'TARGET', cond = { 'MB_AVAILABLE' }, action = { 'burst' } })
    check(plain and plain.action[3] == 0, 'a plain burst keeps argument 0 (no cap, as before)')

    local four = build({ on = true, target = 'PARTY', conds = { { 'HPP_LT', 50 }, { 'HPP_LT', 80, of = 'ENEMY' }, { 'MPP_GTE', 20, of = 'SELF' },
        { 'NOT_STATUS', 'SLEEP_I' } }, action = { 'family', 'CURE' } })
    check(four and #four.condition == 4 and four.condition[2][1] == ai.c.HPP_LT + 0x2000 and four.condition[4][1] == ai.c.NOT_STATUS,
        'four conditions, each on its subject, all given to the engine')

    local wake = build({ on = true, target = 'PARTY_LOWEST_HPP', cond = { 'HPP_LT', 40 }, action = { 'family', 'CURE' }, wake = true })
    check(wake and #wake.condition == 2 and wake.condition[2][1] == ai.c.WAKE, 'Wake to act adds the WAKE marker')
    check(lastMob.vars.SQUAD_WAKE_RULES == 1, 'and counts it for the Squads menu (SQUAD_WAKE_RULES 1)')
    build({ on = true, target = 'PARTY', cond = { 'HPP_LT', 50 }, action = { 'family', 'CURE' } })
    check((lastMob.vars.SQUAD_WAKE_RULES or 0) == 0, 'a rule without Wake to act is not counted')

    local add = build({ on = true, target = 'ENEMY_ADD', cond = { 'ALWAYS' }, action = { 'family', 'SLEEP' } })
    check(add and add.target == ai.t.ENEMY_ADD, 'ENEMY_ADD reaches the engine as target 15')

    engineOff()
    check(build({ on = true, target = 'TARGET', conds = { { 'MB_AVAILABLE' }, { 'MPP_GTE', 30, of = 'SELF' } }, action = { 'burst' } }) == nil,
        'an older xi_map: a rule with a subject is left out (it never runs without its condition)')
    check(build({ on = true, target = 'TARGET', cond = { 'MB_AVAILABLE' }, action = { 'burstcap', 3 } }) == nil, '... and a tier cap')
    local w2 = build({ on = true, target = 'PARTY', cond = { 'HPP_LT', 40 }, action = { 'family', 'CURE' }, wake = true })
    check(w2 and w2.condition[1] == ai.c.HPP_LT, '... a wake rule runs as a plain rule there (no marker an older engine would read as false)')
    engineOn()

    -- the corrected RDM default: the burst's MP check reads the Red Mage's MP
    local src = readAll(LUA_DIR .. '/squad.lua')
    -- (the sweep, 2026-12-07) the built-in lists are gone: the rule is a row of the Stock Red Mage
    src = readAll(LUA_DIR .. '/squad_default_sets.lua')
    local rdm = src:match('RDM = {(.-)\n        THF = {') or ''
    check(rdm:find("conds = { { 'MPP_GTE', 30, of = 'SELF' }, { 'MB_AVAILABLE' } }, action = { 'burst' }", 1, true),
        'the default RDM burst checks Self MP 30% (with the new engine; the old rule otherwise)')
    check(not rdm:find("family('DISTRACT')", 1, true), 'B7: the default RDM rules no longer ask for Distract')
end

-- ================================================================= the wire (gambits_squad.lua v12)
section('!gsq v12: the long rule form, catm "jmfs", caps')
do
    check(F(run('hello 1')[1])[4] == '12', 'hello: version 12')
    local short = G.encodeRule({ id = 'r1', on = true, target = 'PARTY', cond = { 'HPP_LT', 50 }, cond2 = { 'MPP_GTE', 10 }, action = { 'family', 'CURE' } }, 1)
    check(short == '1,PARTY,HPP_LT,50,MPP_GTE,10,f,CURE,', 'a rule without new options is written exactly as before: ' .. tostring(short))

    local long = { id = 'r1', on = true, target = 'TARGET', conds = { { 'MB_AVAILABLE' }, { 'MPP_GTE', 30, of = 'SELF' }, { 'HPP_LT', 80, of = 'ENEMY' } },
                   action = { 'burstcap', 5 }, wake = true }
    local wire = G.encodeRule(long, 1)
    check(wire == '1,TARGET,MB_AVAILABLE,,MPP_GTE.S,30,c,5,,,,HPP_LT.E,80,,,w', 'the long form, 16 fields: ' .. tostring(wire))
    local back = wire and G.decodeRule(wire, 1)
    check(back and back.conds and #back.conds == 3 and back.conds[2].of == 'SELF' and back.conds[3].of == 'ENEMY' and back.conds[3][2] == 80
        and back.action[1] == 'burstcap' and back.action[2] == 5 and back.wake == true and problems(back) == '',
        'and back: three conditions, their subjects, the cap and Wake to act, valid')
    check(G.encodeRule(back, 1) == wire, 'encode(decode(x)) == x')
    local plainBack = G.decodeRule('1,PARTY,HPP_LT,50,MPP_GTE,10,f,CURE,,,,,,,,', 1)
    check(plainBack and plainBack.cond and plainBack.conds == nil, '16 fields with nothing new: back to cond / cond2')

    local function refused(text, part, label)
        local r, why = G.decodeRule(text, 1)
        check(r == nil and has(why, part), label .. ': ' .. tostring(why))
    end
    refused('1,PARTY,HPP_LT,50,,,f,CURE,,,,MPP_GTE', 'fields', '12 fields are refused')
    refused('1,PARTY,HPP_LT,50,,,f,CURE,,,,,,,,x', 'unknown flags', 'unknown flags are refused')
    refused('1,PARTY,HPP_LT,50,,,f,CURE,,,,MPP_GTE,10,,,', 'in order', 'a third condition after an empty second is refused')
    refused('1,PARTY,HPP_LT,50,,,f,CURE,,,,,10,,,', 'without a condition', 'a value without a condition is refused')
    refused('1,TARGET,MB_AVAILABLE,,,,c,X,', 'number', 'a burst cap that is not a number is refused')
    local sneaky = G.decodeRule('1,TARGET,MPP_GTE.S,30,,,n,,', 1)
    check(sneaky ~= nil and has(problems(sneaky), 'NAME'), 'a subject in the short form is not read as one: the check refuses the name')

    local function cEntries(lines)
        local out = {}
        for _, l in ipairs(lines) do
            local ff = F(l)
            if ff[3] == 'cat' and (ff[5] == 'c' or ff[5] == 't') then for e in (ff[6] .. ','):gmatch('([^,]+),') do out[e] = true end end
        end
        return out
    end
    local s, f = cEntries(run('catm 2 1 jmfs')), cEntries(run('catm 3 1 jmf'))
    check(s['ERASABLE:n'] and s['ENEMY_ADD'], 'catm "jmfs" offers ERASABLE and ENEMY_ADD')
    check(not f['ERASABLE:n'] and not f['ENEMY_ADD'], 'catm "jmf" (an older editor) does not')
    check(has(G.caps(), 'subj'), 'caps say subj')
    engineOff()
    local off = cEntries(run('catm 4 1 jmfs'))
    check(not off['ERASABLE:n'] and not off['ENEMY_ADD'] and not has(G.caps(), 'subj'), 'an older xi_map: neither offered, no subj')
    engineOn()
end

-- ================================================================= the editor
section('editor: four conditions with subjects, the tier cap, wake, examples')
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
local clock = 100
M.init({ now = function() return clock end, queue_command = function() end })
local S = M._S
local function catalogFor(flags)
    local lines = run('catm 30 1' .. (flags and (' ' .. flags) or ''))
    local items, endF = {}, nil
    for _, l in ipairs(lines) do local ff = F(string.sub(l, 1, 150)); if ff[3] == 'end' then endF = ff else items[#items + 1] = ff end end
    return M.parse_catalog(items, endF)
end
do
    S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true, subj = true } }
    local cat = catalogFor('jmfs')
    check(cat ~= nil and cat.conds.ERASABLE ~= nil, 'the v12 catalog parses (ERASABLE)')
    check(M.f22_ready(), 'the editor sees the server can run the long form')
    -- (0.4.30, 2026-12-10, DEV r96: "an entry of the list was cut or changed (RESISTS_TO:k)") the damage-type conditions
    -- (kind k) come in the catalog of a 2026-12-10 map server, and the editor reads them
    SquadHealerEngine, SquadSuggest1210Engine = function() return 1 end, function() return 1 end
    local catK, whyK = catalogFor('jmfsoh')
    check(catK ~= nil and catK.conds.WEAK_TO ~= nil and catK.conds.RESISTS_TO ~= nil and catK.conds.UNDER_TWO_HOUR ~= nil,
        'the catalog with WEAK_TO:k / RESISTS_TO:k / UNDER_TWO_HOUR parses: ' .. tostring(whyK))
    -- (0.4.30, the owner 2026-12-10) "2-hour ability: is under" + a second box: Any, or one 2-hour
    check(catK ~= nil and catK.conds.UNDER_TWO_HOUR ~= nil and catK.conds.UNDER_TWO_HOUR.kind == 'k', 'UNDER_TWO_HOUR comes with kind k (a 2-hour name)')
    check(M.count_problem('k', 'CHAINSPELL', 'UNDER_TWO_HOUR') == nil and M.count_problem('k', 'ANY', 'UNDER_TWO_HOUR') == nil
        and M.count_problem('k', nil, 'UNDER_TWO_HOUR') == nil, 'UNDER_TWO_HOUR takes Chainspell, Any, or nothing (= any)')
    check(M.count_problem('k', 'SLASHING', 'UNDER_TWO_HOUR') ~= nil and M.count_problem('k', 'CHAINSPELL', 'WEAK_TO') ~= nil,
        'a damage type is no 2-hour, and a 2-hour no damage type')
    check(M.cond_text('UNDER_TWO_HOUR', 'CHAINSPELL', catK) == 'Under Chainspell' and M.cond_text('UNDER_TWO_HOUR', 'ANY', catK) == 'Under Any 2-hour',
        'the rule reads "Under Chainspell" / "Under Any 2-hour": ' .. tostring(M.cond_text('UNDER_TWO_HOUR', 'CHAINSPELL', catK)))
    local r2 = { on = true, target = 'TARGET' }
    M.set_condition(r2, 1, 'UNDER_TWO_HOUR', catK)
    check(r2.arg == 'ANY', 'choosing "2-hour ability" starts with Any: ' .. tostring(r2.arg))
    local wire2 = M.encode_rule({ on = true, target = 'TARGET', cond = 'UNDER_TWO_HOUR', arg = 'CHAINSPELL', kind = 'family', name = 'STUN' })
    local srv2 = G.decodeRule(wire2, 1)
    check(srv2 and problems(srv2) == '', 'the server reads "Its enemy: under Chainspell -> Stun" and finds it valid: ' .. tostring(wire2))
    SquadHealerEngine, SquadSuggest1210Engine = nil, nil

    local row = { on = true, target = 'TARGET', cond = 'MB_AVAILABLE', cond2 = 'MPP_GTE', arg2 = '30', of2 = 'SELF',
                  cond3 = 'HPP_LT', arg3 = '80', of3 = 'ENEMY', kind = 'burstcap', name = '5', wake = true }
    local wire = M.encode_rule(row)
    check(wire == '1,TARGET,MB_AVAILABLE,,MPP_GTE.S,30,c,5,,,,HPP_LT.E,80,,,w', 'the editor writes the same 16 fields as the server: ' .. wire)
    local srvRule = G.decodeRule(wire, 1)
    check(srvRule and problems(srvRule) == '', 'the server reads it and finds it valid')
    local back = M.decode_rule(G.encodeRule(srvRule, 1))
    check(back and back.of2 == 'SELF' and back.of3 == 'ENEMY' and back.cond3 == 'HPP_LT' and back.arg3 == '80' and back.wake == true
        and back.kind == 'burstcap' and back.name == '5', 'and the editor reads the server\'s answer back as it was')
    check(M.check_draft({ name = 'X', job = 'RDM', rules = { row } }, cat) == nil, 'the editor\'s check: valid')
    local plain = { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE' }
    check(M.encode_rule(plain) == '1,PARTY,HPP_LT,50,,,f,CURE,', 'a plain row is written as before')
    check(not M.needs_long(plain) and M.needs_long(row), 'needs_long: only rows with new options')

    S.server = { version = 11, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true } }
    check(has(M.check_draft({ name = 'X', job = 'RDM', rules = { row } }, cat), 'server update'),
        'an older server: such a row is refused by the editor\'s check (never sent half)')
    check(M.check_draft({ name = 'X', job = 'RDM', rules = { plain } }, cat) == nil, '... a plain row is still fine')
    S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true, subj = true } }

    -- slots: clearing one moves the later ones up
    local four = { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', cond2 = 'MPP_GTE', arg2 = '10', of2 = 'SELF',
                   cond3 = 'HPP_LT', arg3 = '80', of3 = 'ENEMY', cond4 = 'NOT_STATUS', arg4 = 'SLEEP_I', kind = 'family', name = 'CURE' }
    M.set_condition(four, 2, nil, cat)
    check(four.cond2 == 'HPP_LT' and four.of2 == 'ENEMY' and four.cond3 == 'NOT_STATUS' and four.cond4 == nil and four.of4 == nil,
        'removing condition 2: 3 and 4 move up, nothing is left behind')
    check(#M.cond_pairs(four) == 3, 'three conditions now')
    check(has(M.rule_summary(four, cat), 'its enemy: '), 'the summary says whose condition it is: ' .. M.rule_summary(four, cat))
    check(has(M.rule_short(row, cat), 'Self MP') and has(M.action_text(row), 'at most V'), 'the short line: ' .. M.rule_short(row, cat))

    local keys = {}
    for _, subj in ipairs(M.subjects_for(2, 'PARTY', cat, true, 'SELF')) do keys[subj.key] = true end
    check(keys.MP and not keys.PCOUNT and not keys.PTTANK, 'Self: MP is offered, a count or the party tank is not (they read nobody)')
    keys = {}
    for _, subj in ipairs(M.subjects_for(2, 'PARTY', cat, true, 'ENEMY')) do keys[subj.key] = true end
    check(keys.ENEMY and keys.SKILLCHAIN, 'Its enemy: the enemy-only conditions are offered with any target')

    local exKeys = {}
    for _, ex in ipairs(M.examples_for(cat)) do exKeys[ex.key] = true end
    check(exKeys.acid and exKeys.erase and exKeys.burst and exKeys.sleep and exKeys.lullaby and exKeys.wake, 'every example is offered here')
    local d = { name = 'X', job = 'RDM', rules = { plain } }
    local at = M.add_example(d, 1, 'burst')
    check(at == 2 and #d.rules == 3 and d.rules[2].kind == 'burstcap' and d.rules[2].name == '5' and d.rules[2].of2 == 'SELF'
        and d.rules[3].name == '2' and d.dirty, 'the burst example adds its two rules after the selected one (high cap first)')
    check(M.check_draft(d, cat) == nil, 'and they pass the check')
    at = M.add_example(d, 3, 'acid')
    check(d.rules[4].kind == 'ranged' and d.rules[4].cond == 'NOT_STATUS' and d.rules[4].arg == 'DEFENSE_DOWN', 'Acid Bolts: ranged while Defense Down is missing')
    check(M.check_draft(d, cat) == nil, 'the Acid Bolts example is valid')
    local wakeEx = { name = 'X', job = 'WHM', rules = {} }
    M.add_example(wakeEx, nil, 'wake')
    check(wakeEx.rules[1].wake == true and M.check_draft(wakeEx, cat) == nil, 'the wake example is valid')

    local oldCat = catalogFor('jmf')
    exKeys = {}
    S.server = { version = 11, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true } }
    for _, ex in ipairs(M.examples_for(oldCat)) do exKeys[ex.key] = true end
    check(exKeys.acid and not exKeys.erase and not exKeys.burst and not exKeys.sleep and not exKeys.wake,
        'an older server: only the example it can run (Acid Bolts)')
    S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true, subj = true } }
end

-- ================================================================= share codes
section('share codes: format 1 unchanged, format 2 for the new options')
do
    local C = dofile(ADDON_DIR .. '/share_code.lua')
    local plainSet = { job = 'WHM', name = 'Plain', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', cond2 = 'MPP_GTE', arg2 = '10',
        kind = 'family', name = 'CURE' } } }
    local code = C.encode(plainSet)
    check(code and code:sub(1, 3) == 'GS1', 'a set without new options is still a format 1 code: ' .. tostring(code and code:sub(1, 8)))
    if OLD_ADDON then
        local OldC = dofile(OLD_ADDON .. '/share_code.lua')
        check(OldC.encode(plainSet) == code, 'the older Gambits writes the same format 1 code, byte for byte')
        local d = OldC.decode(code)
        check(d and d.rules[1].cond2 == 'MPP_GTE', 'and reads the new one\'s format 1 code')
    end

    local newSet = { job = 'RDM', name = 'Burst', rules = {
        { on = true, target = 'TARGET', cond = 'MB_AVAILABLE', cond2 = 'MPP_GTE', arg2 = '50', of2 = 'SELF', kind = 'burstcap', name = '5' },
        { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', cond2 = 'HPP_LT', arg2 = '80', of2 = 'ENEMY', cond3 = 'MPP_GTE', arg3 = '20',
          of3 = 'SELF', cond4 = 'NOT_STATUS', arg4 = 'SLEEP_I', kind = 'family', name = 'CURE', wake = true },
        { on = true, target = 'ENEMY_ADD', cond = 'ALWAYS', kind = 'family', name = 'SLEEP' } } }
    local code2, why = C.encode(newSet)
    check(code2 and code2:sub(1, 3) == 'GS2', 'new options: a format 2 code ' .. tostring(why or ''))
    local back = code2 and C.decode(code2)
    local r1, r2, r3 = back and back.rules[1], back and back.rules[2], back and back.rules[3]
    check(r1 and r1.kind == 'burstcap' and r1.name == '5' and r1.of2 == 'SELF', 'round trip: the burst cap and Self MP')
    check(r2 and r2.of2 == 'ENEMY' and r2.cond3 == 'MPP_GTE' and r2.of3 == 'SELF' and r2.cond4 == 'NOT_STATUS' and r2.arg4 == 'SLEEP_I' and r2.wake == true
        and r2.of1 == nil, 'round trip: four conditions with their subjects and Wake to act')
    check(r3 and r3.target == 'ENEMY_ADD', 'round trip: ENEMY_ADD')
    if OLD_ADDON then
        local OldC = dofile(OLD_ADDON .. '/share_code.lua')
        local d, owhy = OldC.decode(code2)
        check(d == nil and has(owhy, 'newer Gambits'), 'an older Gambits refuses the format 2 code with "update Gambits": ' .. tostring(owhy))
    end
end

-- ================================================================= (0.4.17, 2026-12-05) Also out of combat (ooc)
section('Also out of combat: Rule Set check, engine marker, wire flag "o", editor, share code format 4')
do
    local function r(t) t.id, t.on = t.id or 'r1', true; return t end
    check(ai.c.ALSO_OUT_OF_COMBAT == 73, 'gambits.lua: ALSO_OUT_OF_COMBAT = 73')
    local src = readAll(LUA_DIR .. '/squad_rulesets.lua')
    check(src:find('set ooc = true on the rule instead', 1, true) ~= nil, 'the bare condition is refused in a Rule Set (it is a rule flag)')

    SquadAlsoOocEngine = nil
    check(not R.alsoOocReady(), 'an older xi_map: not ready')
    check(not has(G.capsMore(), 'ooc1'), '... and no ooc1 cap for the editor')
    SquadAlsoOocEngine = function() return 1 end
    check(R.alsoOocReady(), 'the new xi_map: ready')
    check(has(G.capsMore(), 'ooc1'), '... the editor gets the ooc1 cap')

    local rule = { id = 'r1', on = true, target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'family', 'CURE' }, ooc = true }
    local wire = G.encodeRule(rule, 1)
    check(wire and wire:sub(-2) == ',o', 'the wire: FLAGS "o" in field 16: ' .. tostring(wire))
    local back = wire and G.decodeRule(wire, 1)
    check(back and back.ooc == true and back.wake == nil, 'and back: ooc, no wake')
    check(back and G.encodeRule(back, 1) == wire, 'encode(decode(x)) == x')
    local both = G.decodeRule('1,PARTY,HPP_LT,40,,,f,CURE,,,,,,,,wo', 1)
    check(both and both.wake == true and both.ooc == true, '"wo": Wake to act and Also out of combat together')
    check(G.decodeRule('1,PARTY,HPP_LT,40,,,f,CURE,,,,,,,,x', 1) == nil, 'an unknown flag is refused')
    local plain = G.encodeRule({ id = 'r1', on = true, target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'family', 'CURE' } }, 1)
    check(plain == '1,PARTY,HPP_LT,75,,,f,CURE,', 'a rule without ooc keeps the short form: ' .. tostring(plain))

    check(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'family', 'CURE' }, ooc = true })) == '', 'ooc = true is valid')
    check(has(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'family', 'CURE' }, ooc = 'yes' })), 'true or false'),
        'ooc must be a boolean')
    SquadAlsoOocEngine = nil
    check(has(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'family', 'CURE' }, ooc = true })), 'updated map server'),
        'an older xi_map: the check says it needs the new map server')
    SquadAlsoOocEngine = function() return 1 end

    local sq = readAll(LUA_DIR .. '/squad.lua')
    check(sq:find('parts[#parts + 1] = { ai.c.ALSO_OUT_OF_COMBAT, 0 }', 1, true) ~= nil and sq:find('Rs.alsoOocReady()', 1, true) ~= nil,
        'squad.lua adds the ALSO_OUT_OF_COMBAT marker only with the new xi_map')
    local gc = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_container.cpp')
    check(gc and gc:find('case G_CONDITION::ALSO_OUT_OF_COMBAT:', 1, true) ~= nil and gc:find('base == static_cast<uint16_t>(G_CONDITION::ALSO_OUT_OF_COMBAT)', 1, true) ~= nil,
        'C++: the marker condition and the out-of-combat pass know it')
    local cpp = readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp')
    check(cpp and cpp:find('::lua.set_function("SquadAlsoOocEngine"', 1, true) ~= nil, 'xi_map registers SquadAlsoOocEngine')

    -- the editor
    local E = dofile(ADDON_DIR .. '/squad_editor.lua')
    local row = { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '75', kind = 'family', name = 'CURE', ooc = true }
    check(E.needs_long(row), 'the editor: ooc needs the long form')
    local ew = E.encode_rule(row)
    check(ew == wire, 'the editor writes what the server writes: ' .. tostring(ew))
    local eb = E.decode_rule('1,PARTY,HPP_LT,40,,,f,CURE,,,,,,,,wo')
    check(eb and eb.wake == true and eb.ooc == true, 'the editor reads "wo"')
    local edsrc = readAll(ADDON_DIR .. '/squad_editor.lua')
    check(edsrc:find('Also out of combat##gsq-ooc', 1, true) and edsrc:find("M.cap('ooc1') or r.ooc", 1, true), 'the checkbox, shown with the ooc1 cap')

    -- share code format 4
    local C = dofile(ADDON_DIR .. '/share_code.lua')
    local set = { job = 'WHM', name = 'Regen', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '75', kind = 'family', name = 'CURE', ooc = true } } }
    local code, why = C.encode(set)
    check(code and code:sub(1, 3) == 'GS4', 'a set with ooc: a format 4 code ' .. tostring(why or (code and code:sub(1, 8))))
    local d = code and C.decode(code)
    check(d and d.rules[1].ooc == true and d.rules[1].cond == 'HPP_LT', 'round trip keeps Also out of combat')
    local p = C.encode({ job = 'WHM', name = 'Plain', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE' } } })
    check(p and p:sub(1, 3) == 'GS1', 'a set without it stays format 1')
    if OLD_ADDON and code then
        local OldC = dofile(OLD_ADDON .. '/share_code.lua')
        local od, owhy = OldC.decode(code)
        check(od == nil and has(owhy, 'newer Gambits'), 'an older Gambits refuses the format 4 code: ' .. tostring(owhy))
    end
end

-- ================================================================= (0.4.25, 2026-12-08, owner S5) Refresh early (early)
section('Refresh early: Rule Set check, engine marker, wire flag "e", editor, share code format 5')
do
    local function r(t) t.id, t.on = t.id or 'r1', true; return t end
    check(ai.c.REFRESH_EARLY == 82, 'gambits.lua: REFRESH_EARLY = 82')
    local src = readAll(LUA_DIR .. '/squad_rulesets.lua')
    check(src:find('set early = true on the rule instead', 1, true) ~= nil, 'the bare condition is refused in a Rule Set (it is a rule flag)')

    SquadRefreshEarlyEngine = nil
    check(not R.earlyReady(), 'an older xi_map: not ready')
    check(not has(G.capsMore(), 'early1'), '... and no early1 cap for the editor')
    check(has(problems(r({ target = 'PARTY', cond = { 'NOT_STATUS', 'PROTECT' }, action = { 'family', 'PROTECTRA' }, early = true })), 'updated map server'),
        'an older xi_map: the check says it needs the new map server')
    SquadRefreshEarlyEngine = function() return 1 end
    check(R.earlyReady(), 'the new xi_map: ready')
    check(has(G.capsMore(), 'early1'), '... the editor gets the early1 cap')

    local rule = { id = 'r1', on = true, target = 'PARTY', cond = { 'NOT_STATUS', 'PROTECT' }, action = { 'family', 'PROTECTRA' }, early = true }
    check(problems(r({ target = 'PARTY', cond = { 'NOT_STATUS', 'PROTECT' }, action = { 'family', 'PROTECTRA' }, early = true })) == '',
        'early = true on a spell family rule is valid: ' .. problems(rule))
    check(has(problems(r({ target = 'PARTY', cond = { 'NOT_STATUS', 'PROTECT' }, action = { 'family', 'PROTECTRA' }, early = 1 })), 'true or false'),
        'early must be a boolean')
    check(has(problems(r({ target = 'SELF', cond = { 'NOT_STATUS', 'BERSERK' }, action = { 'ja', 'BERSERK' }, early = true })), 'casts a spell'),
        'early on a job ability rule is refused')

    local wire = G.encodeRule(rule, 1)
    check(wire and wire:sub(-2) == ',e', 'the wire: FLAGS "e" in field 16: ' .. tostring(wire))
    local back = wire and G.decodeRule(wire, 1)
    check(back and back.early == true and back.ooc == nil and back.wake == nil, 'and back: early alone')
    check(back and G.encodeRule(back, 1) == wire, 'encode(decode(x)) == x')
    local all = G.decodeRule('1,PARTY,NOT_STATUS,PROTECT,,,f,PROTECTRA,,,,,,,,woe', 1)
    check(all and all.wake == true and all.ooc == true and all.early == true, '"woe": all three flags together')
    check(G.decodeRule('1,PARTY,NOT_STATUS,PROTECT,,,f,PROTECTRA,,,,,,,,ew', 1) == nil, 'flags out of order are refused')
    check(G.decodeRule('1,PARTY,NOT_STATUS,PROTECT,,,f,PROTECTRA,,,,,,,,ee', 1) == nil, 'a flag twice is refused')

    local sq = readAll(LUA_DIR .. '/squad.lua')
    check(sq:find('parts[#parts + 1] = { ai.c.REFRESH_EARLY, 0 }', 1, true) ~= nil and sq:find('Rs.earlyReady()', 1, true) ~= nil,
        'squad.lua adds the REFRESH_EARLY marker only with the new xi_map')
    local gc = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_container.cpp')
    check(gc and gc:find('case G_CONDITION::REFRESH_EARLY:', 1, true) ~= nil and gc:find('StatusRunsOutWithin(triggerTarget', 1, true) ~= nil
        and gc:find('CGambitsContainer::RefreshEarlyWindow', 1, true) ~= nil, 'C++: the marker, the window and the "runs out within" test')
    local cpp = readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp')
    check(cpp and cpp:find('"SquadRefreshEarlyEngine"', 1, true) ~= nil, 'xi_map registers SquadRefreshEarlyEngine')

    -- the editor
    local E = dofile(ADDON_DIR .. '/squad_editor.lua')
    local row = { on = true, target = 'PARTY', cond = 'NOT_STATUS', arg = 'PROTECT', kind = 'family', name = 'PROTECTRA', early = true }
    check(E.needs_long(row), 'the editor: early needs the long form')
    local ew = E.encode_rule(row)
    check(ew == wire, 'the editor writes what the server writes: ' .. tostring(ew))
    local eb = E.decode_rule('1,PARTY,NOT_STATUS,PROTECT,,,f,PROTECTRA,,,,,,,,woe')
    check(eb and eb.wake == true and eb.ooc == true and eb.early == true, 'the editor reads "woe"')
    check(E.decode_rule('1,PARTY,NOT_STATUS,PROTECT,,,f,PROTECTRA,,,,,,,,x') == nil, 'the editor refuses an unknown flag')
    local edsrc = readAll(ADDON_DIR .. '/squad_editor.lua')
    check(edsrc:find('Refresh early##gsq-early', 1, true) and edsrc:find("M.cap('early1') or r.early", 1, true), 'the checkbox, shown with the early1 cap')

    -- share code format 5
    local C = dofile(ADDON_DIR .. '/share_code.lua')
    local set = { job = 'WHM', name = 'Buffs', rules = {
        { on = true, target = 'PARTY', cond = 'NOT_STATUS', arg = 'PROTECT', kind = 'family', name = 'PROTECTRA', early = true },
        { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '75', kind = 'family', name = 'CURE', ooc = true } } }
    local code, why = C.encode(set)
    check(code and code:sub(1, 3) == 'GS5', 'a set with early: a format 5 code ' .. tostring(why or (code and code:sub(1, 8))))
    local d = code and C.decode(code)
    check(d and d.rules[1].early == true and d.rules[1].ooc == nil and d.rules[2].ooc == true and d.rules[2].early == nil,
        'round trip keeps Refresh early and Also out of combat, each on its rule')
    local o = C.encode({ job = 'WHM', name = 'Ooc', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '75', kind = 'family', name = 'CURE', ooc = true } } })
    check(o and o:sub(1, 3) == 'GS4', 'a set with only Also out of combat stays format 4')
    if OLD_ADDON and code then
        local OldC = dofile(OLD_ADDON .. '/share_code.lua')
        local od, owhy = OldC.decode(code)
        check(od == nil and has(owhy, 'newer Gambits'), 'an older Gambits refuses the format 5 code: ' .. tostring(owhy))
    end
end

-- ================================================================= (2026-12-08, owner S1 / S3, Discord Jaymz) source checks
section('Fight radius, own colours per window, a character\'s weapon skills in the editor (source checks)')
do
    local sq = readAll(LUA_DIR .. '/squad.lua')
    check(sq:find("elseif what == 'fight' then", 1, true) ~= nil and sq:find("player:setCharVar('SQUAD_CAMP_FIGHT', math.floor(n))", 1, true) ~= nil,
        'squad.lua: !squad camp fight sets SQUAD_CAMP_FIGHT')
    check(sq:find("string.format('squadpanel:campfight|%d'", 1, true) ~= nil and sq:find("rawget(_G, 'SquadCampFightEngine')", 1, true) ~= nil,
        'squad.lua: the campfight line, only with the new xi_map')
    local tc = readAll(SERVER_ROOT .. '/src/map/ai/controllers/trust_controller.cpp')
    local uses = 0
    for _ in tc:gmatch('campFightRadius%(PMaster%)') do uses = uses + 1 end
    check(uses >= 6 and tc:find('"SQUAD_CAMP_FIGHT"', 1, true) ~= nil, 'C++: the camp reads the player\'s own radius everywhere (' .. uses .. ' uses)')
    local body = tc:sub((tc:find('auto campFocus', 1, true)))
    check(body:find('[^%w_]CampFightRadius[^%w_]') == nil, 'C++: no use of the fixed radius is left below campFightRadius')
    local cpp = readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp')
    check(cpp:find('"SquadCampFightEngine"', 1, true) ~= nil, 'xi_map registers SquadCampFightEngine')
    check(cpp:find('charutils::hasWeaponSkill(PChar, id) && charutils::canUseWeaponSkill(PChar, id)', 1, true) ~= nil,
        'GetSquadWeaponSkillIds answers for a character (Jaymz)')

    local menu = readAll(ADDON_DIR .. '/../servermenu/servermenu.lua')
    check(menu:find("payload:match('^campfight|(%d+)$')", 1, true) ~= nil and menu:find("campCommand('camp fight ' .. pickF)", 1, true) ~= nil,
        'Squads menu: reads campfight and sends !squad camp fight')
    check(menu:find("own_colors = 'false'", 1, true) ~= nil and menu:find('This window only##smowntheme', 1, true) ~= nil
        and menu:find('(not X.ownTheme() and shared) or own', 1, true) ~= nil, 'Squads menu: This window only')
    local gl = readAll(ADDON_DIR .. '/Gambits.lua')
    check(gl:find('(not G.settings.own_theme and shared) or G.settings.theme', 1, true) ~= nil
        and gl:find('if not G.settings.own_theme and G.follow and G.follow:pick(name, make_dir) then', 1, true) ~= nil,
        'Gambits: its own theme wins while This window only is ticked, and a pick is not shared then')
    local ui1, ui2, ui3 = readAll(ADDON_DIR .. '/xifo_ui.lua'), readAll(ADDON_DIR .. '/../servermenu/xifo_ui.lua'), readAll(ADDON_DIR .. '/../XITrove/xifo_ui.lua')
    check(ui1 == ui2 and ui1 == ui3, 'xifo_ui.lua is untouched: the three copies are still identical')
end

-- ================================================================= (2026-12-08) SA + TA together, the Summoner's rest, Party roles on top
section('Sneak Attack + Trick Attack before one weapon skill; a pact is finished before a rest; Party roles above the panels (source checks)')
do
    local sata = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_sata.h')
    check(sata:find('inline auto MayStack(', 1, true) ~= nil and sata:find('inline auto AttackPauseOver(', 1, true) ~= nil
        and sata:find('constexpr uint32_t AttackPauseMs = 6500;', 1, true) ~= nil, 'gambits_sata.h: MayStack, AttackPauseOver and the pause limit')
    local gc = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_container.cpp')
    local at = gc:find('case sata::FollowUp::TryWeaponSkill:', 1, true)
    local stackAt = at and gc:find('if (TryStackSata(tick))', at, true)
    local wsAt = at and gc:find('RuleWeaponSkillNow(true)', at, true)
    check(stackAt ~= nil and wsAt ~= nil and stackAt < wsAt, 'the follow-up tries the other ability before the weapon skill')
    local pauses, resumes = 0, 0
    for _ in gc:gmatch('PauseAttacksForSata%(tick%);') do pauses = pauses + 1 end
    for _ in gc:gmatch('ResumeAttacksAfterSata%(tick%);') do resumes = resumes + 1 end
    check(pauses == 2, 'the swings are paused at both places a paired ability is used (' .. pauses .. ')')
    check(resumes == 3, 'and given back every tick when due, after the weapon skill and when the follow-up ends (' .. resumes .. ')')
    check(gc:find('PController->SetAutoAttackEnabled(m_sataPausedWas);', 1, true) ~= nil, 'what the Attack setting was comes back, not always "on"')
    check(gc:find('battleutils::IsSquadPositionFree(POwner), false, CloserOpening(target).has_value()', 1, true) ~= nil,
        'stacking only for a position-free mate and never for a skillchain close')
    local cpp = readAll(SERVER_ROOT .. '/modules/custom/cpp/squad.cpp')
    check(cpp:find('"SquadSataStackEngine"', 1, true) ~= nil, 'xi_map registers SquadSataStackEngine')

    local smn = readAll(LUA_DIR .. '/squad_summoner.lua')
    check(smn:find('function S.pactPending(mob)', 1, true) ~= nil
        and smn:find('return st.intent ~= nil and mob:getMP() >= S.pactCost(mob, st.intent.name)', 1, true) ~= nil,
        'squad_summoner.lua: pactPending (a sent pact, or one it can pay for)')
    local sq = readAll(LUA_DIR .. '/squad.lua')
    local pend = sq:find('pcall(xi.squad.summoner.pactPending, mob)', 1, true)
    local sit = pend and sq:find('pcall(xi.squad.summoner.onRest, mob)', pend, true)
    check(pend ~= nil and sit ~= nil and sit - pend < 700, 'squad.lua restTick: no rest is started while a pact is on its way')

    local ed = readAll(ADDON_DIR .. '/squad_editor.lua')
    local drawAt = ed:find('function M.draw()', 1, true)
    local rolesAt = drawAt and ed:find('roles_section()', drawAt, true)
    local leftAt = drawAt and ed:find("child('##gsq-left'", drawAt, true)
    check(rolesAt ~= nil and leftAt ~= nil and rolesAt < leftAt, 'the editor: Party roles are drawn above the two panels')
    local rp = ed:sub((ed:find('local function right_panel(mate)', 1, true)), drawAt)
    check(rp:find('\n        roles_section()', 1, true) == nil, '... and no longer under one mate\'s rules')
    -- (2026-12-08, the owner: step A) only a member with a closing weapon skill rule is a skillchain partner
    check(gc:find('auto CGambitsContainer::HasClosingWeaponSkillRule() const -> bool', 1, true) ~= nil
        and gc:find('ready = other.HasClosingWeaponSkillRule() && !other.tp_skills.empty();', 1, true) ~= nil
        and gc:find('ready = other.HasWeaponSkillRules() && !other.tp_skills.empty();', 1, true) == nil,
        'C++: a partner is a member whose weapon skill rules close (SC_AVAILABLE), not any member with a weapon skill rule')
    check(ed:find('whose own rules close (a weapon skill rule with "a skillchain is open")', 1, true) ~= nil, 'the editor\'s help says who a partner is')
    check(ed:find('the condition "Status: is missing" (e.g. Party: No Protect -> Protectra)', 1, true) ~= nil,
        'the Refresh early tooltip names the condition as the editor does')
end
-- ================================================================= (2026-12-08) the pre-ship audit: A1, A2, B1, P2-P4
section('Audit fixes: no built-in SA/TA with a set, !idle off keeps the Attack setting, !help, cached flags (source checks)')
do
    local sq = readAll(LUA_DIR .. '/squad.lua')
    local tickAt = sq:find('function squadThiefTick(mob)', 1, true)
    local oldAt = tickAt and sq:find('if lvl >= 15 and target ~= nil and target:isAlive() then', tickAt, true)
    local guardAt = tickAt and sq:find("if mob:getLocalVar('SQUAD_HAS_SET') == 1 then", tickAt, true)
    local notThief = tickAt and sq:find('if lvl == 0 then', tickAt, true)
    check(guardAt ~= nil and oldAt ~= nil and guardAt < oldAt, 'A1: with a set the built-in Sneak / Trick Attack branch is never reached')
    check(notThief ~= nil and notThief < guardAt, 'P3: a mate that is not a Thief leaves the tick at once')

    local stock = dofile(LUA_DIR .. '/squad_default_sets.lua')
    local withThf, without = {}, {}
    for job, set in pairs(type(stock.sets) == 'table' and stock.sets or stock) do
        if type(set) ~= 'table' or type(set.rules) ~= 'table' then set = { rules = {} } end
        local sa, ta, firstWs, saAt = false, false, nil, nil
        for i, rule in ipairs(set.rules or {}) do
            if rule.action[1] == 'ja' and rule.action[2] == 'SNEAK_ATTACK' then sa, saAt = true, i end
            if rule.action[1] == 'ja' and rule.action[2] == 'TRICK_ATTACK' then ta = true end
            if rule.action[1] == 'ws' and firstWs == nil then firstWs = i end
        end
        if sa then
            withThf[#withThf + 1] = job
            check(firstWs ~= nil and saAt < firstWs, job .. ': Sneak Attack stands before the weapon skill rows it is paired with')
            -- (the owner, 2026-12-08) Trick Attack only in the Stock Thief: a /THF gets Sneak Attack alone
            check(ta == (job == 'THF'), job .. ': Trick Attack ' .. (job == 'THF' and 'is in the Stock Thief' or 'is not a /THF row'))
        else
            without[#without + 1] = job
        end
    end
    table.sort(withThf); table.sort(without)
    check(table.concat(withThf, ' ') == 'BLU BST COR DRG DRK MNK NIN PLD PUP RDM SAM THF WAR',
        'A1: the Stock sets of the melee jobs hold the /THF rows: ' .. table.concat(withThf, ' '))
    check(table.concat(without, ' ') == 'BLM BRD RNG SMN WHM', 'the casting and ranged jobs do not: ' .. table.concat(without, ' '))

    local idle = readAll(LUA_DIR .. '/squad_idle.lua')
    check(idle:find("sw.autoAttack(player:getCharVar('SQUAD_AUTOATK_' .. e:getLocalVar('SQUAD_ID')), e:getMainJob())", 1, true) ~= nil
        and idle:find('pcall(function() e:setAutoAttackEnabled(true) end)', 1, true) == nil,
        'A2: !idle off puts back what the mate\'s Attack setting says, not always "on"')

    local help = readAll(SERVER_ROOT .. '/modules/custom/late/help_command.lua')
    check(help:find("'!squad ai  ", 1, true) == nil and help:find("'!squad role <slot>", 1, true) == nil
        and help:find("'!squad sw <slot>", 1, true) == nil and help:find("'!squad ws <slot>", 1, true) == nil,
        'B1: !help no longer lists !squad ai / role / mode / sw / ws')
    check(help:find('/gambits', 1, true) ~= nil and help:find('!squad autoattack', 1, true) ~= nil and help:find('!squad camp fight', 1, true) ~= nil,
        '... and names Gambits, !squad autoattack and !squad camp fight')

    local gc = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_container.cpp')
    local resets = 0
    for _ in gc:gmatch('m_wsRuleFlags = %-1;') do resets = resets + 1 end
    check(resets == 3 and gc:find('return (WsRuleFlags() & 1) != 0;', 1, true) ~= nil and gc:find('return (WsRuleFlags() & 2) != 0;', 1, true) ~= nil,
        'P2: the weapon skill rule flags are worked out once per change of the rule list (' .. resets .. ' resets)')
    local tc = readAll(SERVER_ROOT .. '/src/map/ai/controllers/trust_controller.cpp')
    check(tc:find('if (PMaster->id == lastMaster && now - lastAt < 400ms)', 1, true) ~= nil, 'P4: the Fight radius is read once per player and tick')
end
-- ================================================================= (0.4.28, 2026-12-09, Discord blitz) Cure to fit, Remove ailment, preferred weapon skills
section('Cure to fit and Remove ailment: Rule Set check, wire kinds h / a, caps, the editor; preferred weapon skills in the editor')
do
    local function r(t) t.id, t.on = t.id or 'r1', true; return t end
    check(ai.s.SQUAD_PICK == 21, 'gambits.lua: ai.s.SQUAD_PICK = 21')

    SquadSmartPickEngine = nil
    check(not R.smartReady() and not has(G.capsMore(), 'smart1'), 'an older xi_map: not ready, no smart1 cap')
    check(has(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'curefit' } })), 'updated map server'),
        'an older xi_map: Cure to fit says it needs the new map server')
    SquadSmartPickEngine = function() return 1 end
    check(R.smartReady() and has(G.capsMore(), 'smart1'), 'the new xi_map: ready, the editor gets smart1')

    check(problems(r({ target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'curefit' } })) == '', 'curefit is valid')
    check(problems(r({ target = 'PARTY', cond = { 'ALWAYS', 0 }, action = { 'cleanse', 31 } })) == '', 'cleanse with a mask is valid')
    check(has(problems(r({ target = 'PARTY', cond = { 'ALWAYS', 0 }, action = { 'cleanse', 0 } })), '1-511'), 'cleanse 0 is refused')
    check(has(problems(r({ target = 'PARTY', cond = { 'ALWAYS', 0 }, action = { 'cleanse', 512 } })), '1-511'), 'cleanse 512 is refused')
    check(has(problems(r({ target = 'PARTY', cond = { 'ALWAYS', 0 }, action = { 'cleanse', 'SILENCE' } })), '1-511'), 'cleanse with a name is refused')

    local cure = { id = 'r1', on = true, target = 'PARTY', cond = { 'HPP_LT', 75 }, action = { 'curefit' } }
    local wireC = G.encodeRule(cure, 1)
    check(wireC == '1,PARTY,HPP_LT,75,,,h,,', 'the wire: kind h, no name - ' .. tostring(wireC))
    local backC = wireC and G.decodeRule(wireC, 1)
    check(backC and backC.action[1] == 'curefit' and #backC.action == 1 and G.encodeRule(backC, 1) == wireC, 'and back')
    local clean = { id = 'r1', on = true, target = 'CASTER', cond = { 'ALWAYS', 0 }, action = { 'cleanse', 4 } }
    local wireA = G.encodeRule(clean, 1)
    check(wireA ~= nil and wireA:find(',a,4,', 1, true) ~= nil, 'the wire: kind a, the mask as the name - ' .. tostring(wireA))
    local backA = wireA and G.decodeRule(wireA, 1)
    check(backA and backA.action[1] == 'cleanse' and backA.action[2] == 4 and G.encodeRule(backA, 1) == wireA, 'and back, the mask a number')
    check(G.encodeRule({ id = 'r1', on = true, target = 'PARTY', cond = { 'ALWAYS', 0 }, action = { 'cleanse', 600 } }, 1) == nil,
        'a mask out of range cannot be put on the wire')

    -- the editor
    local E = dofile(ADDON_DIR .. '/squad_editor.lua')
    local rowC = { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '75', kind = 'curefit' }
    check(E.encode_rule(rowC) == wireC, 'the editor writes Cure to fit as the server does: ' .. tostring(E.encode_rule(rowC)))
    local rowA = { on = true, target = 'CASTER', cond = 'ALWAYS', kind = 'cleanse', name = '4' }
    -- (the editor leaves the value of "Always" empty where the server writes 0: the server must read the editor's line)
    local fromEditor = G.decodeRule(E.encode_rule(rowA) or '', 1)
    check(fromEditor and fromEditor.action[1] == 'cleanse' and fromEditor.action[2] == 4 and fromEditor.target == 'CASTER',
        'the server reads the editor\'s Remove ailment line: ' .. tostring(E.encode_rule(rowA)))
    local readA = wireA and E.decode_rule(wireA)
    check(readA and readA.kind == 'cleanse' and readA.name == '4', 'and reads it back')
    check(E.action_text(rowC) == 'Cure to fit', 'the row says "Cure to fit"')
    check(E.action_text(rowA) == 'Remove ailment: Silence', 'the row names the ticked ailment: ' .. E.action_text(rowA))
    check(E.ailment_text(255) == 'all ailments' and E.ailment_text(511) == 'all ailments, and Erase for the rest' and E.ailment_text(31) == 'dangerous ailments'
        and E.erase_text(32767) == 'anything it can remove' and E.erase_text(63) == 'the dangerous effects' and E.erase_text(129) == 'Slow, Dia'
        and E.action_text({ kind = 'erase', name = '3' }) == 'Erase: Slow, Bind' and E.KIND_CODE.erase == 'z' and E.CODE_KIND.z == 'erase'
        and E.CAP_KINDS.erase == 'smart2' and E.NAMED_KINDS.erase == true
        and E.ailment_text(65) == 'Petrification, Poison', 'All / Dangerous / the names')
    local sum = 0
    for _, a in ipairs(E.AILMENTS) do sum = sum + a[1] end
    check(#E.AILMENTS == 9 and sum == E.AILMENTS_ALL and E.AILMENTS_DANGEROUS == 31, 'the editor has the server\'s nine ailments and bits')
    local smart = dofile(LUA_DIR .. '/squad_smart.lua')
    local sameOrder = #E.AILMENTS == #smart.AILMENTS
    for i, a in ipairs(E.AILMENTS) do
        sameOrder = sameOrder and smart.AILMENTS[i] ~= nil and smart.AILMENTS[i].bit == a[1]
    end
    check(sameOrder, 'in the server\'s order (squad_smart.lua S.AILMENTS)')
    local fresh = { on = true, target = 'PARTY', cond = 'ALWAYS', kind = 'family', name = 'CURE' }
    E.set_action(fresh, 'cleanse')
    check(fresh.kind == 'cleanse' and fresh.name == '31', 'a new Remove ailment rule starts with the dangerous ones ticked')
    E.set_action(fresh, 'curefit')
    check(fresh.kind == 'curefit' and fresh.name == nil, 'Cure to fit has no name')
    check(E.KIND_LABELS.curefit == 'Cure to fit' and E.KIND_LABELS.cleanse == 'Remove ailment' and E.CAP_KINDS.curefit == 'smart1'
        and E.CAP_KINDS.cleanse == 'smart1' and E.KIND_HELP.curefit ~= nil and E.KIND_HELP.cleanse ~= nil, 'labels, help and the cap word')

    -- preferred weapon skills: the answer and the summary
    local d = E.parse_wp({ { 'GSQ', '7', 'wp', '2', 'SAM', '149:TACHI_GEKKO,148:TACHI_YUKIKAZE', '1', '1', '2' } })
    check(d and d.slot == 2 and d.job == 'SAM' and #d.ids == 2 and d.ids[1] == 149 and d.names[148] == 'TACHI_YUKIKAZE' and d.out and d.engine and d.used == 2,
        'the wp answer: two listed, both usable')
    check(E.wp_summary(d):find('Tachi Gekko > Tachi Yukikaze', 1, true) ~= nil, 'the summary lists them in order: ' .. E.wp_summary(d))
    local none = E.parse_wp({ { 'GSQ', '7', 'wp', '2', 'SAM', '-', '0', '1', '-' } })
    check(none and #none.ids == 0 and not none.out and none.used == nil and E.wp_summary(none):find('No preferred', 1, true) ~= nil, 'an empty list')
    local unusable = E.parse_wp({ { 'GSQ', '7', 'wp', '2', 'SAM', '149:TACHI_GEKKO', '1', '1', '0' } })
    check(unusable and E.wp_summary(unusable):find('none of them now', 1, true) ~= nil, 'listed but none usable now: the summary says it chooses among all')
    check(E.parse_wp({ { 'GSQ', '7', 'wp', '2', 'SAM', '149-TACHI', '1', '1', '0' } }) == nil, 'a damaged list is refused')
    check(E.parse_wp({ { 'GSQ', '7', 'wx', '2' } }) == nil, 'another answer is refused')
    local copy = E.wp_copy(d.ids)
    copy[1] = 1
    check(d.ids[1] == 149 and #copy == 2, 'wp_copy gives a list of its own')
    local edsrc = readAll(ADDON_DIR .. '/squad_editor.lua')
    check(edsrc:find("{ 'wps', tostring(slot), #parts > 0 and table.concat(parts, '.') or '-' }", 1, true) ~= nil
        and edsrc:find("if not M.cap('wspref1') or (M.not_mate(mate) and not M.cap('wspref2')) then", 1, true) ~= nil,
        'the editor saves with wps and shows the block with the wspref1 cap; for you and bots only with wspref2 (0.4.30)')

    -- the server side of the list: the request handlers
    local gs = readAll(LUA_DIR .. '/gambits_squad.lua')
    check(gs:find("text[i] = string.format('%d:%s', wsId, P.name(wsId))", 1, true) ~= nil, 'the wp answer carries id:NAME')
    local gl = readAll(ADDON_DIR .. '/Gambits.lua')
    check(gl:find("addon.version = '0.4.31'", 1, true) ~= nil, 'Gambits 0.4.31')
end
io.write(string.format('\npassed %d, failed %d\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
