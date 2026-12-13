-- The Squads menu 1.75 (2026-12-13, Discord #suggestions): the mates in your call order and Arrange, pages (the server is
-- asked about the page only), party presets. SIMULATION: the real servermenu.lua with the stand-ins of
-- test_squad_menu_ui.lua. Not a gameplay test; nothing is written outside a temporary folder.
--   luajit test_squad_pages_presets_ui.lua
local HERE = (arg and arg[0] and arg[0]:match('^(.*)[/\\][^/\\]*$')) or '.'
rawset(_G, 'SQUAD_MENU_UI_LIB', true)
local args = arg; arg = { [0] = HERE .. '/test_squad_menu_ui.lua' }
local LIB = assert(loadfile(HERE .. '/test_squad_menu_ui.lua'))()
arg = args
local passed, failed = 0, 0
local function check(c, label) if c then passed = passed + 1 else failed = failed + 1 io.write('FAIL: ', label, '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function has(text, needle) return tostring(text):find(needle, 1, true) ~= nil end

-- the server's answer for n mates; o.page: for those slots only, o.order, o.out, o.presets, o.cap3
local function answer(W, n, o)
    o = o or {}
    local on
    if o.page then
        on = {}
        W.line('squadpanel:page|' .. o.page)
        for s in o.page:gmatch('%d+') do on[tonumber(s)] = true end
    end
    for i = 1, n do
        local out = o.out and o.out[i]
        W.line(string.format('squadpanel:%d|%s|WAR|60|MNK|30|auto|balanced|%d|15', i, (o.names and o.names[i]) or ('Mate' .. i), out and 1 or 0))
        if not on or on[i] or out then W.line(string.format('squadpanel:rs|%d|%s|-|%d|Set %d|%d|Set %d|0|0|WAR', i, out and 'set' or 'off', out and 1 or 0, i, 1, i)) end
    end
    W.line('squadpanel:engage|0'); W.line('squadpanel:adv|0|1|' .. (o.order or '-'))
    for i = 1, n do if not on or on[i] then
        W.line(string.format('squadpanel:delay|%d|%d', i, i % 5))
        W.line(string.format('squadpanel:opt|%d|0|%d|-|1|-', i, 1000 + (o.tp or 0) + i))
    end end
    W.line('squadpanel:cap|reapply1')
    if o.cap3 ~= false then W.line('squadpanel:cap3|perjob,panelpage,presets1') end
    for _, l in ipairs(o.presets or {}) do W.line('squadpanel:preset|' .. l) end
    W.line('squadpanel:end')
end
local function cards(W) local out = {} for _, b in ipairs(W.buttons) do local s = b:match('##more(%d+)$') if s then out[#out + 1] = s end end return table.concat(out, ',') end
local function arranged(W) local out = {} for _, b in ipairs(W.buttons) do local s = b:match('##arrtop(%d+)$') if s then out[#out + 1] = s end end return table.concat(out, ',') end
local function last(W, needle) for i = #W.sent, 1, -1 do if has(W.sent[i], needle) then return W.sent[i] end end end
local function open(n, o, w) local W = LIB.world(w); W.command('/menu squad'); answer(W, n, o); W.frame() return W end
local function drain(W, n) for _ = 1, n or 8 do W.frame(2.5) end end

section('the cards stand in your order; pages of 6')
do
    local W = open(18, { order = '18,3,7,' })
    check(cards(W) == '18,3,7,1,2,4', 'page 1: the order first, then the slots: ' .. cards(W))
    check(W.text('Page 1 of 3') and W.text('mates 1-6'), 'the row over the list says which page')
    local before = #W.sent
    W.clicks['##smpagenext'] = true; W.frame(); W.frame()
    check(cards(W) == '5,6,8,9,10,11', 'the next page at once, before any answer: ' .. cards(W))
    drain(W, 3)
    check(W.said('/say !squad panel 5,6,8,9,10,11', before + 1) >= 1, 'the server is asked about those six: ' .. tostring(last(W, 'panel')))
    W.clicks['##smpageprev'] = true; W.frame(); W.frame()
    check(cards(W) == '18,3,7,1,2,4', 'and back')
    W.clicks['##smpageprev'] = true; W.frame(); W.frame()
    check(cards(W) == '18,3,7,1,2,4', 'no page before the first')
    W.close()
end

section('a page\'s answer changes that page only')
do
    local W = open(18, { tp = 0 })
    answer(W, 18, { page = '1,2,3,4,5,6', tp = 500, out = { [2] = true, [9] = true } }); W.frame()
    check(W.text('1 out on other pages'), 'who is out elsewhere is counted')
    check(W.text('WS at 1501') ~= nil, 'the page has the new values')
    W.clicks['##smpagenext'] = true; W.frame(); W.frame()
    check(W.text('WS at 1007') ~= nil and not W.text('WS at 1507'), 'the other page keeps what was known')
    check(W.button('Dismiss##dismiss9') ~= nil, 'out or away is right on every page')
    answer(W, 18, { page = '7,8,9,10,11,12', names = { [1] = 'Other' } }); W.frame()
    W.clicks['##smpageprev'] = true; W.frame(); W.frame()
    check(W.text('WS at 1501') == nil and W.text('WS at 1502') ~= nil, 'another mate in slot 1: nothing of the old one is shown for it')
    check(W.begins == W.ends and W.colors == 0, 'the stacks are right')
    W.close()
end

section('few mates, "all", an older server')
do
    local W = open(6)
    check(cards(W) == '1,2,3,4,5,6' and not W.text('Page 1'), 'six mates: no pages')
    drain(W, 8)
    check(last(W, 'squad panel') == '/say !squad panel', 'and the plain question')
    W.close()
    W = open(18, nil, { cfg = 'theme=squad\nmates_page=all\n' })
    check(select(2, cards(W):gsub(',', '')) == 17 and not W.text('Page 1'), '"all": one long list, as before')
    W.close()
    W = open(18, nil, { cfg = 'theme=squad\nmates_page=5\n' })
    check(cards(W) == '1,2,3,4,5' and W.text('Page 1 of 4'), 'pages of 5')
    W.close()
    W = open(18, { cap3 = false })
    check(cards(W) == '1,2,3,4,5,6', 'an older server: pages too')
    drain(W, 8)
    check(last(W, 'squad panel') == '/say !squad panel', 'but the plain question')
    check(not W.button('##presetedit'), 'and no presets')
    W.close()
end

section('Arrange')
do
    local W = open(18)
    W.clicks['##smarrange'] = true; W.frame(); W.frame()
    check(select(2, arranged(W):gsub(',', '')) == 17 and cards(W) == '', 'every mate on a line, no cards')
    local before = #W.sent
    W.clicks['##arrtop12'] = true; W.frame(); W.clicks['##arrdown1'] = true; W.frame(); W.frame()
    check(arranged(W):match('^12,2,1,3,') ~= nil, 'Top and Down move at once: ' .. arranged(W):sub(1, 12))
    answer(W, 18); W.frame()
    check(arranged(W):match('^12,2,1,3,') ~= nil, 'an answer from before the move does not undo it')
    drain(W, 3)
    check(W.said('!squad order', before + 1) == 1 and has(last(W, '!squad order'), 'order 12,2,1,3,4,5,6,7,8,9,10,11,13'), 'two clicks, one line: ' .. tostring(last(W, '!squad order')))
    check(#last(W, '!squad order') < 120, 'it fits a chat line')
    W.clock = W.clock + 10
    answer(W, 18, { order = '3,2,1,' }); W.frame()
    check(arranged(W):match('^3,2,1,4,') ~= nil, 'later the server\'s order counts')
    W.clicks['##arrup3'] = true; W.frame(); W.frame()
    check(arranged(W):match('^3,2,1,4,') ~= nil, 'the first one cannot go up')
    W.clicks['##smarrreset'] = true; W.frame(); drain(W, 2)
    check(last(W, '!squad order') == '/say !squad order reset' and arranged(W):match('^1,2,3,') ~= nil, 'Slot order')
    W.clicks['##smarrange'] = true; W.frame(); W.frame()
    check(cards(W) == '1,2,3,4,5,6', 'Done: the cards again')
    check(#W.over == 0, 'nothing beyond the edge: ' .. tostring(W.over[1]))
    W.close()
end

section('drag & drop on the cards')
do
    -- each card is 100 high on the screen, the list is at 0-600 with a width of 600; the page buttons stand at y -50
    local W = LIB.world()
    local im, M = package.loaded['imgui'], { x = 0, y = 0, down = false, click = false, item = false }
    local y, id, last, scroll = 0, {}, '', 0
    local begin, beginChild, endChild, btn = im.Begin, im.BeginChild, im.EndChild, im.Button
    local flags = {}
    function im.Begin(...) y, id = 0, {} return begin(...) end
    function im.BeginChild(i, s, f, w) id[#id + 1] = i; flags[i] = w; return beginChild(i, s, f, w) end
    function im.EndChild() local i = table.remove(id); if i:find('^##sm_mate') then y = y + 100 end return endChild() end
    function im.Button(l, s) last = l return btn(l, s) end
    function im.GetCursorScreenPos() return 0, y end
    function im.GetMousePos() return M.x, M.y end
    function im.IsMouseDown() return M.down end
    function im.IsMouseClicked() return M.click end
    function im.IsAnyItemHovered() return M.item end
    function im.IsWindowHovered() local s = tostring(id[#id]):find('^##sm_mate') and y or nil return s ~= nil and M.y >= s and M.y < s + 100 end
    function im.GetWindowPos() return 0, 0 end
    function im.GetWindowHeight() return 600 end
    function im.GetWindowWidth() return 620 end
    function im.GetScrollY() return scroll end
    function im.SetScrollY(v) scroll = v end
    function im.GetItemRectMin() return last:find('smpagenext') and 50 or 0, -60 end
    function im.GetItemRectMax() return last:find('smpagenext') and 80 or 30, -40 end
    local function press(py, item) M.x, M.y, M.down, M.click, M.item = 300, py, true, true, item == true; W.frame(); M.click, M.item = false, false end
    local function move(px, py) M.x, M.y = px, py; W.frame() end
    local function drop() M.down = false; W.frame() end
    W.command('/menu squad'); answer(W, 18); W.frame()
    check(flags['##sm_mate1'] % 8 >= 4, 'the card does not move the menu window')
    press(350); local rects = #W.rects; move(300, 110)
    check(cards(W) == '1,2,3,4,5,6' and #W.rects > 0, 'card 4 held over card 2: a line shows the place, the list stands still')
    check(W.tips[#W.tips] == 'Mate4' or has(table.concat(W.tips, '|'), 'Mate4'), 'its name goes with the mouse')
    check(W.said('!squad order') == 0, 'nothing is sent while it is held')
    drop(); W.frame()
    check(cards(W) == '1,4,2,3,5,6', 'let go: it stands there: ' .. cards(W))
    drain(W, 3)
    check(W.said('!squad order') == 1 and has(last and W.sent[#W.sent] and table.concat(W.sent, ';'), 'order 1,4,2,3,5,6,7,'), 'and the order is sent once')
    answer(W, 18, { order = '1,4,2,3,5,6,' }); W.clock = W.clock + 10; W.frame()
    local n = W.said('!squad order')
    press(50); move(300, 590); drop(); W.frame()
    check(cards(W) == '4,2,3,5,6,1', 'down to the end of the page: ' .. cards(W))
    drain(W, 3); n = W.said('!squad order')
    press(150, true); move(300, 160); drop(); drain(W, 2)
    check(W.said('!squad order') == n, 'a button pressed with a small move: no drag')
    for _, c in ipairs({ { 150, 60, '2,4,3,5,6,1' }, { 150, 10, '4,2,3,5,6,1' }, { 50, 110, '2,4,3,5,6,1' }, { 50, 190, '4,2,3,5,6,1' } }) do
        press(c[1]); move(300, c[2]); drop(); W.frame()
        check(cards(W) == c[3], 'on any part of the card next to it (' .. c[2] .. '): they change places: ' .. cards(W))
    end
    press(150, true); move(300, 60); drop(); W.frame()
    check(cards(W) == '2,4,3,5,6,1', 'taken by a button: ' .. cards(W))
    press(150); move(300, 10); drop(); W.frame(); drain(W, 3); n = W.said('!squad order')
    press(150); move(302, 152); drop(); drain(W, 2)
    check(W.said('!squad order') == n, 'a click without moving: nothing')
    press(150); move(300, 180); drop(); drain(W, 2)
    check(W.said('!squad order') == n, 'let go where it was: nothing')
    press(150); move(300, 900); drop(); drain(W, 2)
    check(W.said('!squad order') == n, 'let go outside the list: nothing')
    press(150); move(300, 595); check(scroll > 0, 'held at the lower edge: the list scrolls'); move(300, 900); drop(); drain(W, 2)
    press(150); move(60, -50); W.frame()
    check(has(cards(W), '4,2,3'), 'just over ">": not yet')
    W.frame(0.6); W.frame()
    check(has(cards(W), '7,8,9') and W.text('Page 2 of 3'), 'held over ">": the next page')
    move(300, 110); drop(); W.frame()
    check(cards(W) == '2,8,9,10,11,12', 'and let go there, after 7 (which is the last one of page 1 now): ' .. cards(W))
    press(150); move(300, 450); W.command('/menu'); W.frame(2); M.down = false; W.command('/menu squad'); W.frame(2); drain(W, 2)
    check(cards(W) == '2,8,9,10,11,12', 'the menu shut while one was held: nothing is moved')
    press(350); move(300, 10); drop(); W.frame()
    check(cards(W) == '10,2,8,9,11,12', 'to the top of the page: ' .. cards(W))
    drain(W, 3); M.x, M.y = 0, 0
    W.clicks['##smpageprev'] = true; W.frame(); W.frame()
    check(cards(W) == '4,3,5,6,1,7', 'page 1 again: ' .. cards(W))
    press(50); move(60, -50); W.frame(); W.frame(0.6); W.frame(); move(300, 10); drop(); W.frame()
    check(cards(W) == '3,5,6,1,7,4' and W.text('Page 1 of 3'), 'from page 1 to the very top of page 2 is the end of page 1: that page is shown: ' .. cards(W))
    check(W.begins == W.ends and W.colors == 0 and W.vars == 0, 'the stacks are right')
    for _, pr in ipairs(W.prints) do check(not has(pr, 'problem'), 'no error: ' .. pr) end
    W.close()
end
section('the answer to a menu order stays out of the chat log')
do
    local W = open(4)
    local DONE = '"Call all" order: Mate2, Mate1, Mate3, Mate4. Dismiss and call everyone to use it now.'
    local function hidden(text) local e = { message = text, blocked = false } W.handlers.text_in(e) return e.blocked == true end
    check(not hidden(DONE), 'an order typed by hand: its answer is shown')
    W.clicks['##smarrange'] = true; W.frame(); W.frame(); W.clicks['##arrdown1'] = true; W.frame()
    check(not hidden('The "call all" order could not be saved. Try again.'), 'a failed one is always shown')
    check(hidden(DONE), 'moved in the menu: hidden, also while the next one waits')
    drain(W, 3)
    check(hidden(DONE) and hidden('"Call all" brings your mates out in slot order again.'), 'and after it went out')
    W.frame(6)
    check(not hidden(DONE), 'typed by hand later: shown again')
    W.close()
end
section('Call all marks who the server will bring')
do
    local W = open(18, { order = '9,8,7,', out = { [1] = true, [2] = true } })
    W.clicks['##callall'] = true; W.frame(); W.frame()
    local calling = {}
    for _, b in ipairs(W.buttons) do calling[#calling + 1] = b:match('^Call##call(%d+)$') end
    local n = 0
    for _, e in ipairs(W.texts) do if e.text == 'Calling...' then n = n + 1 end end
    check(n == 3, 'two are out: three more are being called, 9, 8 and 7 (' .. n .. ')')
    W.close()
end

section('presets')
do
    local two = { '1|Exp party|1:WAR/MNK,2:WHM,12:BRD/WHM', '3|NM|-' }
    local W = open(18, { out = { [1] = true, [4] = true }, presets = two })
    check(W.button('Exp party##preset1') and W.button('NM##preset3') and W.button('Edit##presetedit'), 'a button for each, and Edit')
    W.hover = true; W.frame(); local tip = table.concat(W.tips, '\n'); W.hover = false
    check(has(tip, 'Mate1 WAR/MNK, Mate2 WHM, Mate12 BRD/WHM') and has(tip, 'its mates were deleted'), 'the tooltip says who')
    W.clicks['##preset1'] = true; W.frame(); W.frame()
    local n = 0
    for _, e in ipairs(W.texts) do if e.text == 'Calling...' then n = n + 1 end end
    check(n == 1, 'the one on this page that is away is being called')
    W.clicks['##preset1'] = true; W.frame(); drain(W, 6)
    check(W.said('!squad preset call 1') == 1, 'a second click at once does nothing')
    W.clicks['##presetedit'] = true; W.frame(); W.frame()
    check(W.button('Save the 2 that are out##presetnew') and not W.text('presets is the most'), 'Edit: save who is out')
    W.inputs['##smpresetname'] = 'My new|name that is long'; W.frame(); W.inputs['##smpresetname'] = nil
    W.clicks['##presetnew'] = true; W.frame(); drain(W, 2)
    check(last(W, 'preset save') == '/say !squad preset save 2 My newname that', 'in the first free place, the name cleaned and cut: ' .. tostring(last(W, 'preset save')))
    W.clicks['##presetdel3'] = true; W.frame(); drain(W, 1)
    check(W.said('preset delete') == 0 and W.button('Sure?##presetdel3'), 'Delete asks first')
    W.clicks['##presetdel3'] = true; W.frame(); drain(W, 2)
    check(last(W, 'preset delete') == '/say !squad preset delete 3', 'the second click deletes')
    W.clicks['##presetover1'] = true; W.frame(); W.clock = W.clock + 6; W.clicks['##presetover1'] = true; W.frame(); drain(W, 1)
    check(W.said('preset save 1') == 0, 'Save over: two clicks far apart do nothing')
    W.clicks['##presetname1'] = true; W.frame(); drain(W, 1)
    check(W.said('preset name') == 0, 'Rename without a name does nothing')
    W.inputs['##smpresetname'] = 'Kirin'; W.frame(); W.inputs['##smpresetname'] = nil
    W.clicks['##presetname1'] = true; W.frame(); drain(W, 2)
    check(last(W, 'preset name') == '/say !squad preset name 1 Kirin', 'Rename')
    check(#W.over == 0, 'nothing beyond the edge: ' .. tostring(W.over[1]))
    check(W.begins == W.ends and W.colors == 0 and W.vars == 0, 'the stacks are right')
    W.close()
    W = open(3, { presets = {} })
    check(W.button('New preset##presetedit') ~= nil, 'none yet: New preset')
    W.clicks['##presetedit'] = true; W.frame(); W.frame()
    check(W.button('Save##presetnew') ~= nil, 'nobody out: Save is there, greyed')
    W.clicks['##presetnew'] = true; W.frame(); drain(W, 1)
    check(W.said('preset save') == 0, 'and does nothing')
    answer(W, 3, { presets = { '1|a|1:WAR', '2|b|1:WAR', '3|c|1:WAR', '4|d|1:WAR', '5|e|1:WAR' } }); W.frame()
    check(W.text('5 presets is the most'), 'five: no place for another')
    W.close()
end

section('the option')
do
    local W = open(18)
    W.clicks['##smoptions'] = true; W.clicks['##options'] = true; W.frame(); W.frame()
    local shown = W.combos['##smpage']
    check(shown == '6', 'Options: Mates on a page, 6 at first (' .. tostring(shown) .. ')')
    W.openCombo, W.pick = '##smpage', '5'; W.frame(); W.openCombo, W.pick = nil, nil; W.frame(); W.frame(1.5); W.frame(1.5)
    check(W.text('Page 1 of 4') and has(W.cfg(), 'mates_page=5'), 'a pick is used at once and kept')
    W.close()
end

io.write(string.format('\npassed %d, failed %d\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
