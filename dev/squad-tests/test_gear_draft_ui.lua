-- The Gear view's draft, in the real menu (servermenu 1.80, 2026-12-14): clicks change the draft only, Save sends one
-- line, the server's answer is shown, Undo all, closing asks, and an older server gets the old lines.
-- SIMULATION: the real servermenu.lua with stand-ins (test_squad_menu_ui.lua). Not a gameplay test.
--   luajit test_gear_draft_ui.lua
local HERE = (arg and arg[0] and arg[0]:match('^(.*)[/\\][^/\\]*$')) or '.'
rawset(_G, 'SQUAD_MENU_UI_LIB', true)
arg = { [0] = HERE .. '/test_squad_menu_ui.lua' }
local LIB = assert(loadfile(HERE .. '/test_squad_menu_ui.lua'))()
local passed, failed = 0, 0
local function check(c, label) if c then passed = passed + 1 else failed = failed + 1 io.write('FAIL: ', tostring(label), '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function has(text, needle) return tostring(text):find(needle, 1, true) ~= nil end
local D = dofile(HERE .. '/../../addons-src/servermenu/gear_draft.lua')

-- a world with the profile of mate 1 open on Gear; cap3: the server's third capability line
local function open(cap3)
    local W = LIB.world()
    -- (the stand-in has no InputTextWithHint of its own: a typed text reaches the menu through InputText)
    local im = package.loaded.imgui
    im.InputTextWithHint = function(id, _, buf, size) return im.InputText(id, buf, size) end
    W.command('/menu squad'); W.frame()
    LIB.feed(W, { extra = cap3 and { 'squadpanel:cap3|' .. cap3 } or nil }); W.frame()
    W.command('/sq gear 1'); W.frame()
    LIB.feedSheet(W, 1, { slotLine = true }); W.frame(); W.frame()
    return W
end
-- the list of one slot, answered by the server
local function list(W, mate, e)
    W.click('##slot' .. mate .. '_' .. e)
    for k = 1, 5 do W.line(string.format('squadpanel:gl|%d|%d|%d|%d|haste_belt', mate, e, 13000 + e * 10 + k, 70 - k)) end
    W.line(string.format('squadpanel:gl|%d|%d|%d|%d|haste_belt', mate, e, 12000 + e, 40))   -- (the piece the sheet says it wears)
    W.line(string.format('squadpanel:gle|%d|%d|6', mate, e)); W.frame(); W.frame()
end
-- a click on a row of the list (the rows are Selectables)
local function pick(W, mate, id)
    W.pick = '##gpi' .. mate .. '_' .. id .. '_'; W.frame(); W.pick = nil; W.frame()
end
local function cellText(W, id) local c = W.cells[id]; return c and c[2] and c[2].text or nil end

section('clicks change the draft, nothing is sent')
local W = open('perjob,gearsave1')
check(W.button('##slot1_5') and W.cell('##slot1_5', 'Haste Belt 12005') and not W.button('Save##gdsave1'), 'the Gear view, nothing unsaved')
list(W, 1, 5)
local from = #W.sent + 1
pick(W, 1, 13051)
check(W.said('equip', from) == 0 and W.said('gearsave', from) == 0, 'a click on a piece sends nothing')
check(has(cellText(W, '##slot1_5'), 'Haste Belt 13051') and has(cellText(W, '##slot1_5'), ' *'), 'the slot shows it at once, marked: ' .. tostring(cellText(W, '##slot1_5')))
check(W.text('Mate1: 1 unsaved change') and W.button('Save##gdsave1') and W.button('Undo all##gdundo1'), 'the line above the slots: 1 unsaved change, Save, Undo all')
list(W, 1, 4)
W.click('Take off##gpoff1')
check(has(cellText(W, '##slot1_4'), 'Empty') and has(cellText(W, '##slot1_4'), ' *') and W.text('Mate1: 2 unsaved changes'), 'Take off is a change too: ' .. tostring(cellText(W, '##slot1_4')))
list(W, 1, 5)
pick(W, 1, 12005)
check(W.text('Mate1: 1 unsaved change') and not has(cellText(W, '##slot1_5'), ' *'), 'choosing the piece it wears again is no change')
pick(W, 1, 13052)
check(W.said('equip', from) == 0 and W.said('gearsave', from) == 0 and W.said('unequip', from) == 0, 'still nothing sent')

section('the draft stays while you look elsewhere')
W.click('Stats##sheettabstats'); W.click('Gear##sheettabgear')
check(W.text('Mate1: 2 unsaved changes') and has(cellText(W, '##slot1_5'), 'Haste Belt 13052'), 'another view and back')
W.openCombo, W.pick = '##sheetmate', 'Mate3'; W.frame(); W.openCombo, W.pick = nil, nil
for _ = 1, 3 do W.frame(2.5) end
LIB.feedSheet(W, 3, { slotLine = true }); W.frame(); W.frame()
check(W.button('##slot3_5') and not W.button('Save##gdsave3') and W.text('2 unsaved changes on another mate'), 'another mate: its own slots, and a word about the changes that wait')
check(not has(cellText(W, '##slot3_5'), ' *'), 'the other mate\'s slots are not marked')
W.openCombo, W.pick = '##sheetmate', 'Mate1'; W.frame(); W.openCombo, W.pick = nil, nil
for _ = 1, 3 do W.frame(2.5) end
LIB.feedSheet(W, 1, { slotLine = true }); W.frame(); W.frame()
check(W.text('Mate1: 2 unsaved changes') and has(cellText(W, '##slot1_5'), 'Haste Belt 13052') and has(cellText(W, '##slot1_4'), 'Empty'), 'back: the draft is still there')

section('Save: one line, and the answer')
from = #W.sent + 1
W.click('Save##gdsave1')
check(W.said('/say !squad gearsave 1 e1' .. D.piece(4, 0) .. D.piece(5, 13052), from) == 1 and W.said('equip', from) == 0,
    'one line for both changes: ' .. tostring(W.sent[#W.sent]))
W.clicks['Save##gdsave1'] = true; W.frame(); W.clicks = {}
check(W.said('gearsave', from) == 1, 'while it waits, Save cannot be pressed twice')
W.line('squadpanel:gsr|1|e|5|13052|haste_belt needs level 99, but Mate1 is level 75 as WAR')
W.line('squadpanel:gsv|1|e|16|32|0|1'); W.frame()
check(W.text('Saved 1 change. Mate1 wears it now.') ~= nil, 'what was saved, and that it is worn now')
check(W.text('Body: haste_belt needs level 99, but Mate1 is level 75 as WAR.') ~= nil, 'the refused piece, with the server\'s reason')
check(has(cellText(W, '##slot1_5'), ' (!)') and W.text('Mate1: 1 unsaved change'), 'it stays in the draft, marked as refused: ' .. tostring(cellText(W, '##slot1_5')))
check(has(cellText(W, '##slot1_4'), 'Empty') and not has(cellText(W, '##slot1_4'), ' *'), 'the saved slot shows the new state without a mark, before the sheet is read again')
check(not W.text('Gear changed:'), 'no "Apply" line: the mate put it on by itself')
check(W.said('/say !squad sheet 1', from) >= 0, 'the sheet is asked for again')

section('Undo all')
W.click('Undo all##gdundo1')
check(not W.button('Save##gdsave1') and not has(cellText(W, '##slot1_5'), '13052'), 'the draft is gone, the slot shows what it wears')

section('a Classic mate: Apply as before')
list(W, 1, 6)
pick(W, 1, 13061)
W.click('Save##gdsave1')
W.line('squadpanel:gsv|1|e|64|0|0|0'); W.frame()
check(W.text('Gear changed: Mate1 shows it when called again.') and W.button('Apply##gearapply1'), 'saved, shown at its next call, with Apply')

section('the look')
W.click('Look (lockstyle)##gvlook1')
from = #W.sent + 1
W.click('Lock current look##lsset1')
check(W.said('lockstyle', from) == 0 and W.text('Mate1: 7 unsaved changes') ~= nil, 'Lock current look: the seven slots that hold something, in the draft; nothing sent')
check(W.text('Lockstyle: on') ~= nil, 'the view says what it will be')
W.click('Save##gdsave1')
local sent = W.sent[#W.sent]
check(W.said('/say !squad gearsave 1 l1', from) == 1 and #sent:match('l1(%w+)$') == 35, 'one line, seven pieces: ' .. tostring(sent))
W.line('squadpanel:gsv|1|l|487|0|0|0'); W.frame()
check(W.text('Saved 7 changes to the look.') ~= nil and not W.button('Save##gdsave1'), 'saved')
W.click('Lockstyle off##lsoff1')
check(W.text('Mate1: 7 unsaved changes') ~= nil and W.text('Lockstyle: off') ~= nil, 'Lockstyle off: seven slots back to its own gear, in the draft')
W.click('Undo all##gdundo1')
W.click('Equipment##gvgear1')

section('closing with unsaved changes asks')
local im = package.loaded.imgui
local realBegin = im.Begin
local function closeProfile()
    im.Begin = function(title, isOpen, flags)
        if title == 'Profile###sm_sheet' and type(isOpen) == 'table' then isOpen[1] = false end
        return realBegin(title, isOpen, flags)
    end
    W.frame()
    im.Begin = realBegin
    W.frame()
end
list(W, 1, 7)
pick(W, 1, 13071)
closeProfile()
check(W.button('##sheettabstats') and W.text('1 unsaved gear change.') and W.button('Save and close##gdcsave') and W.button('Close without saving##gdcdrop')
    and W.button('Keep editing##gdckeep'), 'the window stays and asks')
W.click('Keep editing##gdckeep')
check(not W.button('Save and close##gdcsave') and W.text('Mate1: 1 unsaved change'), 'Keep editing: the question goes, the draft stays')
closeProfile()
from = #W.sent + 1
W.click('Save and close##gdcsave')
check(W.said('/say !squad gearsave 1 e1' .. D.piece(7, 13071), from) == 1 and W.button('##sheettabstats'), 'Save and close: sent, the window waits for the answer')
W.line('squadpanel:gsv|1|e|128|0|0|1'); W.frame(); W.frame()
check(not W.button('##sheettabstats'), 'answered: the window is closed')
W.command('/sq gear 1'); W.frame(); LIB.feedSheet(W, 1, { slotLine = true }); W.frame(); W.frame()
list(W, 1, 8)
pick(W, 1, 13081)
closeProfile()
from = #W.sent + 1
W.click('Close without saving##gdcdrop')
check(not W.button('##sheettabstats') and W.said('gearsave', from) == 0 and W.said('equip', from) == 0, 'Close without saving: closed, nothing sent')
W.command('/sq gear 1'); W.frame(); LIB.feedSheet(W, 1, { slotLine = true }); W.frame(); W.frame()
check(not W.button('Save##gdsave1'), 'and the draft is gone')
closeProfile()
check(not W.button('##sheettabstats'), 'with nothing unsaved the window just closes')
W.close()

section('an older server: one line per piece, as before')
W = open('perjob')
list(W, 1, 5)
from = #W.sent + 1
pick(W, 1, 13051)
list(W, 1, 4)
W.click('Take off##gpoff1')
check(W.said('equip', from) == 0 and W.text('Mate1: 2 unsaved changes'), 'the draft works the same')
W.click('Save##gdsave1', 4)
check(W.said('/say !squad unequip 1 head', from) == 1 and W.said('/say !squad equip 1 13051 body', from) == 1 and W.said('gearsave', from) == 0,
    'Save: !squad unequip, then !squad equip')
check(not W.button('Save##gdsave1') and W.text('Gear changed:') ~= nil, 'the draft is empty and the view says it shows at the next call')
W.click('Look (lockstyle)##gvlook1')
from = #W.sent + 1
W.click('Lock current look##lsset1')
check(W.said('/say !squad lockstyle 1 set', from) == 1, 'Lock current look is the one old line')
W.close()

section('1.81: the Gear sets tab')
W = open('perjob,gearsave1')
check(not W.button('Gear sets##gvsets1'), 'a server without gearsets1: no such tab')
W.close()
W = open('perjob,gearsave1,gearsets1')
check(W.button('Gear sets##gvsets1') ~= nil, 'a server that says gearsets1: the third tab')
from = #W.sent + 1
W.click('Gear sets##gvsets1')
check(W.said('/say !squad gearset 1 list', from) == 1 and W.text('Asking the server for your gear sets'), 'opening it asks for the sets')
local function listSets(sets, lock, note)
    for _, s in ipairs(sets) do
        local parts = {}
        for _, p in ipairs(s.pieces or {}) do parts[#parts + 1] = D.piece(p[1], p[2]) end
        W.line(string.format('squadpanel:gst|1|%d|%s|%s', s.no, s.name, table.concat(parts)))
        W.line(string.format('squadpanel:gsf|1|%d|%d|%d|%s', s.no, s.fits or #parts, #parts, s.why or '-'))
    end
    W.line(string.format('squadpanel:gste|1|%d|16|%d|WAR|%s', #sets, lock and 1 or 0, note or '-'))
    W.frame(); W.frame()
end
local CURE = { no = 1, name = 'Cure', pieces = { { 0, 17551 }, { 4, 12495 } }, fits = 1, why = 'main: earth_staff needs level 51' }
listSets({ CURE, { no = 2, name = 'TP' } })
check(W.combos['##gsetpick1'] == 'Cure', 'the first set is shown: ' .. tostring(W.combos['##gsetpick1']))
check(W.text('Mate1: 1 of 2 pieces') and W.text('main: earth_staff needs level 51'), 'how it fits this mate, with the reason')
check(W.text('(!) Changing Main, Sub or Ranged resets TP') ~= nil, 'a weapon in the set: the TP warning')
check(has(cellText(W, '##slot1_4'), 'Haste Belt 12495') and has(cellText(W, '##slot1_5'), '(no change)'), 'a slot the set names, and one it leaves alone: '
    .. tostring(cellText(W, '##slot1_4')) .. ' / ' .. tostring(cellText(W, '##slot1_5')))
check(not W.button('##slot1_3') and W.text('Ammo: chosen by the rule'), 'ammunition is not part of a set')
check(not W.button('Save##gdsave1') and not W.button('Save##gssave1'), 'nothing unsaved')
list(W, 1, 5)
from = #W.sent + 1
pick(W, 1, 13051)
check(W.said('gearset', from) == 0 and W.text('"Cure": 1 unsaved change') and has(cellText(W, '##slot1_5'), ' *'), 'a piece for the set goes to the draft, nothing is sent')
W.click('Equipment##gvgear1')
check(not W.button('Save##gdsave1') and has(cellText(W, '##slot1_5'), 'Haste Belt 12005'), 'the outfit is not touched by a set\'s draft')
W.click('Gear sets##gvsets1'); listSets({ CURE, { no = 2, name = 'TP' } })
check(W.text('"Cure": 1 unsaved change') ~= nil, 'back on the tab: the set\'s draft is still there')
from = #W.sent + 1
W.click('Save##gssave1')
check(W.said('/say !squad gearset 1 save 1 1' .. D.piece(5, 13051), from) == 1, 'Save: one line for the set: ' .. tostring(W.sent[#W.sent]))
W.line('squadpanel:gsv|1|s|32|0|0|0')
CURE.pieces[3] = { 5, 13051 }
listSets({ CURE, { no = 2, name = 'TP' } })
check(W.text('Saved 1 change in the set.') and not W.button('Save##gssave1') and has(cellText(W, '##slot1_5'), 'Haste Belt 13051'), 'saved, and the list shows it')
list(W, 1, 4)
W.click('No change##gpoff1')
check(W.text('"Cure": 1 unsaved change') and has(cellText(W, '##slot1_4'), '(no change)'), '"No change" takes a slot out of the set (in the draft)')
W.click('Save##gssave1')
W.line('squadpanel:gsr|1|s|4|0|it cannot be changed now')
W.line('squadpanel:gsv|1|s|0|16|0|0'); W.frame()
check(W.text('Head: it cannot be changed now.') and has(cellText(W, '##slot1_4'), ' (!)'), 'a refused piece stays marked, with the server\'s reason')
W.click('Undo all##gsundo1')
-- the buttons
from = #W.sent + 1
W.click('New##gsetnew1')
check(W.said('gearset', from) == 0 and W.text('Type a name for the set first.'), 'New without a name: asked for one')
W.inputs['##sm_gsetname'] = 'MP recovery'; W.frame(); W.inputs['##sm_gsetname'] = nil
W.click('New##gsetnew1')
check(W.said('/say !squad gearset 1 new MP_recovery', from) == 1, 'New: the name with "_" for its space')
W.inputs['##sm_gsetname'] = 'From me'; W.frame(); W.inputs['##sm_gsetname'] = nil
W.click('New from outfit##gsetfrom1')
check(W.said('/say !squad gearset 1 outfit From_me', from) == 1, 'New from outfit')
W.inputs['##sm_gsetname'] = 'Big Cure'; W.frame(); W.inputs['##sm_gsetname'] = nil
W.click('Rename##gsetren1')
check(W.said('/say !squad gearset 1 rename 1 Big_Cure', from) == 1, 'Rename, by the set\'s number')
W.inputs['##sm_gsetname'] = 'Cure B'; W.frame(); W.inputs['##sm_gsetname'] = nil
W.click('Copy##gsetcopy1')
check(W.said('/say !squad gearset 1 copy 1 Cure_B', from) == 1, 'Copy')
W.clicks['Delete##gsetdel1'] = true; W.frame(); W.frame()   -- (the question stands for four seconds)
check(W.said('delete', from) == 0 and W.button('Really delete?##gsetdel1'), 'Delete asks once more')
W.click('Really delete?##gsetdel1')
check(W.said('/say !squad gearset 1 delete 1', from) == 1, 'and then deletes')
listSets({ CURE, { no = 2, name = 'TP' } }, false, 'There is no such gear set.')
check(W.text('There is no such gear set.') ~= nil, 'what the server says is shown')
W.click('Lock weapons: off##gsetlock1')
check(W.said('/say !squad gearset 1 lock on', from) == 1, 'Lock weapons')
listSets({ CURE, { no = 2, name = 'TP' } }, true)
check(W.button('Lock weapons: on##gsetlock1') and W.text('Lock weapons is on'), 'shown as on, and the TP warning says it does not apply to this mate')
W.click('Try on##gsettry1')
check(W.said('/say !squad gearset 1 try 1', from) == 1, 'Try on')
W.openCombo, W.pick = '##gsetpick1', 'TP'; W.frame(); W.openCombo, W.pick = nil, nil; W.frame()
check(W.combos['##gsetpick1'] == 'TP' and has(cellText(W, '##slot1_4'), '(no change)') and not W.text('(!) Changing Main'), 'another set: its own slots, no warning without a weapon')
listSets({})
check(W.text('Type a name and press New') ~= nil and not W.button('##slot1_4'), 'no sets: said how to make one')
W.close()
io.write(string.format('\npassed %d, failed %d\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
