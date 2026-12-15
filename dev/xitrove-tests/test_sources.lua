-- XITrove addon: deposits from the Mog Satchel, Sack and Case, and Store all (2026-12-10; Discord: Minx "allow trove
-- to see other bags", Akiraheaven "Store all"). client.lua against a small scripted stand-in for the server.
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
local CRYSTAL, DROPS = 4098, 4151

-- The stand-in: containers 0 (inventory) and 5-7, a trove, a request log. sv.srcs = nil: a server from before bags
-- (answers "srcs" and any put with a container word with err|badreq). Fingerprints are the real ones (P.fingerprint).
local function server()
    local sv = { bags = { [0] = {}, [5] = {}, [6] = {}, [7] = {} }, rows = {}, nextRow = 1, rev = 1, log = {}, scope = '00000000000000a1',
                 srcs = { 5, 6 }, puts = {}, merges = 0 }

    local function fp(s)
        return P.fingerprint(s.id, s.count, '', s.extra or EXTRA)
    end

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

        if P.SCOPED[op] then
            if w[4] ~= sv.scope then
                line('err|epoch|-')
                return finish()
            end

            table.remove(w, 4)
        end

        local function source(at)
            if #w < at then
                return 0
            end

            local c = tonumber(w[at])
            if sv.srcs == nil or c == nil then
                return nil, 'badreq'
            end

            for _, open in ipairs(sv.srcs) do
                if open == c then
                    return c
                end
            end

            return nil, (c == 5 or c == 6 or c == 7) and 'closed' or 'badreq'
        end

        if op == 'info' then
            local used = 0
            for _ in pairs(sv.rows) do
                used = used + 1
            end

            line(string.format('info|%d|1000|%d|1|-|-|20|%s', used, sv.rev, sv.scope))
        elseif op == 'page' then
            local after, count = tonumber(w[4]), tonumber(w[5])
            local ids = {}
            for id in pairs(sv.rows) do
                if id > after then
                    ids[#ids + 1] = id
                end
            end

            table.sort(ids)
            local n = math.min(#ids, count)
            for i = 1, n do
                local r = sv.rows[ids[i]]
                line(string.format('row|%d|%d|%d|-', ids[i], r.itemId, r.qty))
            end

            line(string.format('pg|%d|%d|%d|%d', n, #ids > count and 1 or 0, sv.rev, after))
        elseif op == 'srcs' and sv.srcs ~= nil then
            local words = { 'srcs' }
            for _, c in ipairs(sv.srcs) do
                words[#words + 1] = tostring(c)
            end

            line(table.concat(words, '|'))
        elseif op == 'inv' then
            local c, code = source(5)
            local s = c and sv.bags[c][tonumber(w[4])]
            if c == nil then
                line('err|' .. code .. '|-')
            elseif s == nil then
                line('err|empty|-')
            else
                line(string.format('inv|%d|%d|%d|12|-|1|%s', tonumber(w[4]), s.id, s.count, fp(s)))
                line('invx|-|' .. (s.extra or EXTRA))
            end
        elseif op == 'put' then
            local reqid = w[4]
            local old = sv.log[reqid]
            if old then
                line(old.words == table.concat(w, ' ', 3) and (old.line .. '|1') or 'err|reqid|-')
                return finish()
            end

            local c, code = source(9)
            if c == nil then
                line('err|' .. code .. '|-')
                return finish()
            end

            if sv.refuseAt ~= nil and #sv.puts + 1 == sv.refuseAt then
                line('err|full|-')
                return finish()
            end

            local slot, qty = tonumber(w[5]), tonumber(w[7])
            local s = sv.bags[c][slot]
            if s == nil or s.id ~= tonumber(w[6]) or qty > s.count or w[8] ~= fp(s) then
                line('err|stale|-')
                return finish()
            end

            s.count = s.count - qty
            if s.count == 0 then
                sv.bags[c][slot] = nil
            end

            local row = sv.nextRow
            sv.nextRow, sv.rev = row + 1, sv.rev + 1
            sv.rows[row] = { itemId = s.id, qty = qty }
            sv.puts[#sv.puts + 1] = { src = c, slot = slot, qty = qty }
            local text = string.format('ok|put|%s|%d|%d|%d|%d|%d', reqid, row, slot, qty, s.count, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = 'put', row = row, slot = slot, qty = qty, left = s.count, rev = sv.rev }
            line(text .. '|0')
        elseif op == 'take' then
            -- (2026-12-14, Withdraw all) take|reqid|row|itemId|qty into the first free inventory slot
            local reqid = w[4]
            local old = sv.log[reqid]
            if old then
                line(old.words == table.concat(w, ' ', 3) and (old.line .. '|1') or 'err|reqid|-')
                return finish()
            end

            sv.takes = sv.takes or {}
            if sv.refuseTakeAt ~= nil and #sv.takes + 1 == sv.refuseTakeAt then
                line('err|full|-')
                return finish()
            end

            local rowId, itemId, qty = tonumber(w[5]), tonumber(w[6]), tonumber(w[7])
            local r = sv.rows[rowId]
            if r == nil or r.itemId ~= itemId or qty > r.qty then
                line('err|stale|-')
                return finish()
            end

            local slot
            for i = 1, 30 do
                if sv.bags[0][i] == nil then
                    slot = i
                    break
                end
            end

            if slot == nil then
                line('err|full|-')
                return finish()
            end

            r.qty = r.qty - qty
            if r.qty == 0 then
                sv.rows[rowId] = nil
            end

            sv.bags[0][slot] = { id = itemId, count = qty }
            sv.rev = sv.rev + 1
            sv.takes[#sv.takes + 1] = { row = rowId, qty = qty }
            local text = string.format('ok|take|%s|%d|%d|%d|%d|%d', reqid, rowId, slot, qty, r.qty, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = 'take', row = rowId, slot = slot, qty = qty, left = r.qty, rev = sv.rev }
            line(text .. '|0')
        elseif op == 'aprice' then
            local p = sv.prices and sv.prices[tonumber(w[4])]
            if p == nil then
                line(string.format('aprice|%s|0|0|12|1', w[4]))
            else
                line(string.format('aprice|%s|%d|%d|12|%d', w[4], p.single, p.stack, p.listable == false and 0 or 1))
            end
        elseif op == 'list' then
            -- list|reqid|row|itemId|qty|p1|ps (the scope was taken off above)
            local reqid = w[4]
            local old = sv.log[reqid]
            if old then
                line(old.words == table.concat(w, ' ', 3) and (old.line .. '|1') or 'err|reqid|-')
                return finish()
            end

            local rowId, itemId, qty, p1, ps = tonumber(w[5]), tonumber(w[6]), tonumber(w[7]), tonumber(w[8]), tonumber(w[9])
            local r = sv.rows[rowId]
            if r == nil or r.itemId ~= itemId then
                line('err|stale|-')
                return finish()
            elseif qty ~= r.qty then
                line('err|qty|-')
                return finish()
            end

            local stacks = ps > 0 and math.floor(qty / 12) or 0
            local singles = qty - stacks * 12
            if singles > 0 and p1 == 0 then
                line('err|price|-')
                return finish()
            end

            sv.rows[rowId] = nil
            sv.rev = sv.rev + 1
            sv.ah = sv.ah or {}
            for i = 1, stacks + singles do
                sv.ah[#sv.ah + 1] = { itemId = itemId, stack = i <= stacks, price = i <= stacks and ps or p1 }
            end

            local text = string.format('ok|list|%s|%d|0|%d|0|%d', reqid, rowId, qty, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = 'list', row = rowId, slot = 0, qty = qty, left = 0, rev = sv.rev }
            line(text .. '|0')
            line(string.format('listed|%d|%d', stacks, singles))
        elseif op == 'merge' then
            local reqid = w[4]
            local byItem, freed, before = {}, 0, 0
            local ids = {}
            for id in pairs(sv.rows) do
                ids[#ids + 1] = id
                before = before + 1
            end

            table.sort(ids)
            for _, id in ipairs(ids) do
                local r = sv.rows[id]
                local keep = byItem[r.itemId]
                if keep and sv.rows[keep].qty + r.qty <= 12 then
                    sv.rows[keep].qty = sv.rows[keep].qty + r.qty
                    sv.rows[id] = nil
                    freed = freed + 1
                elseif r.qty < 12 then
                    byItem[r.itemId] = id
                end
            end

            if freed == 0 then
                line('err|nothing|-')
                return finish()
            end

            sv.rev, sv.merges = sv.rev + 1, sv.merges + 1
            local text = string.format('merge|%s|%d|1|%d|%d|%d', reqid, freed, before, before - freed, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = 'merge', row = 0, slot = 0, qty = freed, left = before - freed, rev = sv.rev }
            line(text .. '|0')
        elseif op == 'stat' then
            local old = sv.log[w[4]]
            if old then
                line(string.format('stat|%s|1|%s|%d|%d|%d|%d|%d', w[4], old.op, old.row, old.slot, old.qty, old.left, old.rev))
            else
                line(string.format('stat|%s|0|-|0|0|0|0|%d', w[4], sv.rev))
            end
        else
            line('err|badreq|-')
        end

        return finish()
    end

    return sv
end

local function harness(sv)
    local h = { clock = 100, wire = {}, inbox = {}, files = {} }
    h.client = Client.new({
        protocol = P,
        now = function() return h.clock end,
        time = function() return 1795000000 + math.floor(h.clock) end,
        random = function(n) return (math.floor(h.clock * 7) % n) + 1 end,
        send = function(line)
            local body = string.match(line, '^/say !trove (.*)$')
            h.wire[#h.wire + 1] = body
            h.inbox[#h.inbox + 1] = 'Tester : !trove ' .. body
            for _, l in ipairs(sv.answer(body)) do
                h.inbox[#h.inbox + 1] = l
            end
        end,
        input_open = function() return false end,
        character = function() return 'Tester' end,
        engaged = function() return false end,
        inventory = {
            max = function(c) return (c or 0) == 0 and 30 or 20 end,
            open_bags = function() return h.noBags ~= true end,
            get = function(slot, c)
                local s = sv.bags[c or 0] and sv.bags[c or 0][slot]
                if s == nil then
                    return nil
                end

                return { id = s.id, count = s.count, extra = s.extra or EXTRA, flags = s.flags or 0 }
            end,
        },
        store = {
            load = function() return nil end,
            has = function() return false end,
            save = function(char, rec)
                local copy = {}
                for k, v in pairs(rec) do
                    copy[k] = v
                end

                h.files[char] = copy
                return true
            end,
            clear = function(char) h.files[char] = nil end,
        },
        item_name = function(id) return 'item' .. id end,
        stack_size = function() return 12 end,
        item_flags = function() return 0 end,
    })
    h.client.set_catalog(true)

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
        while spent < (limit or 120) and (h.client.busy() or #h.inbox > 0 or h.client.S.batch ~= nil or h.client.S.mergeAfter ~= nil) do
            h.run(0.5)
            spent = spent + 0.5
        end
    end

    function h.sent(pattern)
        local n, last = 0, nil
        for _, body in ipairs(h.wire) do
            if string.find(body, pattern) then
                n, last = n + 1, body
            end
        end

        return n, last
    end

    h.client.set_open(true)
    h.client.tick()
    return h
end

local function rows(sv)
    local n, qty = 0, 0
    for _, r in pairs(sv.rows) do
        n, qty = n + 1, qty + r.qty
    end

    return n, qty
end

section('other bags: srcs, the picker list, a deposit from the Mog Satchel')
do
    local sv = server()
    sv.bags[5][3] = { id = CRYSTAL, count = 12 }
    local h = harness(sv)
    h.settle()
    local S = h.client.S
    check(h.sent(' srcs$') == 1, 'srcs asked once: ' .. table.concat(h.wire, ' / '))
    local at = {}
    for i, body in ipairs(h.wire) do
        local op = string.match(body, '^2 %w+ (%a+)')
        at[op] = at[op] or i
    end

    check(at.srcs and at.page and at.info and at.srcs > at.page and at.srcs > at.info, 'srcs goes after the trove is read: ' .. table.concat(h.wire, ' / '))
    local list = h.client.sources()
    check(#list == 3 and list[1].id == 0 and list[2].id == 5 and list[3].id == 6, 'sources: inventory, satchel, sack')
    check(h.client.set_source(5) and S.src == 5, 'the satchel is shown')
    check(not h.client.set_source(8), 'a wardrobe is refused')

    h.client.select_inventory(3)
    check(S.sel and S.sel.src == 5 and S.sel.id == CRYSTAL, 'the satchel stack is selected')
    check(h.client.deposit(), 'deposit started')
    h.settle()
    local _, put = h.sent(' put ')
    check(put and string.match(put, ' 5$') ~= nil, 'the put carries the satchel: ' .. tostring(put))
    check(sv.bags[5][3] == nil and select(2, rows(sv)) == 12, 'the satchel stack is in the trove')
    check(string.find(S.status.text, 'Stored 12', 1, true) ~= nil, 'status: ' .. S.status.text)

    -- the inventory goes out exactly as before: no container word
    sv.bags[0][1] = { id = DROPS, count = 2 }
    h.client.set_source(0)
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    _, put = h.sent(' put ')
    check(put and select(2, string.gsub(put, ' ', ' ')) == 8, 'an inventory put has its old nine words: ' .. tostring(put))
end

section('other bags: an older server (srcs -> badreq) offers the inventory only')
do
    local sv = server()
    sv.srcs = nil
    local h = harness(sv)
    h.settle()
    check(#h.client.sources() == 1 and h.client.S.srcsOff == 'badreq', 'only the inventory')
    check(h.client.S.status.level ~= 'bad', 'no complaint shown: ' .. h.client.S.status.text)
end

section('other bags: no bag open in the game: nothing is asked')
do
    local sv = server()
    local h = harness(sv)
    h.noBags = true
    h.settle()
    h.run(20)
    check(h.sent(' srcs$') == 0 and #h.client.sources() == 1, 'srcs was asked: ' .. table.concat(h.wire, ' / '))
end

section('other bags: a bag that closed is refused by the server')
do
    local sv = server()
    sv.bags[6][2] = { id = CRYSTAL, count = 4 }
    local h = harness(sv)
    h.settle()
    h.client.set_source(6)
    h.client.select_inventory(2)
    sv.srcs = { 5 } -- (closed meanwhile)
    h.client.deposit()
    h.settle()
    check(sv.bags[6][2] ~= nil and sv.bags[6][2].count == 4, 'nothing moved')
    check(string.find(h.client.S.status.text, 'not open', 1, true) ~= nil, 'status: ' .. h.client.S.status.text)
end

section('Store all: every plain stack, one after the other, then Merge Stacks')
do
    local sv = server()
    sv.bags[0][1] = { id = CRYSTAL, count = 12 }
    sv.bags[0][4] = { id = CRYSTAL, count = 5 }
    sv.bags[0][7] = { id = CRYSTAL, count = 3 }
    sv.bags[0][8] = { id = CRYSTAL, count = 1, extra = string.rep('01', 24) } -- (data of its own: left out)
    sv.bags[0][9] = { id = DROPS, count = 2 }
    local h = harness(sv)
    h.settle()
    local S = h.client.S
    h.client.select_inventory(4)
    local verdict, _, plan = h.client.check_store_all()
    check(verdict == 'ok' and #plan.slots == 3 and plan.total == 20 and plan.skipped == 1, 'the plan: ' .. tostring(verdict))
    check(h.client.store_all() and S.allAsk ~= nil, 'the question is open')
    check(#sv.puts == 0, 'nothing sent before the yes')
    check(h.client.blocked() == nil, 'the question alone blocks nothing')
    check(h.client.confirm_store_all(), 'yes')
    check(h.client.blocked() ~= nil, 'nothing else starts meanwhile')
    -- between two deposits (none pending) Store all itself still blocks everything else
    for _ = 1, 40 do
        h.run(0.25)
        if S.batch ~= nil and S.pending == nil then
            break
        end
    end

    check(S.batch == nil or S.pending ~= nil or h.client.blocked() == 'Store all is under way.', 'between two deposits: ' .. tostring(h.client.blocked()))
    h.settle()
    check(#sv.puts == 3, 'three deposits: ' .. #sv.puts)
    check(sv.bags[0][1] == nil and sv.bags[0][4] == nil and sv.bags[0][7] == nil, 'the plain stacks left the inventory')
    check(sv.bags[0][8] ~= nil and sv.bags[0][9] ~= nil, 'the marked stack and the other item stayed')
    check(sv.merges == 1, 'Merge Stacks followed: ' .. sv.merges)
    local n, qty = rows(sv)
    check(n == 2 and qty == 20, 'the trove holds 12 + 8 after the merge: ' .. n .. ' rows, ' .. qty)
    check(S.batch == nil and S.mergeAfter == nil and S.pending == nil, 'all settled')
end

section('Store all: the first refusal stops the rest; what went in stays')
do
    local sv = server()
    sv.bags[5][1] = { id = CRYSTAL, count = 12 }
    sv.bags[5][2] = { id = CRYSTAL, count = 12 }
    sv.bags[5][3] = { id = CRYSTAL, count = 12 }
    sv.refuseAt = 2
    local h = harness(sv)
    h.settle()
    h.client.set_source(5)
    h.client.select_inventory(1)
    check(h.client.store_all(), 'asked')
    check(not h.client.set_source(0) or h.client.S.allAsk == nil, '(switching bags drops the question)')
    h.client.set_source(5)
    h.client.select_inventory(1)
    h.client.store_all()
    h.client.confirm_store_all()
    h.settle()
    check(#sv.puts == 1 and sv.puts[1].src == 5, 'one deposit, from the satchel: ' .. #sv.puts)
    check(sv.bags[5][2] ~= nil and sv.bags[5][3] ~= nil, 'the rest stayed')
    check(string.find(h.client.S.status.text, 'Store all stopped', 1, true) ~= nil and string.find(h.client.S.status.text, 'Stored 1 of 3', 1, true) ~= nil,
        'status: ' .. h.client.S.status.text)
    check(sv.merges == 0, 'no merge after a stop')
end

section('Store all: one stack is not offered (Deposit does it)')
do
    local sv = server()
    sv.bags[0][1] = { id = CRYSTAL, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    check(h.client.check_store_all() == 'none', 'none')
    check(not h.client.store_all(), 'not opened')
end

-- (2026-12-14, Hasuko / silenthill27 / Dugahst) Withdraw all
local function trove_row(h, itemId, qty)
    for _, row in ipairs(h.client.S.cat.rows) do
        if row.itemId == itemId and (qty == nil or row.qty == qty) then
            return row
        end
    end
end

section('Withdraw all: every stack of the item, one after the other')
do
    local sv = server()
    sv.rows[1] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[2] = { itemId = DROPS, qty = 5 }
    sv.rows[3] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[4] = { itemId = CRYSTAL, qty = 7 }
    sv.nextRow = 5
    local h = harness(sv)
    h.settle()
    local S = h.client.S
    local row = trove_row(h, CRYSTAL, 7)
    check(row ~= nil, 'the list was read')
    h.client.select_row(row)
    local verdict, _, plan = h.client.check_withdraw_all()
    check(verdict == 'ok' and plan ~= nil and #plan.slots == 3 and plan.total == 31, 'the plan: ' .. tostring(verdict) .. ' ' .. tostring(plan and #plan.slots))
    check(h.client.withdraw_all() and S.takeAsk ~= nil, 'the question is open')
    check(sv.takes == nil, 'nothing sent before the yes')
    check(h.client.confirm_withdraw_all(), 'yes')
    check(h.client.blocked() ~= nil, 'nothing else starts meanwhile')
    h.settle()
    check(sv.takes ~= nil and #sv.takes == 3, 'three withdrawals: ' .. (sv.takes and #sv.takes or 0))
    local n, qty = rows(sv)
    check(n == 1 and qty == 5, 'only the other item stays: ' .. n .. ' rows, ' .. qty)
    local inInv = 0
    for _, s in pairs(sv.bags[0]) do
        if s.id == CRYSTAL then
            inInv = inInv + s.count
        end
    end
    check(inInv == 31, 'all 31 in the inventory: ' .. inInv)
    check(S.batch == nil and S.pending == nil, 'all settled')
    check(string.find(S.status.text, 'Withdrew 3 of 3', 1, true) ~= nil, 'status: ' .. S.status.text)
end

section('Withdraw all: only as many stacks as there are free slots')
do
    local sv = server()
    for i = 1, 28 do
        sv.bags[0][i] = { id = DROPS, count = 1 }
    end
    sv.rows[1] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[2] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[3] = { itemId = CRYSTAL, qty = 12 }
    sv.nextRow = 4
    local h = harness(sv)
    h.settle()
    h.client.select_row(trove_row(h, CRYSTAL))
    local verdict, _, plan = h.client.check_withdraw_all()
    check(verdict == 'ok' and #plan.slots == 2 and plan.skipped == 1, 'two fit: ' .. tostring(verdict))
    h.client.withdraw_all()
    h.client.confirm_withdraw_all()
    h.settle()
    check(#sv.takes == 2, 'two withdrawals: ' .. #sv.takes)
end

section('Withdraw all: the first refusal stops the rest')
do
    local sv = server()
    sv.rows[1] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[2] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[3] = { itemId = CRYSTAL, qty = 12 }
    sv.nextRow = 4
    sv.refuseTakeAt = 2
    local h = harness(sv)
    h.settle()
    h.client.select_row(trove_row(h, CRYSTAL))
    h.client.withdraw_all()
    h.client.confirm_withdraw_all()
    h.settle()
    check(#sv.takes == 1, 'one withdrawal: ' .. #sv.takes)
    check(string.find(h.client.S.status.text, 'Withdraw all stopped', 1, true) ~= nil, 'status: ' .. h.client.S.status.text)
end

section('Withdraw all: one stack is not offered (Withdraw does it)')
do
    local sv = server()
    sv.rows[1] = { itemId = CRYSTAL, qty = 12 }
    sv.nextRow = 2
    local h = harness(sv)
    h.settle()
    h.client.select_row(trove_row(h, CRYSTAL))
    check(h.client.check_withdraw_all() == 'none', 'none')
    check(not h.client.withdraw_all(), 'not opened')
end

section('Store everything: every plain stack of the bag, whatever the item')
do
    local sv = server()
    sv.bags[0][1] = { id = CRYSTAL, count = 12 }
    sv.bags[0][2] = { id = DROPS, count = 3 }
    sv.bags[0][3] = { id = 13014, count = 1, flags = 5 }                       -- (equipped: stays)
    sv.bags[0][4] = { id = CRYSTAL, count = 1, extra = string.rep('01', 24) } -- (data of its own: stays)
    sv.bags[0][6] = { id = 4509, count = 6 }
    local h = harness(sv)
    h.settle()
    local S = h.client.S
    local verdict, _, plan = h.client.check_store_everything()
    check(verdict == 'ok' and #plan.slots == 3 and plan.total == 21 and plan.skipped == 2, 'the plan: ' .. tostring(verdict))
    check(h.client.store_everything() and S.allAsk ~= nil and S.allAsk.everything, 'the question is open')
    check(#sv.puts == 0, 'nothing sent before the yes')
    check(h.client.confirm_store_all(), 'yes')
    h.settle()
    check(#sv.puts == 3, 'three deposits: ' .. #sv.puts)
    check(sv.bags[0][1] == nil and sv.bags[0][2] == nil and sv.bags[0][6] == nil, 'the plain stacks went')
    check(sv.bags[0][3] ~= nil and sv.bags[0][4] ~= nil, 'the equipped and the marked stayed')
    check(string.find(S.status.text, 'Stored 3 of 3', 1, true) ~= nil, 'status: ' .. S.status.text)
end

section('Sell on AH: the prices first, then every stack of the item as listings')
do
    local sv = server()
    sv.rows[1] = { itemId = CRYSTAL, qty = 12 }
    sv.rows[2] = { itemId = DROPS, qty = 5 }
    sv.rows[3] = { itemId = CRYSTAL, qty = 27 }
    sv.nextRow = 4
    sv.prices = { [CRYSTAL] = { single = 90, stack = 900 } }
    local h = harness(sv)
    h.settle()
    local S = h.client.S
    h.client.select_row(trove_row(h, CRYSTAL, 12))
    check(h.client.check_ah() == 'ok', 'offered')
    check(h.client.ah(), 'asked for prices')
    h.settle()
    check(S.ahAsk ~= nil and S.ahAsk.stack == 900 and S.ahAsk.single == 90, 'the suggested prices')
    local stacks, singles = h.client.ah_split()
    check(stacks == 3 and singles == 3, 'three stacks and three singles: ' .. stacks .. ' ' .. singles)
    check(sv.ah == nil, 'nothing put up before the yes')
    h.client.set_ah_price('stack', 1000)
    check(h.client.confirm_ah(), 'yes')
    h.settle()
    check(sv.ah ~= nil and #sv.ah == 6, 'six listings: ' .. (sv.ah and #sv.ah or 0))
    check(sv.ah[1].stack and sv.ah[1].price == 1000, 'a stack at the price set')
    local n, qty = rows(sv)
    check(n == 1 and qty == 5, 'only the other item stays: ' .. n .. ' ' .. qty)
    check(string.find(S.status.text, 'Put up 2 of 2', 1, true) ~= nil, 'status: ' .. S.status.text)
end

section('Sell on AH: no known price and no price set: nothing goes')
do
    local sv = server()
    sv.rows[1] = { itemId = DROPS, qty = 3 }
    sv.nextRow = 2
    local h = harness(sv)
    h.settle()
    h.client.select_row(trove_row(h, DROPS))
    h.client.ah()
    h.settle()
    local ok, why = h.client.ah_ready()
    check(not ok and why ~= nil, 'not ready without a price')
    check(not h.client.confirm_ah(), 'no yes')
    h.client.set_ah_price('single', 50)
    check(h.client.ah_ready(), 'ready with a price')
    h.client.confirm_ah()
    h.settle()
    check(#sv.ah == 3 and sv.ah[1].price == 50, 'three singles at 50')
end

section('Sell on AH: an item the auction house does not take')
do
    local sv = server()
    sv.rows[1] = { itemId = DROPS, qty = 3 }
    sv.nextRow = 2
    sv.prices = { [DROPS] = { single = 1, stack = 1, listable = false } }
    local h = harness(sv)
    h.settle()
    h.client.select_row(trove_row(h, DROPS))
    h.client.ah()
    h.settle()
    check(h.client.S.ahAsk == nil, 'no question')
    check(string.find(h.client.S.status.text, 'auction house', 1, true) ~= nil, 'status: ' .. h.client.S.status.text)
end

print(string.format('test_sources: %d checks, %d failed', checks, failures))
os.exit(failures == 0 and 0 or 1)
