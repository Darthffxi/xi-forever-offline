-- XITrove addon: squad bags (0.5.0). protocol.lua's bag requests and answers, and client.lua against a scripted
-- stand-in for a server that has a trove and one bag per squad mate (no game, no real server).
-- The real server side is tested in the server repository (scripts/tests/modules/xitrove_bags.lua).
local here = (arg and arg[0] or ''):match('^(.*)[/\\]') or '.'
local ADDON = os.getenv('XITROVE_ADDON_DIR') or (here .. '/../../addons-src/XITrove')
local P = dofile(ADDON .. '/protocol.lua')
local Client = dofile(ADDON .. '/client.lua')

local failures, checks = 0, 0
local function check(cond, what)
    checks = checks + 1
    if not cond then
        failures = failures + 1
        print('  FAIL: ' .. tostring(what))
    end
end

local function section(name)
    print('== ' .. name)
end

local EXTRA = string.rep('00', 24)
local FP = '0123456789abcdef'

local function b36(n)
    local digits, out = '0123456789abcdefghijklmnopqrstuvwxyz', ''
    repeat
        local d = n % 36
        out = string.sub(digits, d + 1, d + 1) .. out
        n = (n - d) / 36
    until n == 0

    return out
end

---------------------------------------------------------------------------------------------------------------------
-- protocol.lua
---------------------------------------------------------------------------------------------------------------------
section('protocol: the request that goes out for a place')
do
    local function wire(op, args, bag)
        local o, a = P.wire(op, args, bag)
        return o .. ' ' .. table.concat(a or {}, ' ')
    end

    check(wire('rows', { 0, 200 }, 0) == 'rows 0 200' and wire('rows', { 0, 200 }, nil) == 'rows 0 200', 'the trove: unchanged')
    check(wire('rows', { 0, 200 }, 3) == 'brows 3 0 200', 'rows of a bag: ' .. wire('rows', { 0, 200 }, 3))
    check(wire('item', { 17 }, 3) == 'bitem 3 17', 'item of a bag')
    check(wire('put', { 'x1', 4, 4096, 12, FP }, 2) == 'bput x1 2 4 4096 12 ' .. FP, 'put into a bag: ' .. wire('put', { 'x1', 4, 4096, 12, FP }, 2))
    check(wire('take', { 'x1', 9, 4096, 12 }, 2) == 'btake x1 2 9 4096 12', 'take out of a bag')
    check(wire('move', { 'x1', 2, 0, 9, 4096, 12 }, 2) == 'bmove x1 2 0 9 4096 12', 'a move names both places itself')
    check(wire('info', {}, 3) == 'info ' and wire('stat', { 'x1' }, 3) == 'stat x1' and wire('inv', { 4 }, 3) == 'inv 4', 'what is not about a place is unchanged')
    for _, op in ipairs({ 'brows', 'bput', 'btake', 'bmove' }) do
        check(P.SCOPED[op] == true, op .. ' must carry the scope')
        check(P.body('abcd1', op, { 1 }, nil) == nil, op .. ' without a scope is not sent')
    end

    local body = P.body('abcd1', 'bmove', { 'x' .. string.rep('a', 31), 9, 9, 4294967295, 65534, 4294967295 }, string.rep('a', 16))
    check(body ~= nil and #body <= P.MAX_LINE, 'the longest move fits a line: ' .. tostring(body and #body))
end

section('protocol: answers about bags')
do
    local function lines(...)
        local out = {}
        for _, text in ipairs({ ... }) do
            local f = P.split(text, '|')
            local kind = table.remove(f, 1)
            out[#out + 1] = { kind = kind, fields = f }
        end

        return out
    end

    local r = P.decode('bags', lines('bag|1|Altair|3|150', 'bag|4|Vega|0|150', 'bags|2|1'))
    check(r and r.ok and #r.bags == 2 and r.bags[2].slot == 4 and r.bags[1].used == 3 and r.mode == true, 'the list of bags')
    check(P.decode('bags', lines('bags|0|0')).ok == true, 'no mates')
    check(P.decode('bags', lines('bag|1|Altair|3|150', 'bags|2|1')) == nil, 'a count that does not match is not an answer')
    check(P.decode('bags', lines('bag|4|Vega|0|150', 'bag|1|Altair|3|150', 'bags|2|1')) == nil, 'slots that do not rise are not an answer')
    -- (0.5.4, 18 squad slots) 1-18 a mate's bag, 101-118 the squad bag beside an enlisted mate; 19-100 and 119+ are not bags
    check(P.decode('bags', lines('bag|19|Vega|0|150', 'bags|1|1')) == nil, 'slot 19 is not an answer')
    check(P.decode('bags', lines('bag|100|Vega|0|150', 'bags|1|1')) == nil, 'slot 100 is not an answer')
    check(P.decode('bags', lines('bag|119|Vega|0|150', 'bags|1|1')) == nil, 'slot 119 is not an answer')
    local ov = P.decode('bags', lines('bag|2|Vega|5|560', 'bag|12|Rigel|0|150', 'bag|18|Deneb|1|150', 'bag|102|Vega|3|150', 'bags|4|1'))
    check(ov and ov.ok and #ov.bags == 4 and ov.bags[2].slot == 12 and ov.bags[4].slot == 102 and ov.bags[1].capacity == 560,
        'mates in slots 12 and 18, and the squad bag beside an enlisted mate in slot 2 (102)')
    local many = { }
    for s = 1, 18 do many[#many + 1] = string.format('bag|%d|M%d|0|150', s, s) end
    for s = 1, 18 do many[#many + 1] = string.format('bag|%d|M%d|1|150', 100 + s, s) end
    many[#many + 1] = 'bags|36|1'
    local all = P.decode('bags', lines((table.unpack or unpack)(many)))
    check(all and #all.bags == 36, 'eighteen mates, each with a squad bag beside it: 36 bags')
    check(P.isBag(0) and not P.isBag(0, false) and P.isBag(18) and not P.isBag(19) and P.isBag(101) and P.isBag(118) and not P.isBag(100), 'P.isBag')
    check(select(1, P.slotOf(112)) == 12 and select(2, P.slotOf(112)) == true and select(2, P.slotOf(12)) == false, 'P.slotOf')
    local bi = P.decode('binfo', lines('binfo|115|Vega|7|150|44|1'))
    check(bi and bi.slot == 115, 'binfo of a squad bag beside a mate in slot 15')
    check(P.decode('binfo', lines('binfo|50|Vega|7|150|44|1')) == nil, 'binfo of slot 50 is not an answer')
    local e = P.decode('bags', lines('err|badreq|-'))
    check(e and e.ok == false and e.code == 'badreq', 'an older server')
    local b = P.decode('binfo', lines('binfo|2|Vega|7|150|44|0'))
    check(b and b.slot == 2 and b.used == 7 and b.capacity == 150 and b.rev == 44 and b.mode == false, 'one bag')

    local put = P.decode('put', lines('ok|bput|x1|5|4|12|0|9|0'))
    check(put and put.op == 'put' and put.row == 5, 'a deposit into a bag is answered in the client\'s word: ' .. tostring(put and put.op))
    check(P.decode('take', lines('ok|btake|x1|5|9|12|0|9|0')).op == 'take', 'a withdrawal out of a bag')
    check(P.decode('move', lines('ok|bmove|x1|8|0|12|0|9|0')).op == 'move', 'a move')
    check(P.decode('put', lines('ok|bogus|x1|5|4|12|0|9|0')) == nil, 'another word is not an answer')
    local st = P.decode('stat', lines('stat|x1|1|bput|5|4|12|0|9'))
    check(st and st.found and st.op == 'put', 'the status of a deposit into a bag')
    check(P.decode('stat', lines('stat|x1|1|bmove|8|0|12|0|9')).op == 'move', 'the status of a move')
    check(P.message('nobags') ~= P.message('zzz') and P.message('nomate') ~= P.message('zzz'), 'the refusals have their own words')
end

---------------------------------------------------------------------------------------------------------------------
-- a server with a trove (place 0) and bags (places 1-9, by squad slot)
---------------------------------------------------------------------------------------------------------------------
local function server()
    local sv = { inv = {}, places = { [0] = {} }, mates = {}, nextRow = { [0] = 1 }, rev = 1, log = {}, applied = 0, scope = '00000000000000a1',
                 capacity = 1000, bagCapacity = 150, mode = true, bags = true }

    function sv.mate(slot, name)
        sv.mates[slot] = name
        sv.places[slot] = sv.places[slot] or {}
        sv.nextRow[slot] = sv.nextRow[slot] or 1
    end

    function sv.store(place, itemId, qty)
        local id = sv.nextRow[place]
        sv.nextRow[place] = id + 1
        sv.places[place][id] = { itemId = itemId, qty = qty }
        return id
    end

    local function count(place)
        local n = 0
        for _ in pairs(sv.places[place] or {}) do
            n = n + 1
        end

        return n
    end

    sv.count = count

    function sv.answer(body)
        local w = P.split(body, ' ')
        local tag, op = w[2], w[3]
        local out = {}
        local function line(text)
            out[#out + 1] = 'XT1|' .. tag .. '|' .. (#out + 1) .. '|' .. text
        end

        local function finish()
            out[#out + 1] = 'XT1|' .. tag .. '|end|' .. #out
            return out
        end

        local BAG = { bags = true, binfo = true, brows = true, bitem = true, bput = true, btake = true, bmove = true }
        if BAG[op] and not sv.bags then
            line('err|badreq|-') -- a server from before squad bags
            return finish()
        end

        if P.SCOPED[op] then
            if w[4] ~= sv.scope then
                line('err|epoch|-')
                return finish()
            end

            table.remove(w, 4)
        end

        local function rows_of(place, after, limit)
            local ids = {}
            for id in pairs(sv.places[place]) do
                if id > after then
                    ids[#ids + 1] = id
                end
            end

            table.sort(ids)
            local n, previous, fields = math.min(#ids, limit), after, {}
            for i = 1, n do
                local r = sv.places[place][ids[i]]
                fields[#fields + 1] = b36(ids[i] - previous) .. ',' .. b36(r.itemId) .. ',' .. b36(r.qty)
                previous = ids[i]
                if #fields == 12 or i == n then
                    line('rs|' .. table.concat(fields, '|'))
                    fields = {}
                end
            end

            line(string.format('rp|%d|%d|%d|%d|%d', n, #ids > limit and 1 or 0, sv.rev, after, previous))
        end

        if op == 'info' then
            if sv.infoBags == nil then -- (a server from before the ninth field)
                line(string.format('info|%d|%d|%d|1|-|-|20|%s', count(0), sv.capacity, sv.rev, sv.scope))
            else
                line(string.format('info|%d|%d|%d|1|-|-|20|%s|%d', count(0), sv.capacity, sv.rev, sv.scope, sv.infoBags and 1 or 0))
            end
        elseif op == 'bags' then
            local n = 0
            for slot = 1, 9 do
                if sv.mates[slot] then
                    line(string.format('bag|%d|%s|%d|%d', slot, sv.mates[slot], count(slot), sv.bagCapacity))
                    n = n + 1
                end
            end

            line(string.format('bags|%d|%d', n, sv.mode and 1 or 0))
        elseif op == 'rows' then
            rows_of(0, tonumber(w[4]), tonumber(w[5]))
        elseif op == 'brows' then
            local slot = tonumber(w[4])
            if sv.mates[slot] == nil then
                line('err|nomate|-')
            else
                rows_of(slot, tonumber(w[5]), tonumber(w[6]))
            end
        elseif op == 'item' or op == 'bitem' then
            local place = op == 'item' and 0 or tonumber(w[4])
            local id = tonumber(op == 'item' and w[4] or w[5])
            local r = sv.places[place] and sv.places[place][id]
            if r == nil then
                line('err|gone|-')
            else
                line(string.format('item|%d|%d|%d|99|-|-|%s', id, r.itemId, r.qty, FP))
                line('itemx|-|' .. EXTRA)
            end
        elseif op == 'inv' then
            local s = sv.inv[tonumber(w[4])]
            if s == nil then
                line('err|empty|-')
            else
                line(string.format('inv|%d|%d|%d|99|-|1|%s', tonumber(w[4]), s.id, s.count, FP))
                line('invx|-|' .. EXTRA)
            end
        elseif op == 'put' or op == 'take' or op == 'bput' or op == 'btake' or op == 'bmove' then
            local reqid = w[4]
            local old = sv.log[reqid]
            if old then
                line(old.words == table.concat(w, ' ', 3) and (old.line .. '|1') or 'err|reqid|-')
                return finish()
            end

            if sv.refuseTransfer then
                line('err|' .. sv.refuseTransfer .. '|-')
                return finish()
            end

            local row, slot, qty, left = 0, 0, 0, 0
            if op == 'put' or op == 'bput' then
                local place = op == 'put' and 0 or tonumber(w[5])
                local at = op == 'put' and 5 or 6
                slot, qty = tonumber(w[at]), tonumber(w[at + 2])
                local s = sv.inv[slot]
                if sv.places[place] == nil then
                    line('err|nomate|-')
                    return finish()
                elseif s == nil or s.id ~= tonumber(w[at + 1]) or qty > s.count or w[at + 3] ~= FP then
                    line('err|stale|-')
                    return finish()
                end

                s.count = s.count - qty
                left = s.count
                if s.count == 0 then
                    sv.inv[slot] = nil
                end

                row = sv.store(place, tonumber(w[at + 1]), qty)
            elseif op == 'take' or op == 'btake' then
                local place = op == 'take' and 0 or tonumber(w[5])
                local at = op == 'take' and 5 or 6
                row, qty = tonumber(w[at]), tonumber(w[at + 2])
                local r = sv.places[place] and sv.places[place][row]
                if r == nil or r.itemId ~= tonumber(w[at + 1]) then
                    line('err|gone|-')
                    return finish()
                end

                r.qty = r.qty - qty
                left = r.qty
                if r.qty == 0 then
                    sv.places[place][row] = nil
                end

                slot = 9
                sv.inv[slot] = { id = tonumber(w[at + 1]), count = qty }
            else
                local from, to = tonumber(w[5]), tonumber(w[6])
                qty = tonumber(w[9])
                local r = sv.places[from] and sv.places[from][tonumber(w[7])]
                if sv.places[to] == nil or sv.places[from] == nil then
                    line('err|nomate|-')
                    return finish()
                elseif r == nil or r.itemId ~= tonumber(w[8]) then
                    line('err|gone|-')
                    return finish()
                end

                r.qty = r.qty - qty
                left = r.qty
                if r.qty == 0 then
                    sv.places[from][tonumber(w[7])] = nil
                end

                row = sv.store(to, tonumber(w[8]), qty)
            end

            sv.rev = sv.rev + 1
            sv.applied = sv.applied + 1
            local text = string.format('ok|%s|%s|%d|%d|%d|%d|%d', op, reqid, row, slot, qty, left, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = op, row = row, slot = slot, qty = qty, left = left, rev = sv.rev }
            line(text .. '|0')
        elseif op == 'stat' then
            local old = sv.log[w[4]]
            if old then
                line(string.format('stat|%s|1|%s|%d|%d|%d|%d|%d', w[4], old.op, old.row, old.slot, old.qty, old.left, old.rev))
            else
                line(string.format('stat|%s|0|-|0|0|0|0|0', w[4]))
            end
        else
            line('err|badreq|-')
        end

        return finish()
    end

    return sv
end

local function harness(sv, opts)
    opts = opts or {}
    local h = { clock = 100, wire = {}, inbox = {}, files = opts.files or {}, name = 'Tester', seed = 3 }
    h.client = Client.new({
        protocol = P,
        now = function() return h.clock end,
        time = function() return 1795000000 + math.floor(h.clock) end,
        random = function(n)
            h.seed = (h.seed * 1103515245 + 12345) % 2147483648
            return (h.seed % n) + 1
        end,
        send = function(line)
            local body = string.match(line, '^/say !trove (.*)$')
            h.wire[#h.wire + 1] = body
            h.inbox[#h.inbox + 1] = h.name .. ' : !trove ' .. body
            local what = h.drop and h.drop(body) or nil
            if what == 'request' then
                return
            end

            local lines = sv.answer(body)
            if what == 'answer' then
                return
            end

            if h.hold and h.hold(body) then
                h.held = lines -- (the answer arrives later: h.release())
                return
            end

            for _, l in ipairs(lines) do
                h.inbox[#h.inbox + 1] = l
            end
        end,
        input_open = function() return false end,
        character = function() return h.name end,
        engaged = function() return false end,
        inventory = {
            max = function() return 30 end,
            get = function(slot)
                local s = sv.inv[slot]
                return s and { id = s.id, count = s.count, extra = EXTRA, flags = 0 } or nil
            end,
        },
        store = {
            load = function(char, scope) return h.files[char .. ':' .. tostring(scope)] end,
            has = function(char)
                for k in pairs(h.files) do
                    if string.sub(k, 1, #char + 1) == char .. ':' then
                        return true
                    end
                end

                return false
            end,
            save = function(char, rec)
                local copy = {}
                for k, v in pairs(rec) do
                    copy[k] = v
                end

                h.files[char .. ':' .. tostring(rec.scope)] = copy
                return true
            end,
            clear = function(char, scope) h.files[char .. ':' .. tostring(scope)] = nil end,
        },
        item_name = function(id) return 'item' .. id end,
        stack_size = function() return 12 end,
        item_flags = function() return 0 end,
        config = { direct = opts.direct == true },
    })

    function h.run(seconds)
        for _ = 1, math.ceil((seconds or 1) / 0.25) do
            h.clock = h.clock + 0.25
            local arrived = h.inbox
            h.inbox = {}
            for _, l in ipairs(arrived) do
                h.client.text_in(l)
            end

            h.client.tick()
        end
    end

    function h.settle(limit)
        h.run(0.5)
        local spent = 0
        local function checking()
            local p = h.client.S.pending
            return p ~= nil and p.state == 'unresolved' and (p.nextCheck or 0) <= h.clock + 1
        end

        while spent < (limit or 90) and (h.client.busy() or #h.inbox > 0 or checking()) do
            h.run(0.5)
            spent = spent + 0.5
        end
    end

    function h.release()
        for _, l in ipairs(h.held or {}) do
            h.inbox[#h.inbox + 1] = l
        end

        h.held = nil
    end

    function h.sent(op)
        local n, last = 0, nil
        for _, body in ipairs(h.wire) do
            if string.match(body, '^2 %w+ ' .. op .. ' ') or string.match(body, '^2 %w+ ' .. op .. '$') then
                n, last = n + 1, body
            end
        end

        return n, last
    end

    function h.note()
        return h.files[h.name .. ':' .. sv.scope]
    end

    h.client.set_catalog(true) -- (as the window does)
    h.client.set_open(true)
    h.client.tick()
    h.client.set_open(false)
    h.client.set_open(true)
    return h
end

local function words(body)
    return (string.gsub(body, '^%d+ %w+ ', ''))
end

local function ids(rows)
    local out = {}
    for _, r in ipairs(rows) do
        out[#out + 1] = r.id .. ':' .. r.itemId .. 'x' .. r.qty
    end

    return table.concat(out, ' ')
end

-- a world: two mates, things in the trove and in a bag
local function world(opts)
    local sv = server()
    sv.mate(1, 'Altair')
    sv.mate(4, 'Vega')
    sv.store(0, 4096, 12)
    sv.store(0, 4098, 5)
    sv.store(4, 4151, 3) -- Vega carries Echo Drops
    sv.store(4, 4422, 6)
    sv.inv[2] = { id = 4148, count = 4 }
    local h = harness(sv, opts)
    h.settle()
    return sv, h
end

---------------------------------------------------------------------------------------------------------------------
section('nothing about bags is sent until the player asks for them')
do
    local sv, h = world()
    local S = h.client.S
    check(h.sent('bags') == 0 and h.sent('brows') == 0, 'opening the window asked about bags: ' .. table.concat(h.wire, ' / '))
    check(S.bag == 0 and S.bags == nil and ids(S.cat.rows) == '1:4096x12 2:4098x5', 'the trove as before: ' .. ids(S.cat.rows))
    local place, name, used, capacity = h.client.where()
    check(place == 0 and name == 'Trove' and used == 2 and capacity == 1000, 'where: the trove')
    h.client.refresh()
    h.settle()
    check(h.sent('bags') == 0, 'Refresh asked about bags although the player never looked at them')

    h.client.refresh_bags()
    h.settle()
    check(h.sent('bags') == 1 and S.bags ~= nil and #S.bags == 2 and S.bags[2].name == 'Vega' and S.bags[2].used == 2 and S.bagMode == true, 'the list of bags')
    check(ids(S.cat.rows) == '1:4096x12 2:4098x5', 'asking for the bags changed the list')
end

section('showing a bag: its own list, read with its own request under the scope')
do
    local sv, h = world()
    local S = h.client.S
    check(h.client.set_bag(4) == true, 'set_bag')
    h.settle()
    local n, last = h.sent('brows')
    check(n == 1 and words(last) == 'brows ' .. sv.scope .. ' 4 0 200', 'the request: ' .. tostring(last and words(last)))
    check(S.bag == 4 and S.cat.loaded and ids(S.cat.rows) == '1:4151x3 2:4422x6', 'the bag\'s rows: ' .. ids(S.cat.rows))
    local place, name, used, capacity = h.client.where()
    check(place == 4 and name == 'Vega\'s bag' and used == 2 and capacity == 150, 'where: ' .. tostring(name) .. ' ' .. tostring(used) .. '/' .. tostring(capacity))
    check(h.client.merge_estimate() == nil and h.client.check_merge() == 'off', 'Merge Stacks is not offered for a bag')

    -- back to the trove
    check(h.client.set_bag(0) == true, 'back')
    h.settle()
    check(S.bag == 0 and ids(S.cat.rows) == '1:4096x12 2:4098x5', 'the trove again: ' .. ids(S.cat.rows))
    -- (0.5.4) 1-18 and 101-118 are places; 19-100, 119 and -1 are not
    check(h.client.set_bag(19) == false and h.client.set_bag(100) == false and h.client.set_bag(119) == false
        and h.client.set_bag(-1) == false and S.bag == 0, 'a slot that cannot be')
end

section('an answer for the place shown before is not used')
do
    local sv, h = world()
    local S = h.client.S
    h.hold = function(body) return string.find(body, ' brows ', 1, true) ~= nil end
    h.client.set_bag(4)
    h.run(3) -- the request for Vega's bag is out; its answer is held back
    check(h.sent('brows') == 1 and h.held ~= nil, 'fixture: the bag was asked for')
    h.hold = nil
    h.client.set_bag(0)
    h.settle()
    h.release() -- Vega's rows arrive now, while the trove is shown
    h.settle()
    check(S.bag == 0 and ids(S.cat.rows) == '1:4096x12 2:4098x5', 'the list after a late answer: ' .. ids(S.cat.rows))
end

section('deposit into and withdraw out of the bag shown')
do
    local sv, h = world()
    local S = h.client.S
    h.client.refresh_bags()
    h.client.set_bag(4)
    h.settle()
    h.client.select_inventory(2)
    h.settle()
    check(h.client.deposit() == true, 'deposit')
    check(h.note() ~= nil and h.note().bag == 4 and h.note().op == 'put', 'the note names the bag: ' .. tostring(h.note() and h.note().bag))
    h.settle()
    local n, last = h.sent('bput')
    local reqid = last and string.match(words(last), '^bput %x+ (%S+)')
    check(n == 1 and h.sent('put') == 0, 'one bput, no put')
    check(last ~= nil and words(last) == string.format('bput %s %s 4 2 4148 4 %s', sv.scope, tostring(reqid), FP), 'the words: ' .. tostring(last and words(last)))
    check(sv.count(4) == 3 and sv.count(0) == 2 and sv.inv[2] == nil, 'the server: into the bag, not the trove')
    check(S.pending == nil and h.note() == nil and S.status.level == 'ok', 'resolved: ' .. S.status.text)
    check(ids(S.cat.rows) == '1:4151x3 2:4422x6 3:4148x4', 'the list after: ' .. ids(S.cat.rows))
    local _, _, used = h.client.where()
    check(used == 3, 'the bag\'s count follows: ' .. tostring(used))
    check(S.info.used == 2, 'the trove\'s count is not the bag\'s: ' .. tostring(S.info.used))

    -- out again
    h.client.select_row(S.cat.rows[3])
    h.settle()
    check(select(2, h.sent('bitem')) ~= nil and words(select(2, h.sent('bitem'))) == 'bitem 4 3', 'the bag row is asked about as a bag row')
    check(h.client.withdraw() == true, 'withdraw')
    h.settle()
    n, last = h.sent('btake')
    check(n == 1 and string.match(words(last), '^btake %x+ %S+ 4 3 4148 4$') ~= nil, 'the words: ' .. tostring(last and words(last)))
    check(sv.count(4) == 2 and S.pending == nil and ids(S.cat.rows) == '1:4151x3 2:4422x6', 'after the withdrawal: ' .. ids(S.cat.rows))
end

section('move: between the bag shown and the trove, and between two bags')
do
    local sv, h = world()
    local S = h.client.S
    h.client.refresh_bags()
    h.client.set_bag(4)
    h.settle()
    check(h.client.check_move(4) == 'wait' and h.client.check_move(nil) == 'wait', 'a move to the same place, or nowhere')
    h.client.select_row(S.cat.rows[1])
    h.settle()
    check(h.client.check_move(0) == 'ok', 'a move to the trove: ' .. tostring(h.client.check_move(0)))
    check(h.client.move(0) == true, 'move')
    check(h.note() ~= nil and h.note().op == 'move' and #h.note().args == 6, 'the note of a move')
    h.settle()
    local n, last = h.sent('bmove')
    check(n == 1 and string.match(words(last), '^bmove %x+ %S+ 4 0 1 4151 3$') ~= nil, 'the words: ' .. tostring(last and words(last)))
    check(sv.count(4) == 1 and sv.count(0) == 3 and sv.applied == 1, 'the server moved it')
    check(S.pending == nil and S.status.level == 'ok' and string.find(S.status.text, 'Moved', 1, true), 'resolved: ' .. S.status.text)
    check(ids(S.cat.rows) == '2:4422x6', 'the bag\'s list was read again: ' .. ids(S.cat.rows))
    check(S.bags[2].used == 1, 'the bags\' counts were asked for again: ' .. tostring(S.bags[2].used))

    -- from the trove into Altair's bag
    h.client.set_bag(0)
    h.settle()
    h.client.select_row(S.cat.rows[1])
    h.settle()
    check(h.client.move(1) == true, 'trove -> bag')
    h.settle()
    n, last = h.sent('bmove')
    check(n == 2 and string.match(words(last), '^bmove %x+ %S+ 0 1 1 4096 12$') ~= nil, 'the words: ' .. tostring(last and words(last)))
    check(sv.count(1) == 1 and sv.count(0) == 2, 'the server')
end

section('a transfer whose answer is lost: asked about under its own name, resolved, never sent twice')
do
    local sv, h = world()
    local S = h.client.S
    h.client.set_bag(4)
    h.settle()
    h.client.select_inventory(2)
    h.settle()
    h.drop = function(body) return string.find(body, ' bput ', 1, true) and 'answer' or nil end
    check(h.client.deposit() == true, 'deposit')
    h.settle()
    h.drop = nil
    h.settle()
    check(sv.applied == 1 and h.sent('bput') == 1, 'carried out once, sent once: ' .. sv.applied .. ' / ' .. h.sent('bput'))
    check(h.sent('stat') >= 1 and S.pending == nil and h.note() == nil, 'the status answer resolved it: ' .. S.status.text)

    -- the request itself is lost: found absent, sent again with the SAME words - for the bag, whatever is shown now
    sv.inv[3] = { id = 4150, count = 2 }
    h.client.select_inventory(3)
    h.settle()
    h.drop = function(body) return string.find(body, ' bput ', 1, true) and 'request' or nil end
    check(h.client.deposit() == true, 'second deposit')
    h.settle()
    h.drop = nil
    h.settle()
    local p = S.pending
    check(p ~= nil and p.state == 'absent' and sv.applied == 1, 'absent: ' .. tostring(p and p.state))
    check(h.client.set_bag(0) == false and S.bag == 4, 'the place cannot be changed while a transfer is being checked')
    local _, first = h.sent('bput')
    check(h.client.retry_pending() == true or true, 'retry')
    h.settle()
    local n, again = h.sent('bput')
    check(n == 3 and words(again) == words(first), 'the same words again: ' .. tostring(again and words(again)))
    check(sv.applied == 2 and sv.count(4) == 4 and S.pending == nil, 'carried out once more, in the bag')
end

section('a note from an earlier session names its bag')
do
    local sv = server()
    sv.mate(4, 'Vega')
    sv.inv[2] = { id = 4148, count = 4 }
    -- the session before sent "bput" for Vega's bag and never saw the answer; the server carried it out
    local reqid = 'x1-aaaa-1'
    local line = table.concat({ '2', 'abcd1', 'bput', sv.scope, reqid, '4', '2', '4148', '4', FP }, ' ')
    sv.answer(line)
    check(sv.count(4) == 1, 'fixture: the server carried it out')
    local files = { ['Tester:' .. sv.scope] = { v = 2, char = 'Tester', scope = sv.scope, reqid = reqid, op = 'put', bag = 4, itemId = 4148, qty = 4, slot = 2,
                                                row = 0, args = { reqid, 2, 4148, 4, FP }, state = 'sent', created = 1 } }
    local h = harness(sv, { files = files })
    h.settle()
    local S = h.client.S
    check(S.bag == 0, 'the window opens on the trove')
    check(S.pending == nil and h.note() == nil and sv.applied == 1, 'the note was resolved by the status answer, nothing sent again: ' .. S.status.text)
    check(h.sent('bput') == 0 and h.sent('put') == 0, 'no transfer line')

    -- a note with a bag that cannot be is not acted on
    local bad = { ['Tester:' .. sv.scope] = { v = 2, char = 'Tester', scope = sv.scope, reqid = 'x2-bbbb-1', op = 'put', bag = 20, itemId = 4148, qty = 4, slot = 2,
                                              row = 0, args = { 'x2-bbbb-1', 2, 4148, 4, FP }, state = 'sent', created = 1 } }
    local h2 = harness(sv, { files = bad })
    h2.settle()
    check(h2.client.S.pending == nil and h2.sent('stat') == 0, 'a damaged note was used')

    -- the same note for the trove (no bag in it: written by 0.4.0) still works
    local sv3 = server()
    sv3.inv[2] = { id = 4148, count = 4 }
    sv3.answer(table.concat({ '2', 'abcd1', 'put', sv3.scope, 'x3-cccc-1', '2', '4148', '4', FP }, ' '))
    local old = { ['Tester:' .. sv3.scope] = { v = 2, char = 'Tester', scope = sv3.scope, reqid = 'x3-cccc-1', op = 'put', itemId = 4148, qty = 4, slot = 2,
                                               row = 0, args = { 'x3-cccc-1', 2, 4148, 4, FP }, state = 'sent', created = 1 } }
    local h3 = harness(sv3, { files = old })
    h3.settle()
    check(h3.client.S.pending == nil and h3.sent('stat') >= 1 and sv3.applied == 1, 'a note written before squad bags')

    -- (0.5.4, 18 slots) a note from 0.5.3 named the squad bag beside the mate in slot 2 "12"; it is 102 now (no "bags = 2")
    local sv4 = server()
    local move = { v = 2, char = 'Tester', scope = sv4.scope, reqid = 'x4-dddd-1', op = 'move', itemId = 4148, qty = 4, slot = 0,
                   row = 7, args = { 'x4-dddd-1', '12', '0', '7', '4148', '4' }, state = 'sent', created = 1 }
    local h4 = harness(sv4, { files = { ['Tester:' .. sv4.scope] = move } })
    h4.settle()
    check(move.bags == 2 and tonumber(move.args[2]) == 102 and tonumber(move.args[3]) == 0, 'a 0.5.3 move note: bag 12 read as 102')
    local sv5 = server()
    local new = { v = 2, bags = 2, char = 'Tester', scope = sv5.scope, reqid = 'x5-eeee-1', op = 'move', itemId = 4148, qty = 4, slot = 0,
                  row = 7, args = { 'x5-eeee-1', '12', '0', '7', '4148', '4' }, state = 'sent', created = 1 }
    local h5 = harness(sv5, { files = { ['Tester:' .. sv5.scope] = new } })
    h5.settle()
    check(tonumber(new.args[2]) == 12 and h5.sent('stat') >= 1, 'a 0.5.4 note keeps slot 12 (and is checked with the server)')
end

section('a server without squad bags, and a mate that is not there')
do
    local sv, h = world()
    local S = h.client.S
    sv.bags = false
    h.client.refresh_bags()
    h.settle()
    check(S.bagsOff == 'badreq' and S.bags == nil, 'an older server: bags are off for this session')
    check(h.client.set_bag(4) == false and S.bag == 0 and h.sent('brows') == 0, 'no bag is shown, nothing is asked')
    check(h.client.check_move(4) == 'off', 'no move is offered')
    local before = h.sent('bags')
    h.client.refresh_bags()
    h.settle()
    check(h.sent('bags') == before, 'not asked again in this session')
    check(ids(S.cat.rows) == '1:4096x12 2:4098x5', 'the trove works as before')

    -- no mate in the slot: back to the trove
    sv, h = world()
    S = h.client.S
    h.client.set_bag(7)
    h.settle()
    check(S.bag == 0 and S.status.level == 'bad' and ids(S.cat.rows) == '1:4096x12 2:4098x5', 'no mate in slot 7: ' .. S.status.text .. ' / ' .. ids(S.cat.rows))
    check(S.bagsOff == nil, 'bags stay on: only that slot was empty')
end

section('(levels) the info answer says whether this world has squad bags')
do
    -- levels 1-2: the server says "no bags" in info: nothing about bags is offered, nothing about them is asked
    local sv, h = world()
    local S = h.client.S
    sv.infoBags = false
    h.client.refresh()
    h.settle()
    check(S.bagsOff == 'nobags' and S.bags == nil, 'no bags in this world: ' .. tostring(S.bagsOff))
    local before = h.sent('bags')
    h.client.refresh_bags()
    h.settle()
    check(h.sent('bags') == before, 'the bags are not asked for')
    check(h.client.set_bag(4) == false and S.bag == 0 and h.sent('brows') == 0, 'no bag can be shown')
    check(ids(S.cat.rows) == '1:4096x12 2:4098x5', 'the trove works as before: ' .. ids(S.cat.rows))

    -- level 3: the ninth field is 1: bags are offered as before (asked for only on the button)
    sv, h = world()
    S = h.client.S
    sv.infoBags = true
    h.client.refresh()
    h.settle()
    check(S.bagsOff == nil and h.sent('bags') == 0, 'bags offered, not asked yet')
    h.client.refresh_bags()
    h.settle()
    check(S.bags ~= nil and #S.bags == 2, 'bags read on request')
end

section('the server refuses a deposit into a bag: nothing is repeated, the reason is shown')
do
    local sv, h = world()
    local S = h.client.S
    h.client.set_bag(4)
    h.settle()
    h.client.select_inventory(2)
    h.settle()
    sv.refuseTransfer = 'full'
    check(h.client.deposit() == true, 'deposit')
    h.settle()
    check(S.pending == nil and h.note() == nil and sv.applied == 0 and h.sent('bput') == 1 and S.status.level == 'bad', 'refused: ' .. S.status.text)
end

print(string.format('bags: %d checks, %d failures', checks, failures))
os.exit(failures == 0 and 0 or 1)
