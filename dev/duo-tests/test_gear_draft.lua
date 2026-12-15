-- The Gear view's draft (servermenu 1.80, 2026-12-14): gear_draft.lua on its own, then the menu's own functions for Save
-- and the server's answer (read out of servermenu.lua and run on stand-ins; the drawing is checked in game).
--   luajit test_gear_draft.lua [<server folder>]   (with it: the server's own squad_gearsave.lua reads the menu's lines)
local HERE = (arg and arg[0] and arg[0]:match('^(.*)[/\\][^/\\]*$')) or '.'
local SRC = HERE .. '/../../addons-src/servermenu/'
local SERVER = arg[1]
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', tostring(l), '\n') end end
local function section(n) io.write('== ', n, '\n') end
local function readAll(p) local f = assert(io.open(p, 'rb')); local s = f:read('*a'); f:close(); return (s:gsub('\r\n', '\n')) end
local loadChunk = loadstring or load

local D = dofile(SRC .. 'gear_draft.lua')
local src = readAll(SRC .. 'servermenu.lua')

section('the lines of a Save')
check(D.piece(13, 300) == 'd008c' and D.piece(0, 0) == '00000' and D.piece(15, 65535) == 'f1ekf', 'a piece: slot as hex, id as four base 36 digits')
local sixteen = {}
for e = 0, 15 do sixteen[e] = 20000 + e end
local one = D.lines(12, 'e', sixteen, D.PER_LINE_CHANNEL)
check(#one == 1 and #one[1] <= 120 and one[1]:find('^!squad gearsave 12 e1'), 'sixteen pieces: one line of ' .. #one[1] .. ' characters on the addon channel')
local two = D.lines(12, 'e', sixteen, D.PER_LINE_TYPED)
check(#two == 2 and two[1]:find('^!squad gearsave 12 e0') and two[2]:find('^!squad gearsave 12 e1') and #('/say ' .. two[1]) <= 80,
    'typed: two lines, the first says more follows (' .. #('/say ' .. two[1]) .. ' characters)')
check(#D.lines(3, 'l', { [4] = 0 }, 10) == 1 and D.lines(3, 'l', { [4] = 0 }, 10)[1] == '!squad gearsave 3 l140000', 'a look, one slot back to its own gear')
check(#D.lines(3, 'e', {}, 10) == 0, 'nothing changed: no line')
local ten = {}
for e = 0, 9 do ten[e] = 1 end
check(#D.lines(3, 'e', ten, 10) == 1 and D.lines(3, 'e', ten, 10)[1]:find(' e1'), 'exactly one line\'s worth: one line, marked as the last')

if SERVER then
    section('the server reads them (squad_gearsave.lua)')
    xi = xi or {}
    local M = dofile(SERVER .. '/modules/custom/lua/squad_gearsave.lua')
    local got = {}
    for _, line in ipairs(two) do
        local kind, last, pieces = M.parse(line:match('(%S+)$'))
        check(kind == 'e', 'parsed: ' .. line)
        for _, p in ipairs(pieces or {}) do got[p.slot] = p.id end
        got.last = last
    end
    local same = got.last == true
    for e = 0, 15 do same = same and got[e] == sixteen[e] end
    check(same, 'all sixteen pieces arrive as sent, the second line is the last')
    check(M.CAP == 'gearsave1' and src:find('X.caps.gearsave1 == true', 1, true) ~= nil, 'the capability word is the same on both sides')
end

section('an older server: the lines it always got')
local old = D.oldLines(3, 'e', { [13] = 0, [14] = 300, [4] = 12345 })
check(#old == 3 and old[1] == '!squad unequip 3 ring1' and old[2] == '!squad equip 3 12345 head' and old[3] == '!squad equip 3 300 ring2',
    'take-offs first (a Rare ring can move), then the pieces: ' .. table.concat(old, ' / '))
local oldLook = D.oldLines(3, 'l', { [4] = 0, [5] = 777 })
check(oldLook[1] == '!squad lockstyle 3 off head' and oldLook[2] == '!squad lockstyle 3 777 body', 'the look')

section('the draft')
local st = D.new()
check(st:count() == 0 and #st:who() == 0, 'empty')
st:set(3, 'e', 4, { id = 200, name = 'bronze_cap', level = 1 }, 0, 'WAR')
st:set(3, 'e', 13, 0, 300, 'WAR')
st:set(5, 'l', 5, { id = 777, name = 'robe' }, 0, 'WHM')
check(st:count() == 3 and st:count(3) == 2 and st:count(3, 'l') == 0 and st:count(5) == 1, 'three changes, on two mates')
check(table.concat(st:who(), ',') == '3,5', 'who has unsaved changes')
local name, id, changed = st:view(3, 'e', 4, 'old_hat', 199)
check(name == 'bronze_cap' and id == 200 and changed == true, 'a changed slot shows the draft')
name, id, changed = st:view(3, 'e', 13, 'rajas_ring', 300)
check(name == nil and id == nil and changed == true, 'a slot to empty shows empty')
name, id, changed = st:view(3, 'e', 5, 'vest', 202)
check(name == 'vest' and id == 202 and changed == false, 'an untouched slot shows the server\'s')
check(st:idAt(3, 'e', 4, 199) == 200 and st:idAt(3, 'e', 13, 300) == 0 and st:idAt(3, 'e', 5, 202) == 202 and st:idAt(3, 'e', 6, nil) == 0, 'the id a slot will hold')
st:set(3, 'e', 4, { id = 199, name = 'old_hat' }, 199, 'WAR')
check(st:count(3) == 1, 'choosing what is saved there again is no change')
st:set(3, 'e', 13, { id = 300 }, 300, 'WAR')
check(st:count(3) == 0 and st.mates[3] == nil and st:count(5) == 1, 'the last change undone: the mate has no draft; the other mate keeps its own')
check(st:jobChanged(5, 'BLM') == true and st:jobChanged(5, 'WHM') == false and st:jobChanged(9, 'WAR') == false, 'made for another job')
st:undo(5)
check(st:count() == 0, 'Undo all')

section('Save, the answer, a refusal')
st = D.new()
st:set(3, 'e', 4, { id = 200, name = 'bronze_cap' }, 0, 'WAR')
st:set(3, 'e', 5, { id = 203, name = 'haubergeon' }, 202, 'WAR')
st:set(3, 'e', 13, 0, 300, 'WAR')
local changes = st:send(3, 'e', 100)
check(changes[4] == 200 and changes[5] == 203 and changes[13] == 0 and st:send(3, 'l', 100) == nil, 'what goes out: only the slots that were touched')
check(st:waiting(3, 'e', 105) == true and st:waiting(3, 'l', 105) == false, 'waiting for the answer')
st:set(3, 'e', 4, { id = 201, name = 'other_cap' }, 0, 'WAR') -- (changed again while the Save is on its way)
st:refused(3, 'e', 5, 'haubergeon needs level 59')
local done = st:answered(3, 'e', 2 ^ 4 + 2 ^ 13)
check(done[13] ~= nil and done[13].id == 0 and done[4] == nil and done[5] == nil, 'saved: the ring slot; the cap was changed again and stays')
check(st:count(3) == 2 and st:waiting(3, 'e', 106) == false, 'two changes left, no longer waiting')
local _, _, _, why = st:view(3, 'e', 5, 'vest', 202)
check(why == 'haubergeon needs level 59', 'the refused piece keeps its reason')
st:set(3, 'e', 5, { id = 202, name = 'vest' }, 202, 'WAR')
check(st:count(3) == 1 and st:entry(3).why.e[5] == nil, 'picking another piece clears the reason')
st:send(3, 'e', 200)
local w, lost = st:waiting(3, 'e', 200 + D.ANSWER_WAIT + 1)
check(w == false and lost == true and st:count(3) == 1, 'no answer: the changes are still there, Save can be pressed again')
st:send(3, 'e', 300)
st:sentOld(3, 'e')
check(st:count() == 0 and next(st.mates) == nil, 'an older server: what was sent counts as saved')

section('the menu: Save and the server\'s answer')
local function grab(name)
    local a = assert(src:find('\nfunction ' .. name:gsub('%.', '%%.') .. '%('), 'missing ' .. name)
    local b = assert(src:find('\nend\n', a, true), 'no end for ' .. name)
    return src:sub(a + 1, b + 4)
end
local CLOCK, QUEUE, SHEET_ASKS, PANEL_ASKS = 1000, {}, 0, 0
X = { gd = D, draft = D.new(), caps = { gearsave1 = true } }
S = { queue = {}, channel = true, mates = { { slot = 3, name = 'Alla', out = true } }, sheetOpen = { true },
    profile = { forSlot = 3, hdr = { job = 'WAR' }, eq = { [4] = 'old_hat', [1] = 'buckler' }, eqId = { [4] = 199, [1] = 102 }, ls = {} } }
C = { good = 'good', warn = 'warn' }
SLOT_LABEL = { 'Main', 'Sub', 'Ranged', 'Ammo', 'Head', 'Body', 'Hands', 'Legs', 'Feet', 'Neck', 'Waist', 'Ear1', 'Ear2', 'Ring1', 'Ring2', 'Back' }
function now() return CLOCK end
function enqueue(command) QUEUE[#QUEUE + 1] = command; S.queue[#S.queue + 1] = { command = command } end
function hasBit(mask, bit) return math.floor((tonumber(mask) or 0) / bit) % 2 == 1 end
function askSheet() SHEET_ASKS = SHEET_ASKS + 1 end
function ask() PANEL_ASKS = PANEL_ASKS + 1 end
local PENDED = {}
X.pendMate = function(slot, gear) PENDED[slot] = gear end
local CHANGED = 0
X.gearChanged = function() CHANGED = CHANGED + 1 end
assert(loadChunk(grab('X.draftNew') .. grab('X.draftServerId') .. grab('X.draftSet') .. grab('X.draftSave') .. grab('X.gearSaveLine')
    .. grab('X.gearSaved') .. grab('X.draftTick'), '=menu draft'))()
local d = S.profile

X.draftSet(3, false, 4, { id = 200, name = 'bronze_cap', level = 1 }, d)
X.draftSet(3, false, 0, { id = 101, name = 'great_axe', level = 1 }, d)
X.draftSet(3, false, 5, { id = 203, name = 'haubergeon', level = 59 }, d)
X.draftSet(3, true, 4, { id = 777, name = 'crown' }, d)
check(X.draft:count(3) == 4 and #QUEUE == 0, 'four clicks: nothing is sent')
X.draftSave(3)
check(#QUEUE == 2 and QUEUE[1] == '/say !squad gearsave 3 e1' .. D.piece(0, 101) .. D.piece(4, 200) .. D.piece(5, 203)
    and QUEUE[2] == '/say !squad gearsave 3 l1' .. D.piece(4, 777), 'Save: two lines, the gear and the look: ' .. table.concat(QUEUE, ' / '))
check(X.draft:waiting(3, 'e', CLOCK) and X.draft:waiting(3, 'l', CLOCK), 'and it waits for both answers')
X.draftSave(3)
check(#QUEUE == 2, 'Save pressed again while waiting sends nothing twice')
check(X.gearSaveLine('gsr|3|e|5|203|haubergeon needs level 59, but Alla is level 50 as WAR') == true, 'gsr is the menu\'s')
check(X.gearSaveLine('gso|3|e|1|a two-handed weapon takes both hands') == true, 'gso too')
check(X.gearSaveLine('gsv|3|e|17|32|2|1') == true, 'and gsv')
check(d.eq[4] == 'bronze_cap' and d.eqId[4] == 200 and d.eq[0] == 'great_axe' and d.eqId[0] == 101, 'the sheet shows the saved pieces at once')
check(d.eq[1] == '' and d.eqId[1] == nil, 'and the Sub that came off')
check(X.draft:count(3, 'e') == 1 and X.draft:entry(3).why.e[5] ~= nil, 'the refused body stays in the draft with its reason')
check(X.gearNote and X.gearNote.text:find('Saved 2 changes. Alla wears it now.', 1, true) and X.gearNote.text:find('Sub came off: a two-handed weapon takes both hands.', 1, true)
    and X.gearNote.text:find('1 piece was not saved', 1, true) and X.gearNote.color == nil, 'the note: ' .. tostring(X.gearNote and X.gearNote.text))
check(PENDED[3] == nil and SHEET_ASKS == 1 and PANEL_ASKS == 1, 'worn now: no "Apply" line; the sheet and the squad list are asked for again')
CLOCK = CLOCK + 2
X.gearSaveLine('gsv|3|l|16|0|0|0')
check(d.ls[4] and d.ls[4].id == 777 and X.draft:count(3, 'l') == 0, 'the look is saved and shown')
check(X.gearNote.text:find('Saved 1 change to the look.', 1, true) and X.gearNote.text:find('Saved 2 changes.', 1, true), 'both answers in one note')

section('a Classic mate: at its next call')
X.draft = D.new(); PENDED = {}; X.gearNote = nil
X.draftSet(3, false, 6, { id = 400, name = 'gloves' }, d)
X.draftSave(3)
X.gearSaveLine('gsv|3|e|64|0|0|0')
check(PENDED[3] == true and X.gearNote.text == 'Saved 1 change.' and X.gearNote.color == 'good', 'the "Gear changed ... Apply" line is set; the note is short')

section('typed lines, Save and close, a lost answer')
X.draft = D.new(); QUEUE = {}; S.queue = {}; S.channel = false
for e = 0, 15 do X.draftSet(3, false, e, { id = 5000 + e, name = 'p' .. e }, d) end
X.draftSave(3)
check(#QUEUE == 2 and QUEUE[1]:find(' e0') and QUEUE[2]:find(' e1'), 'no addon channel: sixteen pieces as two typed lines')
X.draftClose = true
X.draftTick(CLOCK)
check(S.sheetOpen[1] == true, 'Save and close waits for the answer')
X.gearSaveLine('gsv|3|e|65535|0|0|1')
X.draftTick(CLOCK)
check(S.sheetOpen[1] == false and X.draftClose == nil and X.draft:count() == 0, 'answered, nothing refused: the window closes')
S.sheetOpen[1] = true
X.draftSet(3, false, 4, { id = 1, name = 'x' }, d)
X.draftSave(3)
X.draftClose = true
X.gearSaveLine('gsr|3|e|4|1|it is not in its bag')
X.gearSaveLine('gsv|3|e|0|16|0|0')
X.draftTick(CLOCK)
check(S.sheetOpen[1] == true and X.draftClose == nil and X.draft:count() == 1, 'a refused piece: the window stays open')
X.draftSave(3)
X.draftClose = true
CLOCK = CLOCK + D.ANSWER_WAIT + 10
X.draftTick(CLOCK)
check(S.sheetOpen[1] == true and X.draftClose == nil and X.draft:count() == 1 and X.gearNote.text:find('No answer from the server', 1, true), 'no answer: the changes stay, the note says so')
check(X.gearSaveLine('gsx|3|a piece is cut off') == true and X.gearNote.text:find('could not read the Save', 1, true) and X.draft:count() == 1, 'gsx: nothing changed, said so')

section('an older server (no gearsave1)')
X.draft = D.new(); QUEUE = {}; S.queue = {}; X.caps = {}; CHANGED = 0
X.draftSet(3, false, 13, 0, { hdr = { job = 'WAR' }, eqId = { [13] = 300 } })
X.draftSet(3, false, 14, { id = 300, name = 'rajas_ring' }, d)
X.draftSave(3)
check(#QUEUE == 2 and QUEUE[1] == '/say !squad unequip 3 ring1' and QUEUE[2] == '/say !squad equip 3 300 ring2', 'one line per piece, the take-off first')
check(X.draft:count() == 0 and CHANGED == 1, 'the draft is empty and the view asks again, as a click did before')
X.caps = nil
check(X.draftNew() == false, 'no answer from the server yet: the old lines')

section('servermenu.lua uses it')
check(src:find("addon.version = '1.81';", 1, true) ~= nil, 'servermenu 1.81')
check(src:find("pcall(require, 'gear_draft')", 1, true) ~= nil and src:find("pcall(dofile, here .. 'gear_draft.lua')", 1, true) ~= nil, 'the file is loaded, from the add-on\'s folder too')
check(src:find("if payload:find('^gs[rovx]|') and X.gearSaveLine and X.gearSaveLine(payload) then return; end", 1, true) ~= nil, 'the answer lines are read')
check(src:find('X.slotCell(slot, e, name, id, column - 8, S.gearEq == e, enabled, lock, mark)', 1, true) ~= nil, 'a changed slot is marked')
check(src:find('if X.draft then X.draftBar(slot, d, who); end', 1, true) ~= nil, 'the Save line is drawn')
check(src:find('if not S.sheetOpen[1] and X.draft and X.draft:count() > 0 then', 1, true) ~= nil, 'closing with unsaved changes asks')
check(src:find("if kind == 'job' and X.draft then X.draft:undo(mate.slot, 'e'); end", 1, true) ~= nil, 'a job change drops the gear draft')
check(src:find('if X.launcherFor ~= nil and X.draft then X.draft:undo(); end', 1, true) ~= nil, 'another character: no draft is carried over')
local _, equips = src:gsub("enqueue%(string%.format%('/say !squad equip ", '')
check(equips == 1, 'the one-piece equip line is only sent without the draft file (' .. equips .. ' place)')

io.write(string.format('\n%d passed, %d failed\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
