-- Tests for servermenu 1.53 (2026-12-03): the Profile window's Automaton view for a Puppetmaster squad mate.
-- The view's functions (X.pup*) are read out of servermenu.lua and run on stand-ins for ImGui and the menu's helpers:
-- the server's squadpup: lines are read (the lines below are what modules/custom/lua/squad_puppet.lua really wrote for
-- a level 50 Puppetmaster whose squad has Strobe, Tension Spring II and Attuner), a part's state, the picker's rows,
-- the commands a click sends, and the whole view drawn once per case so a nil never closes the menu. How it looks is
-- checked in game.
--   luajit test_servermenu_puppet.lua [servermenu.lua]
local HERE = (arg and arg[0] and arg[0]:match('^(.*)[/\\][^/\\]*$')) or '.'
local MENU = arg[1] or (HERE .. '/../../addons-src/servermenu/servermenu.lua')
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', tostring(l), '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function readAll(p) local f = assert(io.open(p, 'rb')); local s = f:read('*a'); f:close(); return (s:gsub('\r\n', '\n')) end
local loadChunk = loadstring or load

local src = readAll(MENU)
local function grab(name)
    local a = assert(src:find('\nfunction ' .. name:gsub('%.', '%%.') .. '%('), 'missing ' .. name)
    local b = assert(src:find('\nend\n', a, true), 'no end for ' .. name)
    return src:sub(a + 1, b + 4)
end
local function grabTable(name)
    local a = assert(src:find('\n' .. name:gsub('%.', '%%.') .. ' = '), 'missing ' .. name)
    local b = assert(src:find(';\n', a, true), 'no end for ' .. name)
    return src:sub(a + 1, b + 1)
end

local FULL = [[
squadpup:slot|2
squadpup:hdr|Ayame|50|valoredge|valoredge|0|melee|0|melee|0|0|0|0|10|1
squadpup:cap|4,0,0,0,0,0,0,0|7,2,5,7,5,3,5,2
squadpup:man|preset|1,5,3
squadpup:opt|f|harlequin|1
squadpup:opt|f|valoredge|1
squadpup:opt|f|sharpshot|1
squadpup:opt|f|stormwaker|1
squadpup:opt|h|harlequin|1
squadpup:opt|h|valoredge|1
squadpup:opt|h|sharpshot|1
squadpup:opt|h|stormwaker|1
squadpup:opt|h|soulsoother|1
squadpup:opt|h|spiritreaver|1
squadpup:presets|melee,tank,ranged,healer,nuker,mage,harlequin
squadpup:att|1|8452
squadpup:att|2|8453
squadpup:part|8449|strobe|1|1|2238|1
squadpup:part|8450|tension_spring|1|1|2239|0
squadpup:part|8451|inhibitor|1|1|2240|0
squadpup:part|8452|tension_spring_ii|1|2|2241|1
squadpup:part|8453|attuner|1|2|2322|1
squadpup:part|8454|reactive_shield|1|1|2347|0
squadpup:part|8455|flame_holder|1|1|2409|0
squadpup:part|8481|mana_booster|2|2|2242|0
squadpup:part|8482|loudspeaker|2|1|2243|0
squadpup:part|8483|scanner|2|1|2244|0
squadpup:part|8484|loudspeaker_ii|2|2|2245|0
squadpup:part|8485|tactical_processor|2|1|2323|0
squadpup:part|8486|tranquilizer|2|1|2348|0
squadpup:part|8487|ice_maker|2|1|2410|0
squadpup:part|8513|accelerator|3|2|2246|0
squadpup:part|8514|scope|3|1|2247|0
squadpup:part|8515|pattern_reader|3|1|2248|0
squadpup:part|8516|accelerator_ii|3|3|2249|0
squadpup:part|8517|drum_magazine|3|2|2324|0
squadpup:part|8518|turbo_charger|3|2|2349|0
squadpup:part|8519|replicator|3|1|2411|0
squadpup:part|8545|shock_absorber|4|1|2250|0
squadpup:part|8546|armor_plate|4|2|2251|0
squadpup:part|8547|analyzer|4|1|2252|0
squadpup:part|8548|armor_plate_ii|4|3|2253|0
squadpup:part|8549|equalizer|4|2|2325|0
squadpup:part|8550|schurzen|4|1|2350|0
squadpup:part|8551|hammermill|4|1|2412|0
squadpup:part|8577|stabilizer|5|1|2254|0
squadpup:part|8578|volt_gun|5|1|2255|0
squadpup:part|8579|heat_seeker|5|1|2256|0
squadpup:part|8580|stabilizer_ii|5|2|2257|0
squadpup:part|8581|target_marker|5|2|2326|0
squadpup:part|8582|dynamo|5|2|2351|0
squadpup:part|8609|mana_jammer|6|2|2258|0
squadpup:part|8610|heatsink|6|1|2259|0
squadpup:part|8611|stealth_screen|6|1|2260|0
squadpup:part|8612|mana_jammer_ii|6|3|2261|0
squadpup:part|8613|mana_channeler|6|2|2327|0
squadpup:part|8614|condenser|6|1|2352|0
squadpup:part|8641|auto-repair_kit|7|2|2262|0
squadpup:part|8642|flashbulb|7|2|2263|0
squadpup:part|8643|damage_gauge|7|1|2264|0
squadpup:part|8644|auto-repair_kit_ii|7|3|2265|0
squadpup:part|8645|eraser|7|2|2328|0
squadpup:part|8646|optic_fiber|7|1|2353|0
squadpup:part|8673|mana_tank|8|2|2266|0
squadpup:part|8674|mana_converter|8|2|2267|0
squadpup:part|8675|mana_conserver|8|1|2268|0
squadpup:part|8676|mana_tank_ii|8|3|2269|0
squadpup:part|8677|smoke_screen|8|2|2329|0
squadpup:part|8678|economizer|8|1|2354|0
squadpup:end
]]
local CHANGE = [[
squadpup:slot|2
squadpup:hdr|Ayame|50|valoredge|valoredge|1|-|0|melee|0|0|0|0|10|1
squadpup:cap|5,0,0,0,0,0,0,0|7,2,5,7,5,3,5,2
squadpup:man|own|1,5,3
squadpup:opt|f|harlequin|1
squadpup:opt|f|valoredge|1
squadpup:opt|f|sharpshot|1
squadpup:opt|f|stormwaker|1
squadpup:opt|h|harlequin|1
squadpup:opt|h|valoredge|1
squadpup:opt|h|sharpshot|1
squadpup:opt|h|stormwaker|1
squadpup:opt|h|soulsoother|1
squadpup:opt|h|spiritreaver|1
squadpup:presets|melee,tank,ranged,healer,nuker,mage,harlequin
squadpup:att|1|8452
squadpup:att|2|8453
squadpup:att|3|8449
squadpup:note|ok|Ayame: Strobe attached (3/12).
squadpup:end
]]
local REFUSED = [[
squadpup:slot|2
squadpup:hdr|Ayame|50|valoredge|valoredge|1|-|0|melee|0|0|0|0|10|1
squadpup:cap|5,0,0,0,0,0,0,0|7,2,5,7,5,3,5,2
squadpup:man|own|1,5,3
squadpup:opt|f|harlequin|1
squadpup:opt|f|valoredge|1
squadpup:opt|f|sharpshot|1
squadpup:opt|f|stormwaker|1
squadpup:opt|h|harlequin|1
squadpup:opt|h|valoredge|1
squadpup:opt|h|sharpshot|1
squadpup:opt|h|stormwaker|1
squadpup:opt|h|soulsoother|1
squadpup:opt|h|spiritreaver|1
squadpup:presets|melee,tank,ranged,healer,nuker,mage,harlequin
squadpup:att|1|8452
squadpup:att|2|8453
squadpup:att|3|8449
squadpup:note|bad|Ayame can't take Turbo Charger: your squad does not have one yet (trade one to a squad mate).
squadpup:end
]]

-- ---------------------------------------------------------------- stand-ins for the menu's helpers
local clock = 100
function now() return clock end
local sent, drawn, tips = {}, {}, {}
local clicks, picks, noScreen = {}, {}, false
function enqueue(command, delay) sent[#sent + 1] = command end
function has(name) return imgui ~= nil and type(imgui[name]) == 'function' end
function px(n) return n end
local function draw(text) drawn[#drawn + 1] = tostring(text) end
function colorText(color, text) assert(color ~= nil, 'a colour is missing for "' .. tostring(text) .. '"'); draw(text) end
function dimText(text) draw(text) end
function tint(color, text) assert(color ~= nil, 'a colour is missing for "' .. tostring(text) .. '"'); draw(text) end
function wrapped(text, color) draw(text) end
function tooltip(text) if text ~= nil then tips[#tips + 1] = tostring(text) end end
function gap() end
function fit(text) return tostring(text) end
function contentWidth() return 540 end
function prettyName(text)
    local words = {}
    for word in tostring(text or ''):gsub('_', ' '):gmatch('%S+') do
        local lower = word:lower()
        words[#words + 1] = ({ i = 'I', ii = 'II', iii = 'III', iv = 'IV', v = 'V' })[lower] or (lower:sub(1, 1):upper() .. lower:sub(2))
    end
    return table.concat(words, ' ')
end
function itemDisplayName(id, name) return prettyName(name) end
function itemStatsText(id, name) return prettyName(name) .. '\nAn automaton attachment.' end
function itemIcon() return nil end
function screenPos() if noScreen then return nil end return { 10, 10 } end
function seek() end
function fillRect() return true end
function windowDraw() return {} end
ICON = 26
local function hit(id)
    for key in pairs(clicks) do
        if tostring(id):find(key, 1, true) then clicks[key] = nil; return true end
    end
    return false
end
function button(label, id) draw('[' .. tostring(label) .. ']'); return hit(id) end
function combo(id, current, items, width, help, tip, labels)
    draw('<' .. tostring((labels or {})[current] or current) .. '>')
    for _, item in ipairs(items) do assert(item ~= nil) end
    local pick = picks[id]
    picks[id] = nil
    if pick == current then pick = nil end
    return pick
end
function beginChild() return true, true end
function endChild() end
U = { push = function() return 1 end, pop = function() end }
C = setmetatable({}, { __index = function(_, k) return { 1, 1, 1, 1 } end })
S = { queue = {} }
imgui = {
    SameLine = function() end, Dummy = function() end, Separator = function() end,
    Button = function(label, size) return hit(label) end,
    Selectable = function(label, selected) return hit(label) end,
    ProgressBar = function(fraction, size, label) assert(fraction >= 0 and fraction <= 1); draw(label) end,
    InputText = function() end, PushItemWidth = function() end, PopItemWidth = function() end,
    SetCursorScreenPos = function() end, Image = function() end,
}
X = { caps = { puppet = true } }
function X.fit() return true end
function X.group() end
function X.sv(n) return n end
function X.hovered() return true end
function X.visibleRows(n) return 1, n, 0, 0 end
function X.rowSpace() end

local names = { 'X.pupOffered', 'X.pupLabel', 'X.pupNote', 'X.pupAsk', 'X.pupChange', 'X.pupLine', 'X.pupCount', 'X.pupState', 'X.pupRows',
    'X.pupKeptRows', 'X.pupStateText', 'X.pupWhy', 'X.pupManChange', 'X.pupName', 'X.pupTip', 'X.pupIcon', 'X.pupCell', 'X.pupBar',
    'X.pupPartPick', 'X.pupPicker', 'X.pupView' }
local code = {}
for _, t in ipairs({ 'X.PUP_ELEMENTS', 'X.PUP_COLOR', 'X.PUP_FILL', 'X.PUP_PICK', 'X.PUP_MAN_LABEL', 'X.PUP_EL_LABEL', 'X.PUP_SETUP_HELP',
    'X.PUP_PART_HELP', 'X.PUP_RANK', 'X.PUP_NOTE_SECS', 'X.PUP_RETRY, X.PUP_REFRESH', 'X.PUP_LABEL_COL' }) do
    code[#code + 1] = grabTable(t)
end
for _, n in ipairs(names) do code[#code + 1] = grab(n) end
assert(loadChunk(table.concat(code, '\n'), '=1.53 automaton view'))()

local function feed(text)
    for line in text:gmatch('[^\n]+') do
        local at = line:find('squadpup:', 1, true)
        if at then X.pupLine(line:sub(at + 9)) end
    end
end
local function view(slot, d)
    drawn, tips = {}, {}
    local ok, err = pcall(X.pupView, slot, d)
    if not ok then io.write('  the view failed: ', tostring(err), '\n') end
    return ok
end
local function shown(text)
    for _, t in ipairs(drawn) do if t:find(text, 1, true) then return true end end
    return false
end
local function tipped(text)
    for _, t in ipairs(tips) do if t:find(text, 1, true) then return true end end
    return false
end
local sheet = { hdr = { name = 'Ayame', job = 'PUP' } }

section('the version, and where the view is offered')
check(src:find("addon.version = '1.53';", 1, true) ~= nil, 'servermenu says 1.53')
check(X.pupOffered(sheet) == true, 'a Puppetmaster on a server that says "puppet": offered')
check(X.pupOffered({ hdr = { name = 'Bob', job = 'WAR' } }) == false, 'a Warrior: not offered')
check(X.pupOffered({ hdr = { name = 'Ayame', job = 'pup' } }) == true, 'the job in small letters too')
X.caps = { gearlock = true }
check(X.pupOffered(sheet) == false, 'a server without squad_puppet.lua: not offered')
X.caps = nil
check(X.pupOffered(sheet) == false, 'no answer from the server yet: not offered')
X.caps = { puppet = true }
check(X.pupOffered(nil) == false and X.pupOffered({}) == false, 'no sheet: not offered')
check(src:find("if view == 'pup' and not pupTab then view = 'stats'; end", 1, true) ~= nil, 'another mate\'s sheet shows Stats while Automaton is the choice')
check(src:find("if pupTab then\n            imgui.SameLine(0, X.sv(4));\n            if X.tab('Automaton', 'sheettabpup', view == 'pup')", 1, true) ~= nil, 'the tab is drawn only when offered')
check(src:find("elseif view == 'pup' then\n            X.pupView(S.sheetSlot, d);", 1, true) ~= nil, 'and shows X.pupView')
check(src:find("local pupAt = text:find('squadpup:', 1, true);", 1, true) ~= nil and src:find("e.blocked = true;\n        X.pupLine(text:sub(pupAt + 9));", 1, true) ~= nil,
    'squadpup: lines are read and kept out of the chat log')
check(src:find("if tab == 'stats' or tab == 'gear' or tab == 'pup' then S.sheetTab = tab; end", 1, true) ~= nil, 'openSheet takes the view by name')

section('opening the view asks the server once')
check(view(2, sheet), 'drawn without an answer')
check(#sent == 1 and sent[1] == '/say !squad puppet ui 2', 'asked: ' .. tostring(sent[1]))
check(shown('Asking the server...'), 'and says so')
view(2, sheet); view(2, sheet)
check(#sent == 1, 'not asked again in the next frames')
clock = clock + 7
view(2, sheet)
check(shown('No answer from the server yet.') and #sent == 1, 'after six seconds it says there is no answer')
clock = clock + 4
view(2, sheet)
check(#sent == 2, 'and asks again after ten')

section('the server\'s answer')
feed(FULL)
local data = X.pup.data
check(data ~= nil and data.slot == 2, 'taken in at its end line')
local h = data.hdr
check(h.name == 'Ayame' and h.level == 50 and h.frame == 'valoredge' and h.head == 'valoredge', 'who, level, frame, head')
check(h.custom == false and h.preset == 'melee' and h.chosen == false and h.rolePreset == 'melee', 'the preset of her role')
check(h.held == false and h.free == false and h.later == false and h.out == false and h.partLevel == 10 and h.on == true, 'the switches')
check(table.concat(data.used, ',') == '4,0,0,0,0,0,0,0' and table.concat(data.max, ',') == '7,2,5,7,5,3,5,2', 'capacity used and given')
check(data.man.from == 'preset' and table.concat(data.man.list, ',') == '1,5,3', 'maneuvers')
check(#data.optOrder.f == 4 and #data.optOrder.h == 6 and data.opt.f.stormwaker == true and data.opt.h.spiritreaver == true, 'four frames, six heads')
check(#data.presets == 7 and data.presets[1] == 'melee' and data.presets[7] == 'harlequin', 'seven presets')
check(data.att[1] == 8452 and data.att[2] == 8453 and X.pupCount(data) == 2, 'two attachments on')
check(#data.order == 52, 'the 52 attachments of the era (' .. #data.order .. ')')
local strobe, spring = data.parts[8449], data.parts[8450]
check(strobe.name == 'strobe' and strobe.el == 1 and strobe.cost == 1 and strobe.trade == 2238 and strobe.has == true, 'Strobe: fire 1, item 2238, the squad has it')
check(spring.has == false, 'Tension Spring: not given')

section('what a part is to this setup')
check(X.pupState(data, data.parts[8452]) == 'on', 'Tension Spring II: on')
check(X.pupState(data, strobe) == 'fits', 'Strobe: fits')
check(X.pupState(data, spring) == 'locked', 'Tension Spring: the squad has none')
local big = { id = 9001, name = 'big', el = 1, cost = 4, trade = 1, has = true }
check(X.pupState(data, big) == 'cap', 'a fire attachment of 4 with 3 free: needs room')
local twelve = { att = {}, used = data.used, max = data.max }
for i = 1, 12 do twelve.att[i] = 9100 + i end
check(X.pupState(twelve, strobe) == 'full', '12 on: full')
local text, color = X.pupStateText(data, { part = big, state = 'cap', name = 'Big' })
check(text == 'needs 4 Fire, 3 free' and color == 'dim', text)
check(X.pupStateText(data, { part = strobe, state = 'fits', name = 'Strobe' }) == 'fits: click to attach', 'fits')
check(select(2, X.pupStateText(data, { part = spring, state = 'locked', name = 'Tension Spring' })) == 'faint', 'not given: faint')
check(X.pupWhy(data, { part = big, state = 'cap', name = 'Big' }, 'Ayame') ==
    'Not enough Fire capacity: 4 of 7 used, Big needs 4. Take a Fire attachment off, or choose a frame or head with more Fire.', 'why it does not fit')
check(X.pupWhy(data, { part = spring, state = 'locked', name = 'Tension Spring' }, 'Ayame'):find('Trade one to a squad mate', 1, true) ~= nil, 'how to get one')

section('the picker\'s rows')
local nameOf = function(part) return prettyName(part.name) end
local rows = X.pupRows(data, 0, '', nameOf)
check(#rows == 52, 'all elements: 52 rows')
check(rows[1].state == 'on' and rows[2].state == 'on' and rows[3].state == 'fits' and rows[3].part.id == 8449, 'what is on first, then what fits (Strobe)')
check(rows[4].state == 'locked' and rows[52].state == 'locked', 'then what the squad does not have')
rows = X.pupRows(data, 1, '', nameOf)
check(#rows == 7, 'Fire: 7 rows')
rows = X.pupRows(data, 0, 'tension', nameOf)
check(#rows == 2 and rows[1].name == 'Tension Spring II' and rows[2].name == 'Tension Spring', 'search "tension": two, the one that is on first')
check(#X.pupRows(data, 2, 'tension', nameOf) == 0, 'Ice and "tension": none')
local k1 = X.pupKeptRows(data, 0, '', nameOf)
check(X.pupKeptRows(data, 0, '', nameOf) == k1, 'the rows are kept from frame to frame')
check(X.pupKeptRows(data, 1, '', nameOf) ~= k1, 'another element: made again')

section('the view, drawn')
sent = {}
check(view(2, sheet), 'drawn with the answer')
check(shown('<By role (Melee)>'), 'Setup: by role (Melee)')
check(shown('<Valoredge>'), 'frame and head as lists')
check(shown('Fire 4/7') and shown('Dark 0/2'), 'the capacity bars')
check(shown('Attachments (2/12)') and shown('Tension Spring II') and shown('Attuner'), 'what is on')
local empty = 0
for _, t in ipairs(drawn) do if t == 'Empty' then empty = empty + 1 end end
check(empty == 10, 'ten empty slots (' .. empty .. ')')
check(shown('<Fire>') and shown('<Thunder>') and shown('<Wind>'), 'the three maneuvers')
check(not shown('[Preset\'s]') and not shown('[Reset]'), 'a preset in force: nothing to reset')
check(shown('Add an attachment') and shown('fits: click to attach') and shown('your squad has none yet'), 'the list to add from')
check(shown('Ayame is not called'), 'she is not out: said so')
check(shown('Attachments from after this world\'s era are left out.'), 'the era is said')
check(tipped('Tension Spring II\nAn automaton attachment.\nFire capacity: 2'), 'an attachment\'s tooltip: the game\'s text and its capacity')
check(#sent == 0, 'drawing sends nothing')
noScreen = true
check(view(2, sheet) and shown('[Tension Spring II]'), 'without screen positions: the older drawing, a button per attachment')
noScreen = false

section('clicks')
sent = {}
clicks['pupatt2_1'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 detach 8452', 'a click on slot 1 takes it off: ' .. tostring(sent[1]))
check(view(2, sheet) and shown('Sending...'), 'and says it is sending')
sent = {}
clicks['pupp2_8449'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 attach 8449', 'a click on Strobe in the list attaches it')
sent = {}
clicks['pupp2_8450'] = true
view(2, sheet)
check(#sent == 0 and X.pup.note ~= nil and X.pup.note.ok == false and X.pup.note.text:find('Your squad does not have Tension Spring yet', 1, true) ~= nil,
    'a click on one the squad does not have: nothing sent, and why')
check(view(2, sheet) and shown('Your squad does not have Tension Spring yet'), 'the reason is shown in the view')
sent = {}
clicks['pupp2_8452'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 detach 8452', 'a click on one that is on takes it off')
sent = {}
picks['pupsetup2'] = 'tank'
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 preset tank', 'Setup: Tank')
sent = {}
picks['pupframe2'] = 'sharpshot'
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 frame sharpshot', 'Frame: Sharpshot')
sent = {}
picks['puphead2'] = 'soulsoother'
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 head soulsoother', 'Head: Soulsoother')
sent = {}
picks['pupman2_2'] = '7'
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 man 1 7 3', 'the second maneuver to Light: ' .. tostring(sent[1]))
check(X.pupManChange({ 1, 5, 3 }, 3, 0) == 'man 1 5', 'the third to None: two left')
check(X.pupManChange({ 1 }, 1, 0) == 'man off', 'the only one to None: off')
check(X.pupManChange({}, 2, 8) == 'man 8', 'one chosen from none')
sent = {}
clicks['pupclear2'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 detach all', 'Take all off')
sent = {}
clicks['pupreload2'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2', 'Reload asks for the whole view')

section('the answer to a change')
feed(CHANGE)
data = X.pup.data
check(data.att[3] == 8449 and X.pupCount(data) == 3 and data.used[1] == 5, 'Strobe is on, fire 5 of 7')
check(data.hdr.custom == true and data.hdr.preset == nil, 'her own setup now')
check(data.parts ~= nil and #data.order == 52 and data.parts[8449].has == true, 'the parts list is kept (the answer to a change has none)')
check(X.pup.note.ok == true and X.pup.note.text == 'Ayame: Strobe attached (3/12).', 'the server\'s words')
check(X.pup.changing == false, 'no longer sending')
check(view(2, sheet) and shown('Ayame: Strobe attached (3/12).') and shown('<Her own setup>') and shown('[Reset]') and shown('[Preset\'s]'), 'shown: her own setup, Reset, the preset\'s maneuvers')
check(X.pupState(data, data.parts[8449]) == 'on', 'Strobe: on')
sent = {}
clicks['pupreset2'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 reset', 'Reset')
sent = {}
clicks['pupmanpreset2'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2 man preset', 'the preset\'s maneuvers')
feed(REFUSED)
check(X.pup.note.ok == false and X.pup.note.text:find('your squad does not have one yet', 1, true) ~= nil, 'a refused change: the server\'s reason')
clock = clock + 13
check(view(2, sheet) and not shown('your squad does not have one yet (trade'), 'a note goes away after a while')

section('read again while it is shown; another mate')
sent = {}
clock = clock + 10
view(2, sheet)
check(sent[1] == '/say !squad puppet ui 2', 'after 20 seconds the view is read again')
sent = {}
view(2, sheet)
check(#sent == 0, 'once')
S.queue = { {} }
clock = clock + 30
view(2, sheet)
check(#sent == 0, 'not while other commands wait')
S.queue = {}
sent = {}
view(3, { hdr = { name = 'Maat', job = 'PUP' } })
check(sent[1] == '/say !squad puppet ui 3' and shown('Asking the server...'), 'another Puppetmaster: asked, and nothing of the first one is shown')
check(not shown('Ayame'), 'no line of the mate before')
X.pupLine('slot|3')
X.pupLine('note|bad|That squad mate is not a Puppetmaster.')
X.pupLine('end')
check(X.pup.data.slot == 2, 'an answer without a setup leaves the one in hand')
check(view(3, sheet) and shown('That squad mate is not a Puppetmaster.'), 'and its words are shown')

section('switched off, held back by level, all gear')
X.pupLine('slot|2')
X.pupLine('hdr|Ayame|5|harlequin|harlequin|0|melee|0|melee|1|1|0|1|10|0')
X.pupLine('cap|0,0,0,0,0,0,0,0|5,5,5,5,5,5,3,3')
X.pupLine('man|off|-')
X.pupLine('opt|f|harlequin|1')
X.pupLine('opt|f|valoredge|0')
X.pupLine('opt|h|harlequin|1')
X.pupLine('presets|melee,tank')
X.pupLine('part|8449|strobe|1|1|2238|1')
X.pupLine('end')
sent = {}
check(view(2, sheet), 'drawn')
check(shown('Automatons are switched off for your squad.') and shown('[Switch on]'), 'off: said, with a way back')
check(shown('Ayame is level 5: the other heads and frames are for level 10 and up.'), 'level 5: said')
check(shown('Squad gear is set to All gear'), 'all gear: said')
check(shown('<None>') and not shown('<Fire>'), 'no maneuvers: three lists on None')
picks['pupframe2'] = 'valoredge'
view(2, sheet)
check(#sent == 0 and X.pup.note.text == 'Ayame is level 5: the Valoredge frame is for level 10 and up (the Harlequin until then).', 'a frame her level does not allow: not sent, and why')
clicks['pupon2'] = true
view(2, sheet)
check(sent[1] == '/say !squad puppet on' and sent[2] == '/say !squad puppet ui 2', 'Switch on, then the view is read again')

section('lines that are not for the view')
local before = X.pup.data
X.pupLine('hdr|Nobody|1|harlequin|harlequin|0|melee|0|melee|0|0|0|0|10|1')
X.pupLine('end')
check(X.pup.data == before, 'a header without its slot line: ignored')
X.pupLine('slot|2')
X.pupLine('hdr|short')
X.pupLine('cap|x|y')
X.pupLine('part|broken')
X.pupLine('nonsense')
X.pupLine('end')
check(X.pup.data == before, 'a broken answer: the one in hand stays')

io.write(string.format('\n%d passed, %d failed\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
