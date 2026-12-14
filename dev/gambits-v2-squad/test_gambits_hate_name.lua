-- Gambits 0.4.40: the conditions "My hate", "Enemy name" and "Enemy move" (server cap hatename1). No game, no Ashita.
--   luajit test_gambits_hate_name.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
-- The stand-ins (server, editor, window) are the first section of test_gambits_rule_status.lua beside this file.
local here = (arg[0] or ''):match('^(.*)[/\\][^/\\]*$') or '.'
local f = assert(io.open(here .. '/test_gambits_rule_status.lua', 'rb'))
local base = f:read('*a'):gsub('\r\n', '\n')
f:close()
local cut = assert(base:find('\n%-%- =+ the member out'), 'test_gambits_rule_status.lua: the first section was not found')
local body = [==[
local function catalog(flags) n = n + 1; return parsed(run('catm ' .. n .. ' 1 ' .. flags)) end

section('the catalog')
SquadHateNameEngine = nil
check(not catalog('jmfsohgw').conds.HATE_LT, 'an older map server does not offer them')
SquadHateNameEngine = function() return 1 end
local cat, why = catalog('jmfsohgw')
check(cat ~= nil, 'the catalog parses: ' .. tostring(why))
check(cat.conds.HATE_LT and cat.conds.HATE_LT.kind == 'r' and cat.conds.HATE_LT.lo == 1 and cat.conds.HATE_LT.hi == 100, 'my hate: 1-100')
check(cat.conds.ENEMY_NAMED.kind == 'w' and cat.conds.NOT_ENEMY_NAMED.kind == 'w' and cat.conds.ENEMY_MOVE.kind == 'w', 'names: kind w')
local old = catalog('jmfsohg')
check(old ~= nil and old.conds.HATE_LT == nil and old.conds.ENEMY_NAMED == nil, 'an older editor is not sent what it cannot read')
local hello = table.concat(run('hello 1'), ' ') .. ' ' .. table.concat(run('caps 2'), ' ')
check(hello:find('hatename1', 1, true) ~= nil, 'the server says hatename1')
do -- every capability there is: no line may pass the limit of one chat line (the reply is then an error and the editor loses them all)
    local was = {}
    for name in readAll(LUA_DIR .. '/squad_rulesets.lua'):gmatch("'(Squad%w+)'") do
        if rawget(_G, name) == nil then was[#was + 1] = name; rawset(_G, name, function() return 1 end) end
    end
    local lines, caps = run('hello 3'), 0
    for _, l in ipairs(lines) do
        if l:find('|caps|', 1, true) then caps = caps + 1 end
        check(#l <= 140 and not l:find('|err|', 1, true), #l .. ' bytes: ' .. l)
    end
    check(caps == 2 and #was > 5, 'both capability lines, with ' .. #was .. ' more functions on')
    for _, name in ipairs(was) do rawset(_G, name, nil) end
end

section('names')
for text, want in pairs({ ["Selh'teus"] = 'SELHTEUS', ['goblin thug'] = 'GOBLIN_THUG', ['  Maat '] = 'MAAT', ['Self-Destruct'] = 'SELF_DESTRUCT', [''] = '' }) do
    check(M.plain_name(text) == want and R.plainName(text) == want, 'plain name, editor and server: ' .. text)
end
local monsters, isMonster = M.enemy_names('monsters')
local moves, isMove = M.enemy_names('moves')
check(#monsters > 5000 and #moves > 1500, 'the lists are there: ' .. #monsters .. ' / ' .. #moves)
local bad = 0
for _, list in ipairs({ monsters, moves }) do for _, name in ipairs(list) do if not R.isPlainName(name) then bad = bad + 1 end end end
check(bad == 0, 'the server takes every name of the lists: ' .. bad)
check(isMonster.MAAT and isMove.HUNDRED_FISTS and not isMonster.HUNDRED_FISTS, 'a monster and a move')
local found, total = M.name_matches('monsters', 'GOBLIN')
check(#found == M.NAME_MATCHES and total > #found and found[1]:find('^GOBLIN') ~= nil, 'a wide search: the first ones, and how many there are')
found, total = M.name_matches('moves', 'DRED_FIS')
check(total == 1 and found[1] == 'HUNDRED_FISTS', 'any part of the name')
check(#M.name_matches('monsters', '') == 0 and #M.name_matches('monsters', 'ZZZQ') == 0, 'nothing typed, nothing found')

section('rules: text, checks, the server\'s answer, share codes')
local function full(cond, value) return { on = true, target = 'SELF', cond = cond, arg = value, kind = 'ja', name = 'DODGE' } end
check(M.cond_text('HATE_LT', '80', cat) == 'My hate below 80%', M.cond_text('HATE_LT', '80', cat))
check(M.cond_text('ENEMY_NAMED', 'GOBLIN_THUG', cat) == 'Enemy is Goblin Thug', M.cond_text('ENEMY_NAMED', 'GOBLIN_THUG', cat))
check(M.cond_text('ENEMY_MOVE', 'HUNDRED_FISTS', cat) == 'Enemy move: Hundred Fists', M.cond_text('ENEMY_MOVE', 'HUNDRED_FISTS', cat))
check(M.cond_short('HATE_GTE', '80', cat) == 'My hate >= 80%' and M.cond_short('ENEMY_MOVE', 'HUNDRED_FISTS', cat) == 'Uses Hundred Fists'
    and M.cond_short('NOT_ENEMY_NAMED', 'MAAT', cat) == 'Not Maat', 'the short line')
for _, c in ipairs({ { 'HATE_LT', '80' }, { 'HATE_GTE', '100' }, { 'ENEMY_NAMED', 'MAAT' }, { 'NOT_ENEMY_NAMED', '1ST_LEGIONNAIRE' }, { 'ENEMY_MOVE', '1000_NEEDLES' } }) do
    local row = full(c[1], c[2])
    check(M.check_draft({ name = 'X', job = 'MNK', rules = { row } }, cat) == nil, c[1] .. ': the editor\'s check - ' .. tostring(M.check_draft({ name = 'X', job = 'MNK', rules = { row } }, cat)))
    local wire = M.encode_rule(row)
    local rule_, e = G.decodeRule(wire, 1)
    local problems = rule_ and R.setProblems({ format = R.SET_FORMAT, version = R.VERSION, id = 'x', name = 'X', job = 'MNK', num = 1, rules = { rule_ } }) or {}
    check(rule_ ~= nil and #problems == 0, c[1] .. ': the server reads it - ' .. tostring(e or problems[1]) .. ' ' .. wire)
    local back = rule_ and M.decode_rule(G.encodeRule(rule_, 1))
    check(back and back.cond == c[1] and back.arg == c[2], c[1] .. ': and it comes back as it was')
end
for _, c in ipairs({ { 'HATE_LT', '0' }, { 'HATE_LT', '101' }, { 'ENEMY_NAMED', nil }, { 'ENEMY_NAMED', '123' }, { 'ENEMY_MOVE', 'hundred' }, { 'ENEMY_MOVE', string.rep('A', 41) } }) do
    check(M.check_draft({ name = 'X', job = 'MNK', rules = { full(c[1], c[2]) } }, cat) ~= nil, 'refused: ' .. c[1] .. ' ' .. tostring(c[2]))
end
check(M.NAME_MAX == 24 and M.ENEMY_NAME_MAX == 40, 'a Rule Set\'s own name is still at most 24 characters (the server\'s limit), an enemy\'s 40')
local SC = dofile(ADDON_DIR .. '/share_code.lua')
local give = SC.encode or SC.export
if give then
    local ok, code = pcall(give, { job = 'MNK', name = 'X', rules = { full('ENEMY_MOVE', 'HUNDRED_FISTS'), full('HATE_LT', '80') } })
    local take = SC.decode or SC.import
    local ok2, set = pcall(take, ok and code or '')
    check(ok and type(code) == 'string' and ok2 and type(set) == 'table' and set.rules[1].cond == 'ENEMY_MOVE' and set.rules[1].arg == 'HUNDRED_FISTS'
        and set.rules[2].cond == 'HATE_LT' and tostring(set.rules[2].arg) == '80', 'a share code keeps them - ' .. tostring(code) .. ' ' .. tostring(set))
    -- every one of them, in any of the four places, needs format 8, so an older Gambits asks for an update
    for _, c in ipairs({ 'HATE_LT', 'HATE_GTE', 'ENEMY_NAMED', 'NOT_ENEMY_NAMED', 'ENEMY_MOVE' }) do
        for place, key in ipairs({ 'cond', 'cond2', 'cond3', 'cond4' }) do
            local r = { on = true, target = 'SELF', kind = 'ja', name = 'DODGE' }
            for i = 1, place do r[i == 1 and 'cond' or 'cond' .. i] = 'ALWAYS' end
            local argKey = place == 1 and 'arg' or 'arg' .. place
            r[key], r[argKey] = c, string.sub(c, 1, 4) == 'HATE' and '80' or 'MAAT'
            local made = give({ job = 'MNK', name = 'X', rules = { r } })
            local back = made and take(made)
            check(made and made:sub(1, 3) == 'GS8' and back and back.rules[1][key] == c and back.rules[1][argKey] == r[argKey],
                c .. ' as ' .. key .. ': format 8 - ' .. tostring(made))
        end
    end
    local plain = give({ job = 'MNK', name = 'X', rules = { { on = true, target = 'SELF', cond = 'HPP_LT', arg = '50', kind = 'ja', name = 'DODGE' } } })
    check(plain and plain:sub(1, 3) == 'GS1', 'a set without them keeps its older format')
else
    check(false, 'share_code.lua: no encode function found')
end

section('what the mate\'s enemy is doing, for a rule on anyone')
local serverWas, engineWas = S.server, SquadCondSubjectEngine
SquadCondSubjectEngine = function() return 1 end
S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { live = true, subj = true } }
for _, c in ipairs({ 'CASTING_MA', 'READYING_WS', 'READYING_MS', 'READYING_JA' }) do
    for _, target in ipairs({ 'SELF', 'PARTY', 'TARGET' }) do
        local row = { on = true, target = target, cond = c, of1 = 'ENEMY', kind = target == 'SELF' and 'ja' or 'spell', name = target == 'SELF' and 'DODGE' or 'CURE' }
        if target == 'TARGET' then row.name = 'STONE' end
        local why_ = M.check_draft({ name = 'X', job = 'MNK', rules = { row } }, nil)
        check(why_ == nil, c .. ' of its enemy, target ' .. target .. ': the editor\'s check - ' .. tostring(why_))
        local rule_, e = G.decodeRule(M.encode_rule(row), 1)
        check(rule_ ~= nil, '  the server reads it - ' .. tostring(e))
        local problems = rule_ and R.setProblems({ format = R.SET_FORMAT, version = R.VERSION, id = 'x', name = 'X', job = 'MNK', num = 1, rules = { rule_ } }) or { 'not read' }
        check(#problems == 0, '  and takes it - ' .. tostring(problems[1]))
    end
    for _, of in ipairs({ 'SELF', false }) do
        local row = { on = true, target = 'SELF', cond = c, of1 = of or nil, kind = 'ja', name = 'DODGE' }
        check(tostring(M.check_draft({ name = 'X', job = 'MNK', rules = { row } }, nil)):find('needs the target Enemy', 1, true) ~= nil, c .. ' of ' .. tostring(of) .. ' is still refused')
    end
end
S.server, SquadCondSubjectEngine = serverWas, engineWas

section('the window')
local function draw(g, r)
    api.imgui = g
    M._draw.condition_editor(r, 1, cat, 100)
    check(balanced(g) and #g.errors == 0, 'the window stays balanced')
end
local function fresh(r) setup(fakeGui(), 1, { num = 3, rev = '1', job = 'RDM', name = 'X', flags = 'o', rules = { r } }); S.cat = cat; S.nameTyped = nil end
local r = { on = true, target = 'SELF', kind = 'ja', name = 'DODGE' }
fresh(r)
M.set_condition(r, 1, 'HATE_LT', cat)
check(r.arg == '80', '"My hate" starts at 80%')
draw(fakeGui(), r)
M.set_condition(r, 1, 'ENEMY_MOVE', cat)
check(r.arg == nil, '"Enemy move" starts empty')
local g = fakeGui()
draw(g, r)
check(hasText(g, 'needs the name of a move'), 'and says what it needs')
g = fakeGui()
g.typed['##gsq-name1'] = 'hundred '
draw(g, r)
check(r.arg == 'HUNDRED' and S.nameTyped[1].text == 'hundred ', 'typing: the rule holds the plain name, the field what was typed')
check(logHas(g, 'combo ##gsq-names1'), 'the names that match are offered')
check(hasText(g, 'not a known name'), 'half a name is marked')
g = fakeGui({ combos = { ['##gsq-names1'] = true } })
g.picks['##gsq-names1'] = 'Hundred Fists'
draw(g, r)
check(r.arg == 'HUNDRED_FISTS', 'picked in the list: ' .. tostring(r.arg))
g = fakeGui()
draw(g, r)
check(not hasText(g, 'not a known name') and not hasText(g, 'needs'), 'a whole name: nothing to say')
M.set_condition(r, 1, 'ENEMY_NAMED', cat)
check(r.arg == nil, 'a move\'s name is not kept as a monster\'s')
g = fakeGui()
g.typed['##gsq-name1'] = 'Maat'
draw(g, r)
check(r.arg == 'MAAT' and not hasText(g, 'not a known name'), 'a whole name typed is enough')
M.set_condition(r, 1, 'NOT_ENEMY_NAMED', cat)
check(r.arg == 'MAAT', '"is not" keeps the name')

section('what it asks the server for')
local function asked(caps)
    sent = {}
    fresh(r)
    S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = caps }
    S.cat, S.catJob, S.catCache = nil, nil, nil
    require('transport').reset()
    M.load_catalog_for(MATES[1])
    for _ = 1, 5 do clock = clock + 1; M.tick() end
    for _, l in ipairs(sent) do local w = l:match('catm %d+ %d+ (%w+)') if w then return w end end
end
do
    check(asked({ ecosys = true, healer1 = true, pet1 = true, hatename1 = true }) == 'jmfsohgw', 'a server with them')
    check(asked({ ecosys = true, healer1 = true, pet1 = true }) == 'jmfsohg', 'a server without')
end

print(string.format('\n%d checks passed, %d failed', passed, failed))
os.exit(failed == 0 and 0 or 1)
]==]
local chunk = assert((loadstring or load)(base:sub(1, cut) .. '\n' .. body, '@test_gambits_hate_name.lua'))
chunk(...)
