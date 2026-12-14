-- Gambits 0.4.40 "Rule status" (server cap rulestat1): stand-in tests, no game, no Ashita.
--   luajit test_gambits_rule_status.lua <server>/modules/custom/lua <server>/scripts/globals/gambits.lua
--                                <server>/scripts/enum/job_ability.lua <kit>/addons-src/Gambits <work folder> <server root>
-- The editor's question goes to the server's real gambits_squad.lua (request rst) and squad_rule_notes.lua; only the map
-- server's notes (getGambitReports) are a stand-in. When it asks and when it does not, that a button never waits for it,
-- what the line under a rule says, and that nothing is shown for a set the mate does not run.
local LUA_DIR, GAMBITS, JA_ENUM, ADDON_DIR, WORK, SERVER_ROOT = arg[1], arg[2], arg[3], arg[4], arg[5], arg[6]
assert(LUA_DIR and GAMBITS and JA_ENUM and ADDON_DIR and WORK and SERVER_ROOT,
       'usage: test_gambits_rule_status.lua lua-dir gambits.lua job_ability.lua addon-dir work-dir server-root')
package.path = ADDON_DIR .. '/?.lua;' .. package.path
local passed, failed = 0, 0
local function check(c, l) if c then passed = passed + 1 else failed = failed + 1; io.write('FAIL: ', l, '\n') end end
local function section(n) io.write('\n== ', n, '\n') end
local function readAll(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local loadChunk = loadstring or load

-- ---------------------------------------------------------------- the server side, from the server's own files
dofile(GAMBITS)
xi = rawget(_G, 'xi') or {}
dofile(SERVER_ROOT .. '/scripts/enum/effect.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/mod.codegen.lua')
dofile(SERVER_ROOT .. '/scripts/enum/magic.lua')
-- (2026-12-11) the Phoenix update moved xi.magic.spell and xi.magic.spellFamily into generated files: loaded when there
for _, name in ipairs({ 'spell', 'magic_spell', 'magic_spell_family' }) do
    local chunk = loadfile(SERVER_ROOT .. '/scripts/enum/' .. name .. '.codegen.lua')
    if chunk then
        chunk()
    end
end
dofile(JA_ENUM)
xi.effectFlag = xi.effectFlag or { DISPELABLE = 1 }
xi.objType = { PC = 1, TRUST = 2 }
xi.settings = { main = { RESTRICT_CONTENT = 1, ENABLE_COP = 1, ENABLE_ROTZ = 1, ENABLE_TOAU = 1, ENABLE_WOTG = 1, ENABLE_ABYSSEA = 1,
                         ENABLE_SOA = 1 } }
SquadOwnerMerit = function() return 0 end
SquadJobExpansionEngine = function() return 1 end
SquadApplyWeaponSkills = function() return true end
GetSquadWeaponSkillIds = function() return {} end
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
do
    local src = assert(readAll(LUA_DIR .. '/squad.lua'))
    local a = assert(src:find('local function jobLevel%('))
    local b = assert(src:find('\nxi%.squad%.levelsFor = levelsFor', a))
    xi.squad = xi.squad or {}
    xi.squad.levelsFor = assert(loadChunk('local SUB_UNLOCK_LEVEL = ' .. src:match('local SUB_UNLOCK_LEVEL = (%d+)')
        .. '\n' .. src:sub(a, b) .. '\nreturn levelsFor', '=squad.lua levelsFor'))()
end
squadScrollsOn = function() return false end
GetSquadUnlocks = function() return {} end
local srv = { printed = {} }
function srv:getID() return 1 end
function srv:getCharVar() return 0 end
function srv:setCharVar() end
function srv:getLocalVar() return 0 end
function srv:setLocalVar() end
function srv:printToPlayer(text) self.printed[#self.printed + 1] = text end
function srv:getPartyWithTrusts() return {} end
function srv:getObjType() return xi.objType.PC end
local G = dofile(LUA_DIR .. '/gambits_squad.lua')
-- the squad: none of them summoned (the catalogs are made from the squad data alone)
local JOB = { WAR = 1, WHM = 3, BLM = 4, RDM = 5, THF = 6, PLD = 7, BRD = 10, NIN = 13 }
local SQUAD = {
    { slot = 1, id = 101, name = 'Mira', mjob = JOB.RDM, sjob = 0, jobs = { [JOB.RDM] = { level = 28 } } },
    { slot = 2, id = 102, name = 'Lyra', mjob = JOB.RDM, sjob = JOB.WHM, jobs = { [JOB.RDM] = { level = 28 }, [JOB.WHM] = { level = 14 } } },
    { slot = 3, id = 103, name = 'Bard', mjob = JOB.BRD, sjob = 0, jobs = { [JOB.BRD] = { level = 28 } } },
    { slot = 4, id = 104, name = 'Rook', mjob = JOB.WAR, sjob = JOB.NIN, jobs = { [JOB.WAR] = { level = 30 }, [JOB.NIN] = { level = 15 } } },
    { slot = 5, id = 105, name = 'Vex', mjob = JOB.RDM, sjob = 0, jobs = { [JOB.RDM] = { level = 75 } } },
    { slot = 6, id = 106, name = 'Kit', mjob = JOB.THF, sjob = 0, jobs = { [JOB.THF] = { level = 40 } } },
}
GetSquad = function() return SQUAD end
local function run(line) srv.printed = {}; G.handle(srv, line); return srv.printed end

-- ---------------------------------------------------------------- the editor and its catalogs
local M = dofile(ADDON_DIR .. '/squad_editor.lua')
local DATA = dofile(ADDON_DIR .. '/gambits_data.lua')
local sent, clock, prefs = {}, 100, {}
local api = { now = function() return clock end, queue_command = function(l) sent[#sent + 1] = l end, addon_data = DATA,
              get_pref = function(k) return prefs[k] end, set_pref = function(k, v) prefs[k] = v end }
M.init(api)
local S = M._S
S.server = { version = 6, maxRules = 32, maxLine = 120, maxChunks = 64 }
local function parsed(lines)
    local items, endF = {}, nil
    for _, l in ipairs(lines) do
        local ff = G.splitPlain(string.sub(l, 1, 150), '|')
        if ff[3] == 'end' then endF = ff else items[#items + 1] = ff end
    end
    return M.parse_catalog(items, endF)
end
local n = 0
local function catm(slot) n = n + 1; return assert(parsed(run('catm ' .. n .. ' ' .. slot .. ' jm')), 'catm ' .. slot) end
local function plan(job, sub) n = n + 1; return assert(parsed(run('cat ' .. n .. ' ' .. job .. (sub and (' ' .. sub) or ''))), 'cat ' .. job) end
local MATES = {
    { slot = 1, name = 'Mira', job = 'RDM', level = 28, chosen = 0, out = false },
    { slot = 2, name = 'Lyra', job = 'RDM', level = 28, sub = 'WHM', subLevel = 14, chosen = 0, out = false },
    { slot = 3, name = 'Bard', job = 'BRD', level = 28, chosen = 0, out = false },
    { slot = 4, name = 'Rook', job = 'WAR', level = 30, sub = 'NIN', subLevel = 15, chosen = 0, out = false },
    { slot = 5, name = 'Vex', job = 'RDM', level = 75, chosen = 0, out = false },
    { slot = 6, name = 'Kit', job = 'THF', level = 40, chosen = 0, out = false },
}
local CAT, PLAN = {}, {}
for i, m in ipairs(MATES) do CAT[i] = catm(m.slot); PLAN[i] = plan(m.job, m.sub) end
local function names(list) local out = {} for _, e in ipairs(list) do out[e.name] = e end return out end
local function count(t) local c = 0 for _ in pairs(t) do c = c + 1 end return c end

-- ---------------------------------------------------------------- a stand-in ImGui that logs what is drawn
local function fakeGui(opts)
    opts = opts or {}
    local g = { log = {}, tips = {}, texts = {}, formats = 0, errors = {}, depth = 0, colors = 0, ids = 0, dis = 0, tt = 0, wraps = 0,
                children = {}, clicks = {}, combos = opts.combos or {}, picks = {}, typed = {}, deact = {}, avail = opts.avail or { 1000, 560 },
                labels = {}, sizes = {} }
    g.wrapVals, g.wrappedTexts = {}, {}
    local function shown(t)
        g.texts[#g.texts + 1] = t
        if g.tt > 0 then g.tips[#g.tips + 1] = t
        else
            g.y = (g.y or 0) + 16 -- (text takes room in the window; tooltips do not)
            if g.wraps > 0 then g.wrappedTexts[#g.wrappedTexts + 1] = t end
        end
    end
    local function fmt(t) g.formats = g.formats + 1; return t end
    g.Text = function(t) shown(t) end
    g.TextUnformatted = function(t) shown(t) end
    g.TextColored = function(_, t) shown(t) end
    g.TextWrapped = function(t) shown(fmt(t)) end
    g.BulletText = function(t) shown(fmt(t)) end
    g.LabelText = function(_, t) shown(fmt(t)) end
    g.SetTooltip = function(t) g.tips[#g.tips + 1] = fmt(t) end
    g.SetItemTooltip = function(t) g.tips[#g.tips + 1] = fmt(t) end
    g.BeginTooltip = function() g.tt = g.tt + 1; return true end
    g.EndTooltip = function() g.tt = g.tt - 1 end
    g.PushTextWrapPos = function(v) g.wraps = g.wraps + 1; g.wrapVals[#g.wrapVals + 1] = { v = v, tip = g.tt > 0 } end
    if opts.fontSize then g.GetFontSize = function() return opts.fontSize end end
    g.PopTextWrapPos = function() g.wraps = g.wraps - 1 end
    g.SameLine, g.SetNextItemWidth, g.Separator, g.NewLine = function() end, function() end, function() end, function() end
    g.AlignTextToFramePadding, g.SetCursorPosX = function() end, function() end
    g.IsItemHovered = function() return opts.hover == true end
    g.GetContentRegionAvail = function() return { g.avail[1], g.avail[2] } end
    g.GetFrameHeightWithSpacing = function() return 24 end
    g.y = g.y or 0
    g.GetCursorPosY = function() return g.y end
    local function item(h) g.y = g.y + (h or 24) end
    g.Button = function(label) g.labels[#g.labels + 1] = label; item(); g.log[#g.log + 1] = 'button ' .. label
        if g.clicks[label] then g.clicks[label] = nil; return true end return false end
    g.Selectable = function(label) g.labels[#g.labels + 1] = label; item()
        local want = g.picks[g.combo or ''] if want and label:find(want, 1, true) == 1 then g.picks[g.combo] = nil; return true end
        if g.clicks[label] then g.clicks[label] = nil; return true end return false end
    g.Checkbox = function(label, t) g.labels[#g.labels + 1] = label; item(); if g.clicks[label] then g.clicks[label] = nil; t[1] = not t[1]; return true end return false end
    g.InputText = function(id, buf) item(); g.log[#g.log + 1] = 'input ' .. id
        if g.typed[id] ~= nil then buf[1] = g.typed[id]; g.typed[id] = nil; return true end return false end
    g.IsItemDeactivatedAfterEdit = (opts.noDeact ~= true) and function() local d = g.deact.now; g.deact.now = nil; return d == true end or nil
    g.InputInt = function() item(); return false end
    g.BeginCombo = function(id, preview) g.log[#g.log + 1] = 'combo ' .. id .. ' = ' .. tostring(preview); item()
        if g.combos[id] then g.combo = id; return true end return false end
    g.EndCombo = function() g.combo = nil end
    g.PushStyleColor = function() g.colors = g.colors + 1 end
    g.PopStyleColor = function(k) g.colors = g.colors - (k or 1) end
    g.PushStyleVar, g.PopStyleVar = function() end, function() end
    g.PushID = function() g.ids = g.ids + 1 end
    g.PopID = function() g.ids = g.ids - 1 end
    g.BeginChild = function(id, size) g.depth = g.depth + 1; g.children[#g.children + 1] = id; g.sizes[id] = { size[1], size[2] }
        g.log[#g.log + 1] = 'child ' .. id; return true end
    g.EndChild = function() g.depth = g.depth - 1; g.log[#g.log + 1] = 'endchild' end
    g.BeginDisabled = function() g.dis = g.dis + 1; g.log[#g.log + 1] = 'disabled' end
    g.EndDisabled = function() g.dis = g.dis - 1 end
    if opts.collapsing ~= false then
        g.SetNextItemOpen = function(v) g.nextOpen = v end
        g.CollapsingHeader = function(label) g.labels[#g.labels + 1] = label; item(); g.log[#g.log + 1] = 'header ' .. label
            local open = g.nextOpen == true
            -- (0.4.26) true: the first header drawn; a text: only the header whose label holds it (Party roles are drawn first now)
            local want = g.clicks.header
            if want == true or (type(want) == 'string' and label:find(want, 1, true) ~= nil) then g.clicks.header = nil; open = not open end
            return open end
    end
    return g
end
local function balanced(g) return g.depth == 0 and g.colors == 0 and g.ids == 0 and g.dis == 0 and g.tt == 0 and g.wraps == 0 end
local function hasLabel(g, part) for _, l in ipairs(g.labels) do if l:find(part, 1, true) then return true end end return false end
local function hasText(g, part) for _, t in ipairs(g.texts) do if tostring(t):find(part, 1, true) then return true end end return false end
local function hasTip(g, part) for _, t in ipairs(g.tips) do if tostring(t):find(part, 1, true) then return true end end return false end
local function logHas(g, part) for _, l in ipairs(g.log) do if l:find(part, 1, true) then return true end end return false end
for _, name in ipairs({ 'ImGuiCol_Text', 'ImGuiCol_Border', 'ImGuiCol_Button', 'ImGuiCol_ButtonHovered', 'ImGuiCol_Header',
    'ImGuiCol_HeaderHovered', 'ImGuiChildFlags_Borders' }) do rawset(_G, name, 1) end

local function setup(g, mateIndex, draft, sScale)
    api.imgui = g
    api.s = function(px) return px * (sScale or 1) end
    M.init(api)
    S.server = { version = 6, maxRules = 32, maxLine = 120, maxChunks = 64 }
    S.mates = {}
    for i, m in ipairs(MATES) do S.mates[i] = m end
    local m = MATES[mateIndex]
    S.mateSlot = m.slot
    S.cat, S.catJob = CAT[mateIndex], M.catalog_key(m)
    S.plan = { key = M.plan_key(m), cat = PLAN[mateIndex] }
    S.sets = { { num = 3, job = m.job, name = 'Mage 28', flags = 'o', rules = draft and #draft.rules or 1, rev = '1' },
               { num = 5, job = m.job, name = 'Mage 75 plan', flags = 'o', rules = 2, rev = '1' } }
    S.draft, S.sel, S.selectedSet = draft, draft and 1 or nil, draft and draft.num or nil
    S.ws = { slot = m.slot, data = { slot = m.slot, source = 'd', mode = 1, tp = 1000, ws = 0, engine = true, out = false }, edit = { control = 0, mode = 1, tp = 1000, ws = 0 } }
    S.message, S.progress = nil, nil
    return m
end
local function rule(target, cond, arg, cond2, arg2, kind, name)
    return { on = true, target = target, cond = cond, arg = arg, cond2 = cond2, arg2 = arg2, kind = kind, name = name }
end

-- ================================================================= the member out, with the rules of a set put in
local N = dofile(LUA_DIR .. '/squad_rule_notes.lua')
xi.squad.ruleNotes = N
local REPORTS = {}
local mob = { vars = { SQUAD_ID = 101, SQUAD_RS_LIVE = 3 } }
function mob:getID() return 9001 end
function mob:getObjType() return xi.objType.TRUST end
function mob:getLocalVar(k) return self.vars[k] or 0 end
function mob:getGambitReports() return REPORTS end
function srv:getPartyWithTrusts() return { mob } end
local function report(i, reason, more)
    local r = { id = 'id' .. i, reason = reason, detail = 0, wait = 0, checked = 1 }
    for k, v in pairs(more or {}) do r[k] = v end
    return r
end
local function putIn(n, skip)
    local rules, rowOf = {}, {}
    for i = 1, n do rules[i] = {}; rowOf[rules[i]] = i end
    N.start(mob, { rules = rules, total = n })
    for i = 1, n do if i ~= skip then N.add(mob, rules[i], 'id' .. i, { 1, 3 }, rowOf) end end
end
local function draftOf(rules) return { num = 3, rev = '1', job = 'RDM', name = 'Mage 28', flags = 'o', rules = rules } end
local RULES = {
    rule('PARTY_LOWEST_HPP', 'HPP_LT', '50', nil, nil, 'family', 'CURE'),
    rule('TARGET', 'HPP_LT', '50', 'MPP_LT', '20', 'family', 'DIA'),
    rule('SELF', 'ALWAYS', nil, nil, nil, 'family', 'PROTECT'),
    rule('SELF', 'ALWAYS', nil, nil, nil, 'family', 'SHELL'),
}
local T = require('transport')
local function answer() -- everything the editor sent goes to the server, its lines come back
    local lines, long = 0, 0
    while #sent > 0 do
        local words = table.remove(sent, 1):match('^/say !gsq (.*)$')
        for _, line in ipairs(run(words)) do
            lines, long = lines + 1, math.max(long, #line)
            M.on_reply(G.splitPlain(line, '|'))
        end
    end
    return lines, long
end
local function ready(g, d)
    T.reset()
    sent = {}
    S.rst, S.hideRuleStatus = nil, nil
    setup(g, 1, d)
    S.server.version = 12
    S.server.caps = { live = true, rulestat1 = true, stock1 = true }
    local m = {}
    for key, v in pairs(S.mates[1]) do m[key] = v end
    m.out, m.chosen, m.live = true, 3, { state = 'set', why = '-', num = 3, fb = 0, dropped = 0 }
    S.mates[1] = m
    S.shownAt, S.liveUnsure, S.liveFailed, S.browse = clock, nil, nil, nil
    return m
end
local function step(seconds) clock = clock + (seconds or 2); S.shownAt = clock; M.tick(); M.tick() end -- (a question queued in one frame goes out in the next)

section('the server: only with the map server\'s notes, only for a mate that is out')
do
    local function words() return table.concat(run('caps 1'), ' ') .. table.concat(run('hello 1'), ' ') end
    check(not words():find('rulestat1', 1, true), 'without SquadRuleNoteEngine: no rulestat1')
    check(run('rst 2 1')[1]:find('^GSQ|2|err|badreq'), 'and the request is refused')
    SquadRuleNoteEngine = function() return 1 end
    check(words():find('rulestat1', 1, true) ~= nil, 'with it: rulestat1')
    check(run('rst 2 1')[1]:find('^GSQ|2|err|notout'), 'nothing was put in: "no rules are known"')
    check(run('rst 2 2')[1]:find('^GSQ|2|err|notout'), 'a mate that is not out')
    check(run('rst 2 9')[1]:find('^GSQ|2|err|badreq'), 'no such slot')
end

section('asked by itself, quietly, and shown under the rules')
do
    putIn(4, 4)
    REPORTS = { report(1, 1, { used = 4, target = 'Lyra' }), report(2, 7, { group = 0 }), report(3, 9, { detail = 1, used = 95, target = 'Mira' }) }
    local g = fakeGui({ hover = true })
    ready(g, draftOf(RULES))
    step()
    check(#sent == 1 and sent[1]:find('^/say !gsq rst %S+ 1$') ~= nil, 'the question for this mate: ' .. tostring(sent[1]))
    check(T.busy() and not M.busy(), 'while it is under way no button waits')
    local lines, long = answer()
    check(lines == 2 and long <= 140, 'four rules: one line and the end - ' .. lines .. ', longest ' .. long)
    check(M.rule_status(1) and M.rule_status(1).used == 4 and M.rule_status_lines() == 4, 'known for every rule')
    local ok, err = pcall(M.draw)
    check(ok, 'the editor draws: ' .. tostring(err))
    check(balanced(g) and g.formats == 0, 'ImGui balanced, no format call')
    check(hasText(g, 'used 4 s ago on Lyra'), 'rule 1: used, when and on whom')
    check(hasText(g, 'waits for: HP < 50%'), 'rule 2: the condition that does not hold')
    check(hasText(g, 'used 1 min ago on Mira - not enough MP'), 'rule 3: last used and why not now')
    check(hasText(g, 'cannot be used now'), 'rule 4: left out')
    check(hasTip(g, 'Last used 4 s ago on Lyra') and hasTip(g, 'Not used since the mate was called'), 'the tooltips say both')
    check(hasLabel(g, 'Rule status'), 'the tick box')

    sent = {}
    step(1)
    check(#sent == 0, 'not asked again after a second')
    step(M.RULE_STATUS_EVERY)
    check(#sent == 1, 'asked again after ' .. M.RULE_STATUS_EVERY .. ' s')
    -- the player presses something meanwhile: it is sent right after, not refused
    M.check_set(1, 3)
    check(M.busy(), 'the player\'s own request counts as busy')
    answer()
    step()
    check(sent[1] and sent[1]:find('!gsq chk', 1, true) ~= nil, 'the player\'s request is next: ' .. tostring(sent[1]))

    -- the tick box
    ready(g, draftOf(RULES))
    step(); answer()
    g = fakeGui(); api.imgui = g
    g.clicks['Rule status##gsq-rulestat'] = true
    M.draw()
    check(prefs.hide_rule_status == true and M.rule_status(1) == nil, 'unticked: remembered, nothing shown')
    sent = {}
    step(60)
    check(#sent == 0, 'and nothing asked')
    S.hideRuleStatus, prefs.hide_rule_status = nil, nil
end

section('nothing is asked or shown when the open set is not what the mate runs')
do
    local g = fakeGui()
    local function quiet(what, change)
        local m = ready(g, draftOf(RULES))
        step(); answer()
        check(M.rule_status(1) ~= nil, what .. ': shown before')
        change(m)
        sent = {}
        clock = clock + 10
        M.tick(); M.tick()
        check(#sent == 0 and M.rule_status(1) == nil, what)
    end
    quiet('unsaved changes', function() S.draft.dirty = true; S.shownAt = clock + 10 end)
    quiet('another set open', function() S.draft.num = 5; S.shownAt = clock + 10 end)
    quiet('the mate is not out', function(m) m.out = false; S.shownAt = clock + 10 end)
    quiet('Apply needed', function(m) m.live.state = 'pending'; S.shownAt = clock + 10 end)
    quiet('what it runs is being checked', function() S.liveUnsure, S.liveReading = true, true; S.shownAt = clock + 10 end)
    S.liveReading = false
    quiet('an older server', function() S.server.caps.rulestat1 = nil; S.shownAt = clock + 10 end)
    ready(g, draftOf(RULES))
    clock = clock + 10
    M.tick(); M.tick()
    check(#sent == 0, 'the window is not on screen: nothing asked')
    -- the server answers about a set with another number of rules: not shown
    putIn(3)
    step(); answer()
    check(S.rst.total == 3 and M.rule_status(1) == nil, 'another number of rules: not shown')
    putIn(4)
    mob.vars.SQUAD_RS_LIVE = 8
    step(6); answer()
    check(M.rule_status(1) == nil, 'another set runs by now: not shown')
    mob.vars.SQUAD_RS_LIVE = 3
    step(6); answer()
    check(M.rule_status(1) ~= nil, 'the right one again: shown')
    clock = clock + M.RULE_STATUS_OLD + 1
    check(M.rule_status(1) == nil, 'an old answer is not shown')
end

section('a refusal is quiet, and not asked again at once')
do
    local g = fakeGui()
    ready(g, draftOf(RULES))
    N.start(mob, nil)
    S.message = nil
    step(); answer()
    check(S.rst.failed == true and S.message == nil and not T.busy(), 'nothing said')
    step(10)
    check(#sent == 0, 'not after 10 s')
    step(M.RULE_STATUS_AGAIN)
    check(#sent == 1, 'after ' .. M.RULE_STATUS_AGAIN .. ' s')
end

section('a lost line does not take the status away')
do
    -- every answer is whole but the ones lost() names (question, line); -> the longest time the lines were away, questions
    local function play(lost)
        local g = fakeGui()
        ready(g, draftOf(RULES))
        putIn(4)
        local asked, away, longest, seen = 0, 0, 0, false
        for _ = 1, 1200 do
            clock = clock + 0.1
            S.shownAt = clock
            M.tick()
            while #sent > 0 do
                local words = table.remove(sent, 1):match('^/say !gsq (.*)$')
                asked = asked + 1
                for i, line in ipairs(run(words)) do
                    if not lost(asked, i) then M.on_reply(G.splitPlain(line, '|')) end
                end
            end
            seen = seen or M.rule_status(1) ~= nil
            away = seen and M.rule_status(1) == nil and away + 0.1 or 0
            longest = math.max(longest, away)
        end
        return longest, asked
    end
    local away, asked = play(function() return false end)
    check(away == 0 and asked <= 25, 'nothing lost: always there, ' .. asked .. ' questions in 2 minutes')
    check(play(function(q, i) return q == 5 and i == 1 end) == 0, 'one line of an answer lost: the status stays')
    check(play(function(q) return q >= 5 and q <= 7 end) == 0, 'one question never answered: the status stays')
    check(play(function(q, i) return q % 4 == 0 and i == 1 end) == 0, 'every fourth answer loses a line: the status stays')
    away, asked = play(function(q) return q >= 5 end)
    check(away > 0 and asked < 25, 'no answer any more: it goes away, and is not asked for all the time - ' .. asked)
end

section('the words')
do
    local function text(r, e) local a, b, c = M.rule_status_text(r, e, CAT[1]); return a, b, c end
    local orRule = rule('SELF', 'HPP_LT', '50', 'MPP_LT', '20', 'family', 'CURE')
    for state in pairs(M.RULE_STATES) do
        for arg = 0, 4 do
            local a, b, c = text(RULES[2], { state = state, arg = arg })
            check(type(a) == 'string' and (b == 'ok' or b == 'note' or b == 'gold') and type(c) == 'string', 'state ' .. state .. ' / ' .. arg)
        end
    end
    check(text(orRule, { state = 7, arg = 2 }) == 'waits for: MP < 20%', 'the second condition: ' .. tostring(text(orRule, { state = 7, arg = 2 })))
    check(text(orRule, { state = 7, arg = 0 }) == 'condition not met', 'one that has no number')
    check(text(orRule, { state = 21, arg = 14 }) == 'waits 14 s', 'the rule\'s own wait')
    check(text(orRule, { state = 99, arg = 0 }) == nil, 'a state from a newer server: nothing')
    check(M.parse_rule_status({ { 'GSQ', '1', 'rst', '1:7:2;2:x' } }) == nil and M.parse_rule_status({ { 'GSQ', '1', 'rst', '1:7;1:6' } }) == nil, 'a cut or doubled entry: not used')
    -- the numbers are the engine's
    local header = readAll(SERVER_ROOT .. '/src/map/ai/helpers/gambits_rule_note.h')
    if header then
        local known = 0
        for number in header:match('enum class Reason.-{(.-)}'):gmatch('=%s*(%d+)') do
            known = known + 1
            check(M.RULE_STATES[tonumber(number)] ~= nil, 'the editor has words for the engine\'s state ' .. number)
        end
        check(known == 13, 'every state of gambits_rule_note.h: ' .. known)
    end
end

section('a Skillchain condition stays about the enemy (0.4.41, Discord Jaymz)')
do
    local had = M.f22_ready
    M.f22_ready = function() return true end
    local function jaymz(target, kind, of)
        return { on = true, target = target, cond = 'TP_GTE', arg = '1000', of1 = 'SELF', cond2 = 'SC_AVAILABLE', of2 = of, kind = kind, name = 'BEST' }
    end
    local CHAIN = 'is about a skillchain, which is always on the enemy'
    -- draws the editor of the Thief with this rule, choosing one entry of one list
    local function drawn(r, list, entry)
        local g = fakeGui({ hover = true, combos = list and { [list] = true } or {} })
        if list then g.picks[list] = entry end
        setup(g, 6, { num = 3, job = 'THF', name = 'T', rules = { r } })
        S.server = { version = 12, maxRules = 32, maxLine = 120, maxChunks = 64, caps = { subj = true, ws1 = true, sata1 = true, wsonly1 = true } }
        S.moreConds = true
        local ok, err = pcall(M.draw)
        check(ok, 'draws: ' .. tostring(err))
        check(balanced(g), 'ImGui balanced')
        return r, g
    end

    local r = drawn(jaymz('TARGET', 'ws'), '##gsq-kind', M.kind_label('sata'))
    check(r.kind == 'sata' and r.target == 'SELF', 'the action moves the rule to the mate: ' .. tostring(r.kind) .. ' ' .. tostring(r.target))
    check(r.of2 == 'ENEMY' and r.of1 == 'SELF', 'and its skillchain stays the enemy\'s: ' .. tostring(r.of2))
    check(M.rule_short(r, CAT[6]):find('Enemy Skillchain open', 1, true) ~= nil, M.rule_short(r, CAT[6]))
    r = drawn(jaymz('TARGET', 'ws'), '##gsq-target', M.target_label('SELF'))
    check(r.target == 'SELF' and r.of2 == 'ENEMY', 'the same when the target is chosen by hand: ' .. tostring(r.target) .. ' ' .. tostring(r.of2))

    local g
    r, g = drawn(jaymz('SELF', 'sata'))
    check(r.of2 == nil and hasTip(g, CHAIN), 'a saved one about the mate is kept and marked')
    r, g = drawn(jaymz('SELF', 'sata', 'ENEMY'))
    check(not hasTip(g, CHAIN), 'about the enemy: no mark')
    r, g = drawn(jaymz('TARGET', 'ws'))
    check(r.of2 == nil and not hasTip(g, CHAIN), 'a rule on the enemy: as it was, no mark')
    local plain = { on = true, target = 'SELF', cond = 'HPP_LT', arg = '50', cond2 = 'SC_AVAILABLE', of2 = 'ENEMY_TARGET', kind = 'ws', name = 'BEST' }
    M.fit_enemy_conds(plain)
    check(plain.of1 == nil and plain.of2 == 'ENEMY_TARGET', 'other conditions and a named one are left alone')
    M.f22_ready = function() return false end
    r = jaymz('SELF', 'ws')
    M.fit_enemy_conds(r)
    check(r.of2 == nil, 'an older server does not know "Its enemy": unchanged')
    M.f22_ready = had
end

io.write(string.format('\npassed %d, failed %d\n', passed, failed))
os.exit(failed == 0 and 0 or 1)
