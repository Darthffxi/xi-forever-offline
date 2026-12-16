-- Gambits 0.4.42, gear swaps for squads (server cap gearset1): the rule line's 17th field and the share code's format 10
-- ("A"). Stand-in tests, no game, no Ashita: share_code.lua by itself, and the editor's own encode_rule / decode_rule read
-- out of squad_editor.lua.
--   luajit test_gambits_gear_sets.lua <kit>/addons-src/Gambits [<server>/modules/custom/lua]
local ADDON = assert(arg[1], 'usage: test_gambits_gear_sets.lua addon-dir [server lua-dir]')
local SERVER = arg[2]
package.path = ADDON .. '/?.lua;' .. package.path
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', tostring(l), '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function readAll(p) local f = assert(io.open(p, 'rb')); local s = f:read('*a'); f:close(); return (s:gsub('\r\n', '\n')) end

local SC = dofile(ADDON .. '/share_code.lua')

section('the share code')
local plain = { job = 'WHM', name = 'Healer', rules = {
    { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE' },
    { on = true, target = 'SELF', cond = 'MPP_LT', arg = '30', kind = 'ja', name = 'CONVERT', ooc = true },
} }
local before = SC.encode(plain)
check(type(before) == 'string' and before:match('^' .. SC.PREFIX .. '%d') ~= nil and not before:match('^' .. SC.PREFIX .. 'A'),
    'a set without gear sets is a code of an older format: ' .. tostring(before))
plain.gear = {}
check(SC.encode(plain) == before, 'an empty gear table changes nothing: the same code, byte for byte')
plain.gear = nil

local with = { job = 'WHM', name = 'Healer', gear = { fight = 'TP', rest = 'MP recovery' }, rules = {
    { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE', gs = 'Cure' },
    { on = true, target = 'SELF', cond = 'MPP_LT', arg = '30', kind = 'ja', name = 'CONVERT', ooc = true },
    { on = true, target = 'ENEMY', cond = 'ALWAYS', kind = 'spell', name = 'SLOW', gs = 'Enfeeble v.2' },
    { on = true, target = 'ENEMY', cond = 'ALWAYS', kind = 'spell', name = 'PARALYZE', gs = 'Enfeeble v.2' },
} }
local code, why = SC.encode(with)
check(type(code) == 'string' and code:match('^' .. SC.PREFIX .. 'A') ~= nil, 'with gear sets: format 10, written "A": ' .. tostring(code or why))
check(SC.looks_like(code) and SC.looks_like(before), 'both look like share codes')
local back, bwhy = SC.decode(code or '')
check(back ~= nil and back.job == 'WHM' and #back.rules == 4, 'it reads back: ' .. tostring(bwhy))
if back then
    check(back.rules[1].gs == 'Cure' and back.rules[2].gs == nil and back.rules[3].gs == 'Enfeeble v.2' and back.rules[4].gs == 'Enfeeble v.2', 'each rule\'s gear set, by name')
    check(back.gear ~= nil and back.gear.fight == 'TP' and back.gear.idle == nil and back.gear.rest == 'MP recovery', 'and the sets for Fighting and Resting')
    check(back.rules[2].ooc == true and back.rules[1].name == 'CURE', 'the rest of the rules as they were')
    check(SC.encode(back) == code, 'the code of what was read is the same code')
end
local old = SC.decode(before)
check(old ~= nil and old.gear == nil and old.rules[1].gs == nil, 'an older code has no gear sets')
check(SC.encode({ job = 'WHM', name = 'x', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE', gs = 'a+b' } } }) == nil,
    'a set name a code cannot carry is refused, not sent wrong')
check(SC.encode({ job = 'WHM', name = 'x', gear = { idle = string.rep('n', 17) }, rules = plain.rules }) == nil, 'a name that is too long too')
local numbered = SC.encode({ job = 'WHM', name = 'x', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE', gs = '2' } } })
check(numbered ~= nil and SC.decode(numbered).rules[1].gs == '2', 'a set named with a number is a name too')
-- a code that was changed on the way is still refused
local broken = code and (code:sub(1, #code - 3) .. (code:sub(-3, -3) == 'z' and 'y' or 'z') .. code:sub(-2)) or ''
check(SC.decode(broken) == nil, 'a changed code is refused (the check number)')
check(SC.VERSION == 11, 'this file writes up to format 11')

section('the share code: a gear set for the start of a cast (format 11, "B")')
check(code ~= nil and code:match('^' .. SC.PREFIX .. 'A') ~= nil, 'a set without a start set is still format 10: ' .. tostring(code))
local startSet = { job = 'WHM', name = 'Healer', rules = {
    { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE', gs = 'Cure', gss = 'Fast Cast' },
    { on = true, target = 'ENEMY', cond = 'ALWAYS', kind = 'spell', name = 'SLOW', gss = 'Fast Cast' },
    { on = true, target = 'SELF', cond = 'MPP_LT', arg = '30', kind = 'ja', name = 'CONVERT' },
} }
local codeB, whyB = SC.encode(startSet)
check(type(codeB) == 'string' and codeB:match('^' .. SC.PREFIX .. 'B') ~= nil and SC.looks_like(codeB), 'with a start set: format 11, written "B": ' .. tostring(codeB or whyB))
local backB = SC.decode(codeB or '')
check(backB ~= nil and backB.rules[1].gs == 'Cure' and backB.rules[1].gss == 'Fast Cast', 'both sets of a rule read back')
check(backB ~= nil and backB.rules[2].gs == nil and backB.rules[2].gss == 'Fast Cast' and backB.rules[3].gss == nil, 'a start set alone, and a rule without any')
check(backB ~= nil and SC.encode(backB) == codeB, 'the code of what was read is the same code')
check(SC.encode({ job = 'WHM', name = 'x', rules = { { on = true, target = 'PARTY', cond = 'HPP_LT', arg = '50', kind = 'family', name = 'CURE', gss = 'a+b' } } }) == nil,
    'a start set name a code cannot carry is refused')

section('the editor\'s rule line')
local src = readAll(ADDON .. '/squad_editor.lua')
check(src:find("if #f < 8 or (#f > 11 and #f ~= 16 and #f ~= 17 and #f ~= 18) then", 1, true) ~= nil, 'decode_rule takes 17 and 18 fields')
check(src:find("fields[17] = (string.gsub(tostring(r.gs), ' ', '_'))", 1, true) ~= nil, 'encode_rule writes the 17th')
check(src:find("or r.early == true or r.gs ~= nil or r.gss ~= nil then", 1, true) ~= nil, 'a rule with a gear set is always the long form')
check(src:find("fields[18] = (string.gsub(tostring(r.gss), ' ', '_'))", 1, true) ~= nil and src:find("M.gear_combo('##gsq-rulegearstart', d.job, r.gss)", 1, true) ~= nil, 'the start set is written as the 18th field and drawn')
check(src:find("M.draw_rule_gear(r, S.draft, labelW)", 1, true) ~= nil and src:find("M.draw_set_gear(d, readonly)", 1, true) ~= nil, 'the two choices are drawn')
check(src:find("'No gear set named ' .. name", 1, true) ~= nil, 'a name that is no set of yours is said on the rule')
check(src:find("M.importGear = set.gear", 1, true) ~= nil and src:find("gear = gear })", 1, true) ~= nil, 'import and export carry the modes\' sets')

section('the 0 TP warning goes by the server\'s answer (0.4.44)')
-- the function itself, read out of the editor and run with a stand-in M
local from = src:find('function M.gear_weapon_warning(job, modes)', 1, true)
local to = from and src:find('\nend\n', from, true)
check(from ~= nil and to ~= nil, 'M.gear_weapon_warning is in the editor')
if from and to then
    local M = { gear_has_weapon = function(_, name) return name == 'Staff' or name == 'Club' end }
    assert(loadstring('local M = ...; ' .. src:sub(from, to + 4)))(M)
    local warn = M.gear_weapon_warning
    check(warn('WHM', { idle = 'Staff', differ = '0' }) == nil, 'the server says no mate changes weapon: no warning, though the set holds a weapon')
    local named = warn('WHM', { idle = 'Club', differ = '1', who = 'Mira' })
    check(named ~= nil and named:find('^Mira holds other weapons') ~= nil and named:find('0 TP', 1, true) ~= nil, 'a mate that does is named: ' .. tostring(named))
    local nobody = warn('WHM', { idle = 'Club', differ = '2' })
    check(nobody ~= nil and nobody:find('^No mate runs this Rule Set yet') ~= nil, 'no mate runs it: said as an "if"')
    check(warn('WHM', { idle = 'Cloak', differ = '2' }) == nil, 'no mate and no weapon in the sets: nothing')
    check(warn('WHM', { idle = 'Club' }) ~= nil and warn('WHM', { idle = 'Cloak' }) == nil and warn('WHM', { idle = 'Club', fight = 'Club' }) == nil,
        'a server that does not say: by the sets alone, as before')
    check(src:find("differ = f[7], who = name(f[8]), at = now()", 1, true) ~= nil, 'the answer is read from the gmode line')
end

if SERVER then
    section('the server reads what the editor writes (gambits_squad.lua)')
    xi = { msg = { channel = { SYSTEM_3 = 1 } } }
    local here = SERVER:gsub('[/\\]modules[/\\]custom[/\\]lua[/\\]?$', '')
    package.path = here .. '/?.lua;' .. package.path
    local G = dofile(SERVER .. '/gambits_squad.lua')
    local line = '1,PARTY,HPP_LT,50,,,f,CURE,,,,,,,,,MP_recovery'
    local rule, rwhy = G.decodeRule(line, 1)
    check(rule ~= nil and rule.gs == 'MP recovery', 'the 17-field line of the editor: ' .. tostring(rwhy))
    check(rule ~= nil and G.encodeRule(rule, 1) == line, 'and the server sends the same line back')
    local line18 = '1,PARTY,HPP_LT,50,,,f,CURE,,,,,,,,,Cure,Fast_Cast'
    local rule18 = G.decodeRule(line18, 1)
    check(rule18 ~= nil and rule18.gs == 'Cure' and rule18.gss == 'Fast Cast' and G.encodeRule(rule18, 1) == line18, 'the 18-field line: the set and its start set')
end

io.write(string.format('\n%d passed, %d failed\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
