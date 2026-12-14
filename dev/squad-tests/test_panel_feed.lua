-- The short answers to !squad panel (2026-12-13, servermenu 1.78): panel_feed.lua, the Squads menu, the EXP box and squadtrade.
-- SIMULATION: the real add-ons with stand-ins (test_squad_menu_ui.lua). Not a gameplay test.
--   luajit test_panel_feed.lua [<server>/modules/custom/lua]   (with it: the server's own squad_panel_diff.lua makes the answers)
local HERE = (arg and arg[0] and arg[0]:match('^(.*)[/\\][^/\\]*$')) or '.'
local SERVER = arg and arg[1]
rawset(_G, 'SQUAD_MENU_UI_LIB', true)
arg = { [0] = HERE .. '/test_squad_menu_ui.lua' }
local LIB = assert(loadfile(HERE .. '/test_squad_menu_ui.lua'))()
local passed, failed = 0, 0
local function check(c, label) if c then passed = passed + 1 else failed = failed + 1 io.write('FAIL: ', label, '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function slurp(p) local f = assert(io.open(p, 'rb')) local s = f:read('*a') f:close() return s end
local SRC = HERE .. '/../../addons-src/'
local F = dofile(SRC .. 'servermenu/panel_feed.lua')
local function same(a, b) return table.concat(a or {}, '\n') == table.concat(b or {}, '\n') end

section('the copies')
for _, d in ipairs({ 'squadexp', 'squadtrade' }) do
    check(slurp(SRC .. d .. '/panel_feed.lua') == slurp(SRC .. 'servermenu/panel_feed.lua'), d .. ' has the same file')
end

section('reading')
do
    local f = F.new()
    local function feed(...) local last for _, p in ipairs({ ... }) do last = f:take(p) end return last end
    check(f:word() == 'k0' and f:take('engage|0') == nil and f:take('end') == nil and f:word() == 'k0', 'an ordinary answer is left alone')
    check(#feed('full|7|3') == 0 and f:take('a') == nil and f:take('b') == nil and f:take('c') == nil and f:take('end') == nil, 'a whole answer is read as always')
    check(f:word() == 'k7', 'and kept')
    local out = feed('dlt|7|8|1,+1,3', 'd|B', 'dend|8|1')
    check(same(out, { 'a', 'B', 'c', 'end' }) and f:word() == 'k8' and not f.lost, 'a short one is the whole one it stands for')
    out = feed('dlt|8|9|1-3', 'dend|9|0')
    check(same(out, { 'a', 'B', 'c', 'end' }) and f:word() == 'k9', 'nothing changed')
    check(f:take('campst|1|0|wait|0|0|0') == nil, 'a line the server sends by itself goes through')
    check(#feed('dlt|9|10|1,+2', 'd|X', 'dend|10|2') == 0 and f.lost and f:word() == 'k0', 'a lost line: nothing is shown, the next ask is for everything')
    feed('full|11|2', 'a', 'end')
    check(f:word() == 'k0' and not f.lost, 'a whole answer with a lost line is not kept')
    feed('full|12|2', 'a', 'b', 'end')
    check(#feed('dlt|5|13|1-2', 'dend|13|0') == 0 and f.lost, 'the changes to an answer it never had')
    feed('full|14|2', 'a', 'b', 'end')
    check(feed('dlt|14|15|1-9', 'dend|15|0') ~= nil and f.lost, 'a map beyond the old answer')
end

-- the answers: the server's file when it is given, else the same thing in a few lines
local sent = {}
local world = { mates = {}, cap3 = 'perjob,panelpage,presets1,paneldiff' }
local function lines(page)
    local out = {}
    if page ~= 'all' then out[1] = 'page|' .. page end
    for i, m in ipairs(world.mates) do
        out[#out + 1] = string.format('%d|%s|%s|%d|MNK|30|auto|balanced|%d|15', i, m.name, m.job, m.level, m.out and 1 or 0)
        out[#out + 1] = string.format('rs|%d|%s|-|%d|Set %d|%d|Set %d|0|0|WAR', i, m.out and 'set' or 'off', m.out and 1 or 0, m.set, 1, m.set)
        out[#out + 1] = string.format('delay|%d|0', i)
        out[#out + 1] = string.format('opt|%d|0|1000|-|1|-', i)
    end
    out[#out + 1] = 'engage|0'; out[#out + 1] = 'adv|0|1|-'; out[#out + 1] = 'cap|reapply1'; out[#out + 1] = 'cap3|' .. world.cap3
    return out
end
xi = { squad = {} }
local D = SERVER and dofile(SERVER .. '/squad_panel_diff.lua') or nil
local player = { getID = function() return 1 end, printToPlayer = function(_, t) sent[#sent + 1] = t end }
local held, lastId
local function serve(command)
    local page, word = command:match('^/say !squad panel ?(%S*) ?(%S*)$')
    if page == nil then return nil end
    sent = {}
    local whole = lines(page ~= '' and page or 'all')
    local function plain(f) for _, l in ipairs(whole) do f('squadpanel:' .. l) end f('squadpanel:end') end
    if word == '' then plain(function(t) sent[#sent + 1] = t end) return sent end
    if D then
        D.answer(player, page, D.holds(word), function() plain(function(t) xi.squad.panelTake(player, t) end) end)
        return sent
    end
    lastId = (lastId or 100) + 1
    if held and word == 'k' .. held.id and held.page == page and #held.lines == #whole then
        local map, fresh = {}, {}
        for i, l in ipairs(whole) do if held.lines[i] == l then map[i] = tostring(i) else map[i] = '+1'; fresh[#fresh + 1] = l end end
        sent[1] = string.format('squadpanel:dlt|%d|%d|%s', held.id, lastId, table.concat(map, ','))
        for _, l in ipairs(fresh) do sent[#sent + 1] = 'squadpanel:d|' .. l end
        sent[#sent + 1] = string.format('squadpanel:dend|%d|%d', lastId, #fresh)
    else
        sent[1] = string.format('squadpanel:full|%d|%d', lastId, #whole)
        plain(function(t) sent[#sent + 1] = t end)
    end
    held = { id = lastId, page = page, lines = whole }
    return sent
end

section('the Squads menu')
do
    for i = 1, 4 do world.mates[i] = { name = 'Mate' .. i, job = 'WAR', level = 60, set = i, out = i == 1 } end
    local W = LIB.world(); W.command('/menu squad')
    local seen, asks, got = 0, {}, {}
    local lose
    local function run(seconds)
        local t = 0
        while t < seconds do
            W.frame(0.5); t = t + 0.5
            while seen < #W.sent do
                seen = seen + 1
                local answer = serve(W.sent[seen])
                if answer then
                    asks[#asks + 1], got[#got + 1] = W.sent[seen], #answer
                    for i, l in ipairs(answer) do if not (lose and l:find(lose, 1, true)) then W.line(l) end end
                    lose = nil
                end
            end
        end
        W.frame()
    end
    run(20); run(20)
    check(asks[1] == '/say !squad panel', 'the first ask, before the server has said what it can: ' .. tostring(asks[1]))
    check(asks[2] == '/say !squad panel all k0', 'then for everything with a number: ' .. tostring(asks[2]))
    run(20)
    check(tostring(asks[3]):match('^/say !squad panel all k[1-9]%d*$') ~= nil and got[3] == 2, 'then only for what changed, two lines: ' .. tostring(asks[3]) .. ' / ' .. tostring(got[3]))
    check(W.button('Dismiss##dismiss1') ~= nil and W.button('Dismiss##dismiss2') == nil, 'mate 1 is out, 2 is not')
    world.mates[2].out = true
    run(16)
    check(got[#got] == 4 and W.button('Dismiss##dismiss2') ~= nil, 'mate 2 came out: four lines, and the card says so: ' .. got[#got])
    local n = #asks
    world.mates[3].out = true; lose = 'd|3|Mate3'
    run(20)
    check(asks[n + 2] == '/say !squad panel all k0' and W.button('Dismiss##dismiss3') ~= nil, 'a lost line: asked again for everything at once: ' .. tostring(asks[n + 2]))
    world.mates[5] = { name = 'Mate5', job = 'WHM', level = 5, set = 5 }
    run(32)
    check(W.text('Mate5') ~= nil, 'a new mate is there')
    world.cap3 = 'perjob'
    run(40)
    check(asks[#asks] == '/say !squad panel', 'a server that no longer says it can: the plain ask: ' .. asks[#asks])
    W.close()
end

section('the EXP box')
do
    local H, out, clock = {}, {}, 100
    local im = setmetatable({}, { __index = function() return function() return nil end end })
    package.loaded.imgui, package.loaded.common, package.loaded.panel_feed = im, true, F
    ashita = { events = { register = function(n, _, f) H[n] = f end }, time = { get_tick64 = function() return clock * 1000 end }, fs = {} }
    local party = { GetMemberName = function() return 'Testchar' end, GetMemberServerId = function() return 1 end }
    local any = setmetatable({}, { __index = function() return function() return 2 end end })
    AshitaCore = { GetInstallPath = function() return os.tmpname() .. '/' end, GetChatManager = function() return { QueueCommand = function(_, _, c) out[#out + 1] = c end, IsInputOpen = function() return 0 end } end,
        GetMemoryManager = function() return { GetParty = function() return party end, GetPlayer = function() return { GetLoginStatus = function() return 2 end, GetIsZoning = function() return 0 end } end } end,
        GetResourceManager = function() return any end }
    addon = {}
    local realPrint = print
    print = function() end
    assert(loadfile(SRC .. 'squadexp/squadexp.lua'))()
    world.cap3 = 'paneldiff'
    local seen, asks, got = 0, {}, {}
    for _ = 1, 400 do
        clock = clock + 0.5
        H.d3d_present()
        while seen < #out do
            seen = seen + 1
            local answer = serve(out[seen])
            if answer then
                asks[#asks + 1], got[#got + 1] = out[seen], #answer
                for _, l in ipairs(answer) do H.text_in({ message = l, blocked = false }) end
            end
        end
    end
    print = realPrint
    check(#asks >= 4 and asks[1] == '/say !squad panel' and asks[2]:match('^/say !squad panel all k%d+$') ~= nil, 'it asks in the short way too: ' .. tostring(asks[2]))
    check(got[#got] == 2, 'and gets two lines when nothing changed: ' .. tostring(got[#got]))
    local sheets = {}
    for _, c in ipairs(out) do local s = c:match('^/say !squad sheet (%d+) exp') if s then sheets[s] = true end end
    check(sheets['1'] and sheets['5'], 'it still knows every mate')
end

io.write(string.format('\n%d checks passed, %d failed%s\n', passed, failed, D and ' (with the server\'s squad_panel_diff.lua)' or ''))
os.exit(failed == 0 and 0 or 1)