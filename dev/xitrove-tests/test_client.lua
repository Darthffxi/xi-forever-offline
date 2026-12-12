-- XITrove addon: client.lua against a scripted stand-in for the server (no game, no real server).
-- The same client code is tested against the real server module in the server repository
-- (scripts/tests/modules/xitrove_addon.lua); this file covers what needs exact control of time and of lost lines.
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

-- A tiny trove server: one account, an inventory, rows, a request log. Speaks protocol version 2: put, take, stat and
-- void must carry its scope, or they are answered err|epoch and nothing happens.
local function server()
    local sv = { inv = {}, rows = {}, nextRow = 1, rev = 1, log = {}, capacity = 1000, can = true, block = '-', lock = '-', applied = 0,
                 scope = '00000000000000a1', voided = {} }

    function sv.b36(n)
        local digits, out = '0123456789abcdefghijklmnopqrstuvwxyz', ''
        repeat
            local d = n % 36
            out = string.sub(digits, d + 1, d + 1) .. out
            n = (n - d) / 36
        until n == 0

        return out
    end

    -- the fingerprint of an inventory stack: a fixed one, or (sv.realFp) the real calculation over what the SERVER
    -- holds - item, quantity, signature (s.sig) and own data (s.extra)
    function sv.fp_of(s)
        if s.fp then
            return s.fp
        end

        return sv.realFp and P.fingerprint(s.id, s.count, s.sig or '', s.extra or EXTRA) or FP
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

        if sv.refuseAll then
            line('err|' .. sv.refuseAll .. '|-')
            return finish()
        end

        if w[1] ~= '2' then
            line('err|version|2')
            return finish()
        end

        if P.SCOPED[op] then
            sv.scoped = (sv.scoped or 0) + 1
            if w[4] ~= sv.scope then
                sv.epochRefused = (sv.epochRefused or 0) + 1
                line('err|epoch|-')
                return finish()
            end

            table.remove(w, 4) -- (the rest reads the words as they were before the scope was added)
        end

        if op == 'info' then
            local used = 0
            for _ in pairs(sv.rows) do
                used = used + 1
            end

            line(string.format('info|%d|%d|%d|%d|%s|%s|20|%s', used, sv.capacity, sv.rev, sv.can and 1 or 0, sv.block, sv.lock, sv.scope))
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
        elseif op == 'rows' and sv.bulk then
            -- (performance 1.2; a server with sv.bulk unset is an older one: it answers err|badreq below)
            local after, count = tonumber(w[4]), math.min(tonumber(w[5]), sv.bulkMax or 200)
            local ids = {}
            for id in pairs(sv.rows) do
                if id > after then
                    ids[#ids + 1] = id
                end
            end

            table.sort(ids)
            local n, previous, fields = math.min(#ids, count), after, {}
            for i = 1, n do
                local r = sv.rows[ids[i]]
                fields[#fields + 1] = sv.b36(ids[i] - previous) .. ',' .. sv.b36(r.itemId) .. ',' .. sv.b36(r.qty) .. (r.flags and (',' .. r.flags) or '')
                previous = ids[i]
                if #fields == (sv.perLine or 12) or i == n then
                    line('rs|' .. table.concat(fields, '|'))
                    fields = {}
                end
            end

            sv.bulkAnswers = (sv.bulkAnswers or 0) + 1
            if sv.afterBulk then
                sv.afterBulk(sv.bulkAnswers) -- (something that happens on the server between two parts of a reading)
            end

            line(string.format('rp|%d|%d|%d|%d|%d', n, #ids > count and 1 or 0, sv.rev, after, previous))
        elseif op == 'item' then
            local r = sv.rows[tonumber(w[4])]
            if r == nil then
                line('err|gone|-')
            else
                line(string.format('item|%d|%d|%d|99|-|-|%s', tonumber(w[4]), r.itemId, r.qty, FP))
                line('itemx|-|' .. EXTRA)
            end
        elseif op == 'inv' then
            local s = sv.inv[tonumber(w[4])]
            if s == nil then
                line('err|empty|-')
            else
                line(string.format('inv|%d|%d|%d|99|%s|1|%s', tonumber(w[4]), s.id, s.count, s.policy or '-', sv.fp_of(s)))
                line('invx|' .. (s.sig and P.hex(s.sig) or '-') .. '|' .. (s.extra or EXTRA))
            end
        elseif op == 'put' or op == 'take' then
            local reqid = w[4]
            local old = sv.log[reqid]
            if old then
                line(old.words == table.concat(w, ' ', 3) and (old.line .. '|1') or 'err|reqid|-')
                return finish()
            end

            if sv.voided[reqid] then
                line('err|cancelled|-')
                return finish()
            end

            if sv.refuseTransfer then
                line('err|' .. sv.refuseTransfer .. '|-')
                return finish()
            end

            local row, slot, qty, left
            if op == 'put' then
                slot, qty = tonumber(w[5]), tonumber(w[7])
                local s = sv.inv[slot]
                if s == nil or s.id ~= tonumber(w[6]) or qty > s.count or w[8] ~= sv.fp_of(s) then
                    line('err|stale|-')
                    return finish()
                end

                s.count = s.count - qty
                left = s.count
                if s.count == 0 then
                    sv.inv[slot] = nil
                end

                row = sv.nextRow
                sv.nextRow = row + 1
                sv.rows[row] = { itemId = tonumber(w[6]), qty = qty }
            else
                row, qty = tonumber(w[5]), tonumber(w[7])
                local r = sv.rows[row]
                if r == nil or r.itemId ~= tonumber(w[6]) then
                    line('err|gone|-')
                    return finish()
                end

                r.qty = r.qty - qty
                left = r.qty
                if r.qty == 0 then
                    sv.rows[row] = nil
                end

                slot = 9
                sv.inv[slot] = { id = tonumber(w[6]), count = qty }
            end

            sv.rev = sv.rev + 1
            sv.applied = sv.applied + 1
            local text = string.format('ok|%s|%s|%d|%d|%d|%d|%d', op, reqid, row, slot, qty, left, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = op, row = row, slot = slot, qty = qty, left = left, rev = sv.rev }
            line(text .. '|0')
        elseif op == 'merge' and sv.merge then
            -- (Merge Stacks; a server with sv.merge unset is an older one: err|badreq below.) The server's rule: the
            -- unmarked stacks below the stack size (sv.stack, 12), per item, filled up in id order.
            local reqid = w[4]
            local old   = sv.log[reqid]
            if old then
                line(old.words == table.concat(w, ' ', 3) and (old.line .. '|1') or 'err|reqid|-')
                return finish()
            end

            if sv.voided[reqid] then
                line('err|cancelled|-')
                return finish()
            end

            if sv.refuseTransfer then
                line('err|' .. sv.refuseTransfer .. '|-')
                return finish()
            end

            local stack, ids, before = sv.stack or 12, {}, 0
            for id in pairs(sv.rows) do
                ids[#ids + 1] = id
                before = before + 1
            end

            table.sort(ids)
            local byItem, order = {}, {}
            for _, id in ipairs(ids) do
                local r = sv.rows[id]
                if r.flags == nil and r.qty >= 1 and r.qty < stack then
                    if byItem[r.itemId] == nil then
                        byItem[r.itemId] = {}
                        order[#order + 1] = r.itemId
                    end

                    table.insert(byItem[r.itemId], id)
                end
            end

            local freed, items = 0, 0
            for _, itemId in ipairs(order) do
                local part, total = byItem[itemId], 0
                for _, id in ipairs(part) do
                    total = total + sv.rows[id].qty
                end

                local full, rest = math.floor(total / stack), total % stack
                if #part >= 2 and full + (rest > 0 and 1 or 0) < #part then
                    items = items + 1
                    for i, id in ipairs(part) do
                        local target = (i <= full) and stack or ((i == full + 1) and rest or 0)
                        if target == 0 then
                            sv.rows[id] = nil
                            freed = freed + 1
                        else
                            sv.rows[id].qty = target
                        end
                    end
                end
            end

            if freed == 0 then
                line('err|nothing|-')
                return finish()
            end

            sv.rev = sv.rev + 1
            sv.applied = sv.applied + 1
            sv.merges = (sv.merges or 0) + 1
            local text = string.format('merge|%s|%d|%d|%d|%d|%d', reqid, freed, items, before, before - freed, sv.rev)
            sv.log[reqid] = { words = table.concat(w, ' ', 3), line = text, op = 'merge', row = 0, slot = 0, qty = freed, left = before - freed, rev = sv.rev }
            line(text .. '|0')
        elseif op == 'stat' then
            local old = sv.log[w[4]]
            if old then
                line(string.format('stat|%s|1|%s|%d|%d|%d|%d|%d', w[4], old.op, old.row, old.slot, old.qty, old.left, old.rev))
            else
                line(string.format('stat|%s|0|-|0|0|0|0|%d', w[4], sv.rev))
            end
        elseif op == 'void' then
            if sv.log[w[4]] then
                line('void|' .. w[4] .. '|0')
            else
                sv.voided[w[4]] = true
                line('void|' .. w[4] .. '|1')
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
    local h = { clock = 100, wire = {}, times = {}, inbox = {}, files = opts.files or {}, name = opts.name or 'Tester', seed = opts.seed or 3,
                inputOpen = false, engaged = false }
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
            h.times[#h.times + 1] = h.clock
            if h.rejectNext then
                h.rejectNext = h.rejectNext - 1
                if h.rejectNext <= 0 then
                    h.rejectNext = nil
                end

                h.inbox[#h.inbox + 1] = '>> ' .. line
                h.inbox[#h.inbox + 1] = '...A command error occurred.'
                return
            end

            h.inbox[#h.inbox + 1] = h.name .. ' : !trove ' .. body
            if h.drop and h.drop(body) == 'request' then
                return
            end

            local lines = sv.answer(body)
            if h.drop and h.drop(body) == 'answer' then
                return
            end

            if h.mangle then
                lines = h.mangle(body, lines) or {}
            end

            for _, l in ipairs(lines) do
                h.inbox[#h.inbox + 1] = l
            end
        end,
        input_open = function() return h.inputOpen end,
        character = function() return h.name end,
        engaged = function() return h.engaged end,
        inventory = {
            max = function() return 30 end,
            get = function(slot)
                local s = (h.shown or sv.inv)[slot]
                if s == nil then
                    return nil
                end

                local extra = s.extra or EXTRA
                if h.noExtra then
                    extra = nil
                end

                return { id = s.id, count = s.count, extra = extra, flags = s.flags or 0 }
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
                if h.saveFails then
                    return false
                end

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
        -- how many of an item one stack holds, as the game's item data says (opts.stack; opts.noStack: not known)
        is_weapon = function(id) return id == 16535 or id == 19102 end,
        stack_size = (not opts.noStack) and function() return opts.stack or 12 end or nil,
        -- the item's flags, as the game's item data has them (opts.flags = { [item id] = flags })
        item_flags = function(id) return (opts.flags or {})[id] or 0 end,
        -- (the tests written before "direct" transfers ask the server about every selection first, as the addon still
        -- does for every stack that is not plain; the direct path has its own sections and switches it on)
        config = (function()
            local c = { direct = false }
            for k, v in pairs(opts.config or {}) do
                c[k] = v
            end

            return c
        end)(),
    })
    h.hidden, h.shownLines = 0, 0
    -- the note of a character in the world this server stands for
    function h.note(char)
        return h.files[(char or h.name) .. ':' .. sv.scope]
    end

    function h.run(seconds)
        for _ = 1, math.ceil((seconds or 1) / 0.25) do
            h.clock = h.clock + 0.25
            local arrived = h.inbox
            h.inbox = {}
            for _, l in ipairs(arrived) do
                if h.client.text_in(l) then
                    h.hidden = h.hidden + 1
                else
                    h.shownLines = h.shownLines + 1
                end
            end

            h.client.tick()
        end
    end

    function h.settle(limit)
        h.run(0.5)
        local spent = 0
        local function checking()
            local p = h.client.S.pending -- an unresolved transfer whose status question is due
            return p ~= nil and p.state == 'unresolved' and (p.nextCheck or 0) <= h.clock + 1
        end

        while spent < (limit or 90) and (h.client.busy() or #h.inbox > 0 or checking()) do
            h.run(0.5)
            spent = spent + 0.5
        end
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

    if opts.closed then
        return h -- the window stays closed
    end

    h.client.set_open(true)
    h.client.tick()
    h.client.set_open(false)
    h.client.set_open(true)
    return h
end

local function words(body)
    return (string.gsub(body, '^%d+ %w+ ', ''))
end

section('opening, pacing, hiding its own traffic')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    check(#h.wire == 0, 'nothing is sent before the settle time after logging in')
    h.settle()
    local S = h.client.S
    check(S.info and S.info.used == 0 and S.pageLoaded and S.avail == nil, 'info and the first page')
    check(h.sent('info') == 1 and h.sent('page') == 1, 'one info, one page: ' .. table.concat(h.wire, ' / '))
    for i = 2, #h.times do
        check(h.times[i] - h.times[i - 1] >= 1.0, 'two lines less than a second apart')
    end

    check(h.shownLines == 0 and h.hidden > 0, 'protocol lines and own echoes are hidden (' .. h.shownLines .. ' shown)')
    check(h.client.text_in('Bob : hello there') == false and h.client.text_in('Tester : hello') == false, 'ordinary chat is not hidden')

    -- the chat input is open: wait
    h.inputOpen = true
    local before = #h.wire
    h.client.refresh()
    h.run(5)
    check(#h.wire == before, 'a line was sent while the chat input was open')
    h.inputOpen = false
    h.settle()
    check(#h.wire > before, 'nothing sent after the chat input closed')

    -- the player chats: the next line waits a full interval
    h.clock = h.clock + 30
    h.client.tick()
    h.client.command_seen('/say hello')
    local at = h.clock
    h.client.refresh()
    h.settle()
    check(h.times[#h.times - 1] - at >= 1.0 or h.times[#h.times] - at >= 1.0, 'the interval after the player\'s own chat line')

    -- the same question asked many times is one question
    before = #h.wire
    for _ = 1, 10 do
        h.client.refresh()
    end

    h.settle()
    check(#h.wire - before <= 2, 'repeated refreshes were all sent: ' .. (#h.wire - before))

    -- periodic info while open, none while closed
    before = h.sent('info')
    h.run(25)
    check(h.sent('info') >= before + 2, 'no periodic info while the window is open')
    h.client.set_open(false)
    h.settle()
    before = #h.wire
    h.run(40)
    check(#h.wire == before, 'requests while the window is closed')
end

section('a reading request without an answer is asked again, then given up')
do
    local sv = server()
    local h = harness(sv)
    h.drop = function(body)
        return string.find(body, ' info', 1, true) and 'answer' or nil
    end

    h.settle()
    local S = h.client.S
    check(h.sent('info') == 3, 'info sent ' .. h.sent('info') .. ' times (1 + 2 retries)')
    check(S.info == nil and S.status.level == 'bad' and string.find(S.status.text, 'No answer', 1, true), 'status: ' .. S.status.text)
    local tags = {}
    for _, body in ipairs(h.wire) do
        local tag = string.match(body, '^2 (%w+) ')
        check(tags[tag] == nil, 'a tag was used twice')
        tags[tag] = true
    end

    check(h.client.blocked() == 'Waiting for the server...', 'transfers allowed without info')

    -- a late answer to an old tag is not used
    h.drop = nil
    local oldTag = string.match(h.wire[1], '^2 (%w+) ')
    h.client.text_in('XT1|' .. oldTag .. '|1|info|7|1000|9|1|-|-|20|' .. sv.scope)
    h.client.text_in('XT1|' .. oldTag .. '|end|1')
    check(h.client.S.info == nil, 'a late answer was used')
    h.client.refresh()
    h.settle()
    check(h.client.S.info ~= nil and h.client.S.info.used == 0, 'refresh after the server is back')
end

section('a line the game refused to send goes again (it never left this PC)')
do
    local sv = server()
    local h = harness(sv)
    h.rejectNext = 2
    h.settle()
    check(h.client.S.info ~= nil and h.client.S.stats.refused == 2, 'refused ' .. h.client.S.stats.refused)
    check(h.wire[1] == h.wire[2] and h.wire[2] == h.wire[3], 'the refused line was not the one sent again')
    check(h.times[3] - h.times[2] > 1.0, 'no longer interval after a refusal')
    check(h.shownLines == 0, 'the refusal echo was shown')

    -- a transfer the game refuses to send: also the same line, and applied once
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    h.settle()
    h.rejectNext = 1
    check(h.client.deposit() == true, 'deposit')
    h.settle()
    local n, last = h.sent('put')
    check(n == 2 and sv.applied == 1 and h.client.S.pending == nil and h.client.S.status.level == 'ok', 'puts ' .. n .. ', applied ' .. sv.applied)
    check(h.wire[#h.wire] ~= nil and last ~= nil, 'wire')

    -- refused every time: a transfer becomes unresolved (and is then found absent), never dropped silently
    sv.inv[2] = { id = 4096, count = 3 }
    h.client.select_inventory(2)
    h.settle()
    h.rejectNext = 4
    check(h.client.deposit() == true, 'second deposit')
    h.settle()
    local p = h.client.S.pending
    check(p ~= nil and p.state == 'absent' and sv.applied == 1, 'state after four refusals: ' .. tostring(p and p.state))
end

section('transfers: answered, refused, lost answer, lost request')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    -- (before the server has described the slot nothing can be SENT; since the responsiveness batch a press at this
    -- moment is remembered - 'ahead' - which has its own section below)
    check(h.client.check_deposit() == 'ahead' and h.sent('put') == 0, 'before the server described the slot: ' .. tostring(h.client.check_deposit()))
    h.settle()
    h.client.set_quantity(5)
    check(h.client.deposit() == true and h.note() ~= nil and h.note().state == 'sent' and h.note().scope == sv.scope, 'the note is written first')
    check(h.sent('put') == 0, 'the put left before the next tick')
    h.settle()
    local S = h.client.S
    check(S.pending == nil and h.note() == nil and S.status.text == 'Stored 5 x item4098.' and sv.applied == 1, 'answered: ' .. S.status.text)
    check(S.info.used == 1 and #S.rows == 1 and S.sel == nil, 'the window after a deposit')

    -- refused: nothing pending, the reason shown, the selection kept (unless it is stale)
    sv.refuseTransfer = 'full'
    h.client.select_inventory(1)
    h.settle()
    check(h.client.deposit() == true, 'deposit 2')
    h.settle()
    S = h.client.S
    check(S.pending == nil and S.status.text == P.message('full') and S.status.level == 'bad' and S.sel ~= nil and sv.applied == 1, 'refused: ' .. S.status.text)
    sv.refuseTransfer = nil

    -- the answer is lost
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'answer' or nil
    end

    check(h.client.deposit() == true, 'deposit 3')
    h.run(4)
    S = h.client.S
    check(S.pending and S.pending.state == 'sent' and S.status.level == 'muted', 'before the timeout: ' .. S.status.text)
    for _ = 1, 20 do
        if S.pending.state ~= 'sent' then
            break
        end

        h.run(0.25)
    end

    check(S.pending and S.pending.state == 'unresolved' and S.status.level == 'warn' and string.find(S.status.text, 'uncertain', 1, true), 'after the timeout')
    check(h.client.withdraw() == false and h.client.deposit() == false, 'another transfer while unresolved')
    h.settle()
    S = h.client.S
    check(S.pending == nil and string.find(S.status.text, 'confirmed by the server', 1, true) and sv.applied == 2, 'resolved: ' .. S.status.text)
    check(h.sent('put') == 3, 'puts on the wire: ' .. h.sent('put') .. ' (one per transfer)')

    -- the request is lost
    sv.inv[2] = { id = 4096, count = 3 }
    h.client.select_inventory(2)
    h.settle()
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'request' or nil
    end

    check(h.client.deposit() == true, 'deposit 4')
    h.settle()
    S = h.client.S
    check(S.pending and S.pending.state == 'absent' and h.note().state == 'absent' and sv.applied == 2, 'absent')
    h.run(120)
    check(h.sent('put') == 4, 'the addon resent by itself')
    h.drop = nil
    local _, first = h.sent('put')
    check(h.client.retry_pending() == true, 'retry')
    h.settle()
    local n, second = h.sent('put')
    check(n == 5 and words(first) == words(second) and sv.applied == 3 and h.client.S.pending == nil, 'the retry: ' .. tostring(second))

    -- the retry's answer is lost too: unresolved again, found, done - still one transfer
    sv.inv[3] = { id = 4097, count = 2 }
    h.client.select_inventory(3)
    h.settle()
    local lose = 'request'
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and lose or nil
    end

    h.client.deposit()
    h.settle()
    lose = 'answer'
    check(h.client.retry_pending() == true, 'retry 2')
    h.settle()
    check(h.client.S.pending == nil and sv.applied == 4 and string.find(h.client.S.status.text, 'confirmed', 1, true), 'retry with a lost answer')
end

section('a withdrawal, and two requests for one row')
do
    local sv = server()
    sv.rows[4] = { itemId = 4098, qty = 12 }
    sv.nextRow = 5
    local h = harness(sv)
    h.settle()
    local row = h.client.S.rows[1]
    h.client.select_row(row)
    h.settle()
    h.client.set_quantity(12)
    check(h.client.withdraw() == true and h.client.withdraw() == false, 'a double click')
    h.settle()
    check(sv.applied == 1 and h.sent('take') == 1 and #h.client.S.rows == 0 and h.client.S.status.text == 'Withdrew 12 x item4098.', 'withdraw')

    -- the row disappears between selecting and withdrawing
    sv.rows[7] = { itemId = 4096, qty = 3 }
    h.client.refresh()
    h.settle()
    h.client.select_row(h.client.S.rows[1])
    h.settle()
    sv.rows[7] = nil
    check(h.client.withdraw() == true, 'withdraw of a row that is gone')
    h.settle()
    check(h.client.S.status.text == P.message('gone') and h.client.S.sel == nil and h.client.S.pending == nil and sv.applied == 1, 'gone')

    -- selecting a row that is gone
    h.client.select_row({ id = 99, itemId = 4096, qty = 1 })
    h.settle()
    check(h.client.S.sel == nil and h.client.S.status.text == P.message('gone'), 'selecting a row that is gone')
end

section('uncertain answers and conflicting status')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    -- the server says "internal": the outcome is not known, so ask
    sv.refuseTransfer = 'internal'
    h.client.deposit()
    h.settle()
    check(h.client.S.pending and h.client.S.pending.state == 'absent', 'after "internal": ' .. tostring(h.client.S.pending and h.client.S.pending.state))
    sv.refuseTransfer = nil
    h.client.cancel_pending()
    h.settle()
    check(h.client.S.pending == nil, 'fixture: cancelled')

    -- status says the request id belongs to a different transfer: stop
    h.client.select_inventory(1)
    h.settle()
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'answer' or nil
    end

    h.mangle = function(body, lines)
        if string.find(body, ' stat ', 1, true) then
            local tag, id = string.match(body, '^2 (%w+) stat %x+ (%S+)')
            return { 'XT1|' .. tag .. '|1|stat|' .. id .. '|1|take|1|1|99|0|5', 'XT1|' .. tag .. '|end|1' }
        end

        return lines
    end

    h.client.deposit()
    h.settle()
    local S = h.client.S
    check(S.pending and S.pending.state == 'conflict' and S.status.level == 'bad', 'conflict: ' .. tostring(S.pending and S.pending.state))
    check(h.client.retry_pending() == false and h.client.cancel_pending() == false and h.client.deposit() == false, 'a way out of a conflict')
    local puts = h.sent('put')
    h.run(120)
    check(h.sent('put') == puts, 'a put after a conflict')
    h.mangle = nil
    h.client.check_pending()
    h.settle()
    check(h.client.S.pending == nil and h.client.S.status.level == 'ok', '"Check now" resolves it once the server answers properly')

    -- status questions back off
    local sv2 = server()
    sv2.inv[1] = { id = 4098, count = 12 }
    local h2 = harness(sv2)
    h2.settle()
    h2.client.select_inventory(1)
    h2.settle()
    h2.drop = function(body)
        return (string.find(body, ' put ', 1, true) or string.find(body, ' stat ', 1, true)) and 'answer' or nil
    end

    h2.client.deposit()
    h2.run(300)
    local stats = h2.sent('stat')
    check(stats >= 4 and stats <= 40, 'status questions in five minutes: ' .. stats)
    check(h2.client.S.pending.state == 'unresolved' and h2.sent('put') == 1 and h2.note() ~= nil, 'still unresolved, still one put')
end

section('zoning, logging out, another character')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'answer' or nil
    end

    h.client.deposit()
    h.run(1.5)
    check(h.sent('put') == 1, 'fixture: the put is out')
    h.client.zone(true)
    check(h.client.S.pending.state == 'unresolved', 'a transfer in flight when zoning is not unresolved')
    local before = #h.wire
    h.run(20)
    check(#h.wire == before, 'lines sent while zoning')
    h.client.zone(false)
    h.run(1.5)
    check(#h.wire == before, 'a line right after zoning in (before the settle time)')
    h.settle()
    check(h.client.S.pending == nil and sv.applied == 1 and h.sent('put') == 1, 'resolved after the zone')

    -- another character logs in: nothing of the first one is kept; its own note is found
    h.drop = nil
    h.files['Other:' .. sv.scope] = { v = 2, char = 'Other', scope = sv.scope, reqid = 'xold-1', op = 'take', args = { 'xold-1', 4, 4098, 2 },
                                      qty = 2, itemId = 4098, row = 4 }
    h.name = 'Other'
    h.run(0.5)
    local S = h.client.S
    check(S.info == nil and #S.rows == 0 and S.sel == nil and S.scope == nil, 'state of the previous character was kept')
    check(S.pending == nil and h.client.blocked() ~= nil, 'a note was used before the server said which world this is')
    h.settle()
    check(h.client.S.pending and h.client.S.pending.reqid == 'xold-1' and h.client.S.pending.state == 'absent', 'the old transfer is found absent')
    check(h.client.cancel_pending() == true and h.client.S.pending ~= nil, 'the cancellation waits for the server')
    h.settle()
    check(h.client.S.pending == nil and h.note('Other') == nil and sv.voided['xold-1'] == true, 'cancel')

    -- logged out
    h.name = nil
    h.run(1)
    check(h.client.S.char == nil and h.client.blocked() == 'Log in first.', 'logged out')
    before = #h.wire
    h.client.refresh()
    h.run(10)
    check(#h.wire == before, 'requests while logged out')
end

section('request ids and tags')
do
    local sv = server()
    local h = harness(sv)
    h.settle()
    local seen = {}
    for _ = 1, 2000 do
        local id = h.client.new_reqid()
        check(P.valid_reqid(id), 'invalid request id ' .. id)
        check(not seen[id], 'request id repeated')
        seen[id] = true
    end

    -- another instance with the same random numbers at another time
    local h2 = harness(server(), { seed = 3 })
    h2.clock = 5000
    check(not seen[h2.client.new_reqid()], 'two sessions made the same request id')
    check(P.body('abcd1', 'put', { h.client.new_reqid(), 80, 65535, 99, FP }, FP) ~= nil, 'the longest put fits a line')
    check(P.body('abcd1', 'take', { h.client.new_reqid(), 4294967295, 65535, 99 }, FP) ~= nil, 'the longest take fits a line')
end

section('unavailable: visitor, disabled, version')
do
    for _, code in ipairs({ 'visitor', 'disabled', 'version', 'account', 'halted' }) do
        local sv = server()
        sv.inv[1] = { id = 4098, count = 12 }
        sv.refuseAll = code
        local h = harness(sv)
        h.settle()
        local S = h.client.S
        check(S.avail == code and #S.rows == 0 and S.status.text == P.message(code), code .. ': state')
        h.client.select_inventory(1)
        h.settle()
        check(h.client.deposit() == false and h.sent('put') == 0 and h.sent('inv') == 0 and h.sent('page') == 0, code .. ': requests')
    end
end

-- runs until the next line of that kind has just been sent: its answer has arrived but is not read yet
local function fly(h, op)
    local n = h.sent(op)
    for _ = 1, 40 do
        if h.sent(op) > n then
            return
        end

        h.run(0.25)
    end

    error('no ' .. op .. ' line was sent')
end

section('review 1: the same item selected again before its answer arrived')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    sv.inv[2] = { id = 4096, count = 3 }
    sv.rows[4] = { itemId = 4098, qty = 12 }
    sv.rows[6] = { itemId = 4097, qty = 2 }
    sv.nextRow = 7
    local h = harness(sv)
    h.settle()

    -- the same slot twice
    local before = h.sent('inv')
    h.client.select_inventory(1)
    fly(h, 'inv') -- the question is on its way, the answer not yet read
    h.client.select_inventory(1)
    local second = h.client.S.sel
    h.settle()
    check(h.client.S.sel == second and second.view ~= nil and second.view.slot == 1, 'the second selection of a slot never got its answer')
    check(h.sent('inv') == before + 1, 'the same slot was asked ' .. (h.sent('inv') - before) .. ' times')
    check(h.client.check_deposit() == 'ok', 'deposit check after a repeated selection: ' .. tostring(h.client.check_deposit()))

    -- the same slot twice before the question was even sent
    h.client.clear_selection()
    before = h.sent('inv')
    h.client.select_inventory(2)
    h.client.select_inventory(2)
    h.client.select_inventory(2)
    h.settle()
    check(h.client.S.sel.view ~= nil and h.client.S.sel.view.slot == 2 and h.sent('inv') == before + 1, 'three clicks on one slot')

    -- A -> B -> A before the first answer for A
    h.client.clear_selection()
    h.run(2)
    before = h.sent('inv')
    h.client.select_inventory(1)
    fly(h, 'inv')
    h.client.select_inventory(2)
    h.client.select_inventory(1)
    local last = h.client.S.sel
    h.settle()
    check(h.client.S.sel == last and last.slot == 1 and last.view ~= nil and last.view.slot == 1 and last.view.itemId == 4098, 'A-B-A: the last A has no answer')
    check(h.sent('inv') == before + 1, 'A-B-A: ' .. (h.sent('inv') - before) .. ' questions (B was never needed)')

    -- A -> B: the late answer for A does not land on B
    h.client.clear_selection()
    h.run(2)
    h.client.select_inventory(1)
    fly(h, 'inv')
    h.client.select_inventory(2)
    local selB = h.client.S.sel
    -- (B is not described yet: nothing can be sent for it on A's answer. A PRESS now would be remembered until B's own
    -- answer - the press-ahead section below checks that it is carried out for B, and only then.)
    check(selB.view == nil and h.client.check_deposit() == 'ahead' and h.sent('put') == 0, 'B is ready before its own answer')
    h.settle()
    check(h.client.S.sel == selB and selB.view ~= nil and selB.view.slot == 2 and selB.view.itemId == 4096, 'B got the answer of A: ' .. tostring(selB.view and selB.view.slot))

    -- the stack changed between the two selections of one slot: the old answer does not pass for the new stack
    h.client.clear_selection()
    h.run(2)
    h.client.select_inventory(1)
    fly(h, 'inv')
    h.shown = { [1] = { id = 4098, count = 7 }, [2] = sv.inv[2] } -- the game now shows 7 (the server still says 12)
    h.client.select_inventory(1)
    h.settle()
    local verdict = h.client.check_deposit()
    check(verdict == 'stale', 'an answer about the earlier stack was accepted for the new one: ' .. tostring(verdict))
    check(h.client.deposit() == false and h.sent('put') == 0 and h.client.S.confirm == nil, 'a stale selection was sent or offered for confirmation')
    h.shown = nil

    -- no game data at all: a repeated selection must not carry an old confirmation over
    h.noExtra = true
    h.client.select_inventory(1)
    h.settle()
    check(h.client.deposit() == false and h.client.S.confirm ~= nil, 'fixture: confirmation asked')
    h.client.select_inventory(1)
    check(h.client.S.confirm == nil and h.client.confirm_deposit() == false and h.sent('put') == 0, 'a confirmation survived a new selection')
    h.settle()
    h.noExtra = false

    -- trove rows: the same row twice, A -> B -> A, A -> B
    local rowA, rowB = h.client.S.rows[1], h.client.S.rows[2]
    check(rowA.id == 4 and rowB.id == 6, 'fixture: rows')
    before = h.sent('item')
    h.client.select_row(rowA)
    fly(h, 'item')
    h.client.select_row(rowA)
    second = h.client.S.sel
    h.settle()
    check(h.client.S.sel == second and second.view ~= nil and second.view.id == 4 and h.sent('item') == before + 1, 'the same row twice')
    check(h.client.check_withdraw() == 'ok', 'withdraw check after a repeated selection')

    h.client.clear_selection()
    h.run(2)
    before = h.sent('item')
    h.client.select_row(rowA)
    fly(h, 'item')
    h.client.select_row(rowB)
    h.client.select_row(rowA)
    last = h.client.S.sel
    h.settle()
    check(h.client.S.sel == last and last.view ~= nil and last.view.id == 4 and h.sent('item') == before + 1, 'rows A-B-A')

    h.client.clear_selection()
    h.run(2)
    h.client.select_row(rowA)
    fly(h, 'item')
    h.client.select_row(rowB)
    selB = h.client.S.sel
    check(selB.view == nil and h.client.check_withdraw() == 'ahead' and h.sent('take') == 0, 'a withdrawal went out before the row was described')
    h.settle()
    check(h.client.S.sel == selB and selB.view ~= nil and selB.view.id == 6 and selB.view.itemId == 4097, 'row B got the answer of row A')
    check(sv.applied == 0 and h.sent('put') == 0 and h.sent('take') == 0, 'something was transferred by selecting')

    -- a late answer after the selection was cleared changes nothing
    h.client.select_row(rowA)
    fly(h, 'item')
    h.client.clear_selection()
    h.settle()
    check(h.client.S.sel == nil, 'an answer brought a cleared selection back')

    -- and the selection still works for a real transfer afterwards
    h.client.select_row(rowA)
    h.client.select_row(rowA)
    h.settle()
    check(h.client.withdraw() == true, 'withdraw after repeated selection')
    h.settle()
    check(sv.applied == 1 and h.client.S.status.level == 'ok', 'the withdrawal')
end

section('review 2: a note belongs to one world and one character')
do
    -- a transfer is left unresolved in world A
    local svA = server()
    svA.inv[1] = { id = 4098, count = 12 }
    local files = {}
    local h = harness(svA, { files = files })
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'request' or nil
    end

    h.client.deposit()
    h.run(1.5)
    check(h.note() ~= nil and h.note().scope == svA.scope, 'fixture: the note of world A')

    -- the same installation, the same character name, another world (or another account's character of that name)
    local svB = server()
    svB.scope = '00000000000000b2'
    svB.inv[1] = { id = 4098, count = 12 }
    svB.rows[4] = { itemId = 4098, qty = 12 }
    local hB = harness(svB, { files = files })
    hB.settle()
    local S = hB.client.S
    check(S.scope == svB.scope and S.pending == nil, 'the note of world A was picked up in world B')
    check(hB.sent('stat') == 0 and hB.sent('put') == 0 and hB.sent('take') == 0 and hB.sent('void') == 0, 'world B was asked about world A\'s transfer')
    check(hB.client.retry_pending() == false and hB.client.cancel_pending() == false, 'retry or cancel offered in the wrong world')
    check(files['Tester:' .. svA.scope] ~= nil, 'the note of world A was removed in world B')
    -- world B works on its own, with its own note, and leaves A's alone
    hB.client.select_inventory(1)
    hB.settle()
    check(hB.client.deposit() == true and files['Tester:' .. svB.scope] ~= nil, 'a transfer in world B')
    hB.settle()
    check(svB.applied == 1 and files['Tester:' .. svB.scope] == nil and files['Tester:' .. svA.scope] ~= nil and svA.applied == 0, 'notes after world B\'s transfer')

    -- back in world A: its note is found and resolved there
    local h2 = harness(svA, { files = files })
    h2.settle()
    check(h2.client.S.pending ~= nil and h2.client.S.pending.state == 'absent' and h2.sent('stat') >= 1 and h2.sent('put') == 0, 'world A again')

    -- a note whose inside does not match where it lies is not believed
    files['Tester:' .. svB.scope] = files['Tester:' .. svA.scope] -- (says scope A, lies under B)
    local h3 = harness(svB, { files = files })
    h3.settle()
    check(h3.client.S.pending == nil and h3.sent('stat') == 0, 'a note with another scope inside was used')
    files['Tester:' .. svB.scope] = nil
    -- an old note without a scope is not believed either
    files['Tester:' .. svB.scope] = { v = 1, char = 'Tester', reqid = 'xold-9', op = 'put', args = { 'xold-9', 1, 4098, 2, '0123456789abcdef' }, qty = 2, itemId = 4098 }
    local h4 = harness(svB, { files = files })
    h4.settle()
    check(h4.client.S.pending == nil and h4.sent('stat') == 0, 'a note without a scope was used')
    files['Tester:' .. svB.scope] = nil

    -- the identity changes under a running addon (no logout seen): everything of the old world is dropped first
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h5 = harness(sv, { files = {} })
    h5.settle()
    h5.client.select_inventory(1)
    h5.settle()
    h5.drop = function(body)
        return (string.find(body, ' put ', 1, true) or string.find(body, ' stat ', 1, true)) and 'answer' or nil
    end

    h5.client.deposit()
    h5.run(8)
    check(h5.client.S.pending ~= nil and h5.client.S.pending.state == 'unresolved', 'fixture: unresolved in the first world')
    local oldScope = sv.scope
    local stats = h5.sent('stat')
    h5.client.zone(true)
    h5.run(2)
    sv.scope = '00000000000000c3' -- the next area answers as another world
    sv.log = {}
    h5.drop = nil
    h5.client.zone(false)
    local wireBefore = #h5.wire
    h5.settle()
    check(string.find(h5.wire[wireBefore + 1] or '', ' info$') ~= nil, 'the first line after a change of area is not "info": ' .. tostring(h5.wire[wireBefore + 1]))
    check(h5.client.S.scope == sv.scope and h5.client.S.pending == nil, 'the unresolved transfer followed the character into another world')
    check(h5.sent('stat') == stats and h5.sent('put') == 1 and h5.sent('void') == 0, 'the other world was asked about the transfer')
    check(h5.files['Tester:' .. oldScope] ~= nil and h5.files['Tester:' .. oldScope].state == 'unresolved', 'the note of the first world was lost')
    -- and back: the note is found again and resolved by the world it belongs to
    h5.client.zone(true)
    h5.run(1)
    sv.scope = oldScope
    h5.client.zone(false)
    h5.settle()
    check(h5.client.S.pending ~= nil and h5.client.S.pending.state == 'absent', 'back in the first world: ' .. tostring(h5.client.S.pending and h5.client.S.pending.state))

    -- nothing but "info" goes out while the server has not named itself, and what waited is given up when it does not
    local sv6 = server()
    sv6.inv[1] = { id = 4098, count = 12 }
    local h6 = harness(sv6, { files = {} })
    h6.settle()
    h6.client.zone(true)
    h6.client.zone(false)
    h6.drop = function(body)
        return string.find(body, ' info', 1, true) and 'answer' or nil
    end

    wireBefore = #h6.wire
    h6.client.select_inventory(1)
    check(h6.client.blocked() == 'Waiting for the server...', 'transfers possible before the server named itself')
    h6.settle()
    local other = 0
    for i = wireBefore + 1, #h6.wire do
        if not string.find(h6.wire[i], ' info$') then
            other = other + 1
        end
    end

    check(other == 0 and #h6.wire > wireBefore, other .. ' lines other than "info" went to a server that had not named itself')
    check(not h6.client.busy() and h6.client.S.sel.err == 'noanswer', 'the waiting question was not given up')

    -- a note is found at login with the window closed, but only by asking "info" first
    local sv7 = server()
    local files7 = { ['Tester:' .. sv7.scope] = { v = 2, char = 'Tester', scope = sv7.scope, reqid = 'xold-7', op = 'take', args = { 'xold-7', 4, 4098, 2 },
                                                   qty = 2, itemId = 4098, row = 4 } }
    local h7 = harness(sv7, { files = files7, closed = true })
    h7.settle()
    check(h7.wire[1] ~= nil and string.find(h7.wire[1], ' info$') ~= nil and h7.sent('stat') >= 1, 'a note with the window closed: ' .. tostring(h7.wire[1]))
    check(h7.client.S.pending ~= nil and h7.client.S.pending.state == 'absent', 'resolved with the window closed')
    local h8 = harness(server(), { files = {}, closed = true })
    h8.run(30)
    check(#h8.wire == 0, 'lines were sent at login with no note and the window closed')
end

section('review 3: cancelling is done by the server')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'request' or nil
    end

    h.client.deposit()
    h.settle()
    local S = h.client.S
    check(S.pending.state == 'absent' and not string.find(S.status.text, 'never', 1, true) and not string.find(S.status.text, 'nothing was moved', 1, true),
        'a definitive claim before the server confirmed anything: ' .. S.status.text)
    local _, lostPut = h.sent('put')

    -- the cancellation is not confirmed: the transfer is kept
    h.drop = function(body)
        return string.find(body, ' void ', 1, true) and 'request' or nil
    end

    check(h.client.cancel_pending() == true and S.pending.state == 'voiding', 'cancel starts')
    check(h.client.cancel_pending() == false and h.client.retry_pending() == false and h.client.deposit() == false, 'actions while cancelling')
    h.settle()
    check(h.client.S.pending ~= nil and h.client.S.pending.state == 'absent' and h.note() ~= nil and h.client.S.status.level == 'warn',
        'the transfer was dropped without the server\'s confirmation')

    -- the lost put arrives late, before the cancellation: the server says so, and it is resolved as done
    local late = server()
    late.inv[1] = { id = 4098, count = 12 }
    local hl = harness(late)
    hl.settle()
    hl.client.select_inventory(1)
    hl.settle()
    hl.client.set_quantity(5)
    hl.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'request' or nil
    end

    hl.client.deposit()
    hl.settle()
    hl.drop = nil
    local _, latePut = hl.sent('put')
    late.answer(latePut) -- the line reaches the server after all
    check(late.applied == 1, 'fixture: the late put was carried out')
    check(hl.client.cancel_pending() == true, 'cancel')
    hl.settle()
    check(hl.client.S.pending == nil and hl.client.S.status.level == 'ok' and string.find(hl.client.S.status.text, 'Stored 5 x', 1, true),
        'a transfer that was carried out was reported as cancelled: ' .. hl.client.S.status.text)
    check(late.applied == 1 and hl.sent('put') == 1, 'transfers')

    -- the cancellation is confirmed: only now is the transfer dropped; the late put is refused by the server
    h.drop = nil
    check(h.client.cancel_pending() == true, 'cancel again')
    h.settle()
    check(h.client.S.pending == nil and h.note() == nil and h.client.S.status.text == 'Transfer cancelled. Nothing was moved.', 'cancelled: ' .. h.client.S.status.text)
    local answer = sv.answer(lostPut)
    check(string.find(answer[1], 'err|cancelled', 1, true) ~= nil and sv.applied == 0 and sv.inv[1].count == 12, 'the late put was carried out after the cancellation')
    check(P.message('cancelled') ~= nil and not string.find(P.message('cancelled'), 'refused (', 1, true), 'no sentence for "cancelled"')

    -- a new deposit of the same stack afterwards is one transfer, with a new request id
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    check(h.client.deposit() == true, 'deposit after a cancellation')
    h.settle()
    local n, newPut = h.sent('put')
    check(sv.applied == 1 and sv.inv[1].count == 7 and words(newPut) ~= words(lostPut), 'the deposit after a cancellation')
    sv.answer(lostPut)
    check(sv.applied == 1 and sv.inv[1].count == 7, 'the cancelled put was carried out later')
end

-- ---------------------------------------------------------------------------------------------------------------
-- M3 (protocol 2): the server refuses a request whose scope is not its own any more (the world was restored). The
-- addon then asks who the server is and repeats nothing by itself. [simulated server: the tiny server of this file]
-- ---------------------------------------------------------------------------------------------------------------
section('M3: every put, take, stat and void carries the scope of the last info')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    check(h.client.deposit() == true, 'deposit')
    h.settle()
    local _, putLine = h.sent('put')
    check(string.match(putLine, '^2 %w+ put ' .. sv.scope .. ' x') ~= nil, 'the put carries the scope: ' .. tostring(putLine))
    h.client.select_row(h.client.S.rows[1])
    h.settle()
    check(h.client.withdraw() == true, 'withdraw')
    h.settle()
    local _, takeLine = h.sent('take')
    check(string.match(takeLine, '^2 %w+ take ' .. sv.scope .. ' x') ~= nil, 'the take carries the scope: ' .. tostring(takeLine))
    check(sv.scoped == 2 and sv.epochRefused == nil and sv.applied == 2, 'two scoped requests, none refused')
    for _, body in ipairs(h.wire) do
        check(string.sub(body, 1, 2) == '2 ' and #body <= P.MAX_LINE, 'version 2 and within the line limit: ' .. body)
    end
end

section('M3: a transfer refused as stale (epoch) is not repeated; the server is asked who it is')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    local old = sv.scope
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    -- the world is restored behind the addon's back: the same inventory, another epoch, no memory of earlier requests
    sv.scope = '00000000000000b2'
    local infosBefore = h.sent('info')
    check(h.client.deposit() == true, 'the deposit is sent (the addon cannot know yet)')
    h.settle()
    local S = h.client.S
    check(sv.epochRefused == 1 and sv.applied == 0 and sv.inv[1].count == 12, 'the server refused it and moved nothing')
    check(S.pending == nil and h.files['Tester:' .. old] == nil and h.files['Tester:' .. sv.scope] == nil, 'no note is left for a refused transfer')
    check(h.sent('put') == 1, 'the put was sent again by itself: ' .. h.sent('put'))
    check(h.sent('info') > infosBefore and S.scope == sv.scope and S.scopeFresh == true, 'the server was asked who it is; the new scope is adopted')
    h.run(200)
    check(h.sent('put') == 1 and sv.applied == 0, 'nothing was repeated later either')
    -- a transfer the player starts now is a new one, under the new scope
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    check(h.client.deposit() == true, 'a new deposit')
    h.settle()
    local n, line = h.sent('put')
    check(n == 2 and string.find(line, ' put ' .. sv.scope .. ' ', 1, true) and sv.applied == 1 and sv.inv[1].count == 7, 'the new deposit under the new scope')
end

section('M3: a note from before a restore is asked about once, refused as stale, and never sent again')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    local old = sv.scope
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'answer' or nil
    end

    check(h.client.deposit() == true, 'deposit whose answer is lost')
    for _ = 1, 60 do
        if h.client.S.pending == nil or h.client.S.pending.state ~= 'sent' then
            break
        end

        h.run(0.25)
    end

    check(h.client.S.pending and h.client.S.pending.state == 'unresolved' and sv.applied == 1, 'fixture: unresolved, carried out on the server')
    local _, lostPut = h.sent('put')
    -- whole-world restore to before that transfer: the item is back, the log has no row, the epoch is another
    sv.inv[1] = { id = 4098, count = 12 }
    sv.rows, sv.log, sv.applied, sv.scope = {}, {}, 0, '00000000000000c3'
    h.drop = nil
    h.settle()
    local S = h.client.S
    check(sv.epochRefused == 1, 'the status question went out under the old scope and was refused: ' .. tostring(sv.epochRefused))
    check(S.pending == nil and S.scope == sv.scope, 'the note is not acted on in the restored world')
    check(h.files['Tester:' .. old] ~= nil and h.files['Tester:' .. sv.scope] == nil, 'the old note stays where it was, under the old scope only')
    check(h.client.retry_pending() == false and h.client.cancel_pending() == false, 'nothing to send again or to cancel')
    h.run(300)
    check(h.sent('put') == 1 and sv.applied == 0 and sv.inv[1].count == 12, 'the old transfer was never sent again')
    -- even if the old line itself arrived (a macro, a line held somewhere): the server refuses it
    sv.answer(lostPut)
    check(sv.applied == 0 and sv.inv[1].count == 12 and sv.epochRefused == 2, 'the old line executed in the restored world')
end

section('M3: a cancellation refused as stale keeps nothing going')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    h.drop = function(body)
        return string.find(body, ' put ', 1, true) and 'request' or nil
    end

    check(h.client.deposit() == true, 'deposit whose request is lost')
    h.settle()
    check(h.client.S.pending and h.client.S.pending.state == 'absent', 'fixture: absent')
    h.drop = nil
    sv.scope = '00000000000000d4'
    check(h.client.cancel_pending() == true, 'the cancellation is sent')
    h.settle()
    check(sv.epochRefused == 1 and next(sv.voided) == nil, 'the server refused the stale cancellation and recorded nothing')
    check(h.client.S.pending == nil and h.client.S.scope == sv.scope and h.sent('put') == 1 and sv.applied == 0, 'the addon follows the server; nothing was sent again')
end

section('M3: a server that speaks version 1 only, or answers version, gets no transfer')
do
    local sv = server()
    sv.inv[1] = { id = 4098, count = 12 }
    sv.refuseAll = 'version'
    local h = harness(sv)
    h.settle()
    h.client.select_inventory(1)
    h.settle()
    check(h.client.deposit() == false and h.sent('put') == 0 and h.client.S.avail == 'version', 'version mismatch: nothing is sent')
    -- and the tiny server itself refuses a version 1 line (what an addon from before M3 would send)
    sv.refuseAll = nil
    local out = sv.answer('1 abcd1 put x1 1 4098 5 ' .. FP)
    check(#out == 2 and string.find(out[1], 'err|version|2', 1, true) and sv.applied == 0, 'a version 1 put: ' .. tostring(out[1]))
end

section('(1.1) the whole trove is read page after page, with the same page request')
do
    local function fill(sv, n)
        for i = 1, n do
            sv.rows[sv.nextRow] = { itemId = 4000 + i, qty = 1 + i % 12 }
            sv.nextRow = sv.nextRow + 1
        end
    end

    local function same_as_server(h, sv)
        local ids = {}
        for id in pairs(sv.rows) do
            ids[#ids + 1] = id
        end

        table.sort(ids)
        local rows = h.client.S.cat.rows
        if #rows ~= #ids then
            return false, #rows .. ' rows, the server has ' .. #ids
        end

        for i, id in ipairs(ids) do
            if rows[i].id ~= id or rows[i].itemId ~= sv.rows[id].itemId or rows[i].qty ~= sv.rows[id].qty then
                return false, 'row ' .. i .. ' differs'
            end
        end

        return true, #rows .. ' rows'
    end

    -- off unless the window asks for it: one page, as always
    local sv = server()
    fill(sv, 45)
    local h = harness(sv)
    h.settle()
    local S = h.client.S
    check(h.sent('page') == 1 and S.cat.on == false and S.cat.loaded == false and #S.cat.rows == 0 and #S.rows == 20, 'off: one page of 20, nothing more')

    -- switched on: every stack, three questions for 45 stacks, each a second apart like every other line
    h.client.set_catalog(true)
    h.settle()
    S = h.client.S
    local ok, why = same_as_server(h, sv)
    check(S.cat.loaded and not S.cat.loading and ok, 'all 45 stacks read: ' .. tostring(why))
    check(h.sent('page') == 4, 'page questions: ' .. h.sent('page') .. ' (the one from before, then 0, 20, 40)')
    local asked = {}
    for _, body in ipairs(h.wire) do
        local after, count = string.match(body, '^2 %w+ page (%d+) (%d+)$')
        if after then
            asked[#asked + 1] = after .. '/' .. count
        end
    end

    check(table.concat(asked, ' ') == '0/20 0/20 20/20 40/20', 'what was asked: ' .. table.concat(asked, ' '))
    for i = 2, #h.times do
        check(h.times[i] - h.times[i - 1] >= 1.0, 'two lines less than a second apart')
    end

    check(S.cat.rev == sv.rev and S.cat.got == 45 and S.pageLoaded and #S.rows == 20, 'revision and the first page as before')
    for _, body in ipairs(h.wire) do
        -- (1.2: "rows" is tried once; this stand-in is an older server, so the reading goes on page by page)
        check(string.match(body, '^2 %w+ info$') or string.match(body, '^2 %w+ page %d+ %d+$') or string.match(body, '^2 %w+ rows %x+ 0 %d+$'),
            'only reading requests: ' .. body)
    end

    -- nothing is asked again while nothing changes
    local before = h.sent('page')
    h.run(25)
    check(h.sent('page') == before and h.client.S.cat.loaded, 'no reading without a reason')

    -- a stack from beyond the first page can be selected and taken out: the server is asked about that exact row
    local far = h.client.S.cat.rows[44]
    h.client.select_row(far)
    h.settle()
    S = h.client.S
    check(S.sel and S.sel.row == far.id and S.sel.view ~= nil and S.sel.view.qty == far.qty, 'a row of the third page, described by the server')
    local qty = far.qty
    check(h.client.withdraw() == true, 'withdraw it')
    -- the picture is right at once (before the trove is read again), and right after the reading too
    h.run(2.5)
    S = h.client.S
    local still = false
    for _, row in ipairs(S.cat.rows) do
        still = still or row.id == far.id
    end

    check(S.pending == nil and sv.applied == 1 and sv.rows[far.id] == nil, 'the withdrawal was carried out: ' .. S.status.text)
    check(not still and #S.cat.rows == 44, 'the row is gone from the picture at once: ' .. #S.cat.rows)
    h.settle()
    ok, why = same_as_server(h, sv)
    check(h.client.S.cat.loaded and ok and h.client.S.cat.rev == sv.rev, 'read again after the transfer: ' .. tostring(why))

    -- a part taken out of a stack: what is left shows at once
    sv.rows[3].qty = 9
    sv.rev = sv.rev + 1
    h.client.refresh()
    h.settle()
    h.client.select_row(h.client.S.cat.rows[3])
    h.settle()
    h.client.set_quantity(4)
    check(h.client.withdraw() == true, 'withdraw 4 of 9')
    h.run(2.5)
    check(h.client.S.cat.rows[3].id == 3 and h.client.S.cat.rows[3].qty == 5, 'five left in the picture: ' .. tostring(h.client.S.cat.rows[3].qty))
    h.settle()

    -- a deposit: the new stack is in the picture at once, marked as not yet confirmed, then confirmed by the reading
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    check(h.client.deposit() == true, 'deposit 5')
    h.run(2.5)
    S = h.client.S
    local last = S.cat.rows[#S.cat.rows]
    -- (1.2: a plain stack whose row the server's own answer names is in the list for good, without a reading)
    check(S.pending == nil and last.itemId == 4098 and last.qty == 5 and last.fresh == nil, 'the new stack, known from the server\'s answer')
    h.settle()
    last = h.client.S.cat.rows[#h.client.S.cat.rows]
    ok, why = same_as_server(h, sv)
    check(ok and last.itemId == 4098 and last.fresh == nil, 'confirmed by the reading: ' .. tostring(why))
end

section('(1.1) the whole trove: changes, lost lines, an empty trove, another world')
do
    local function fill(sv, n)
        for i = 1, n do
            sv.rows[sv.nextRow] = { itemId = 4000 + i, qty = 1 }
            sv.nextRow = sv.nextRow + 1
        end
    end

    -- an empty trove: complete after the first page
    local sv = server()
    local h = harness(sv)
    h.client.set_catalog(true)
    h.settle()
    check(h.client.S.cat.loaded and #h.client.S.cat.rows == 0 and h.sent('page') == 1, 'empty: one question')

    -- exactly one page of rows: complete without a second question
    sv = server()
    fill(sv, 20)
    h = harness(sv)
    h.client.set_catalog(true)
    h.settle()
    check(h.client.S.cat.loaded and #h.client.S.cat.rows == 20 and h.sent('page') == 1, 'exactly 20: ' .. h.sent('page') .. ' question(s)')

    -- the trove changes while it is being read: the reading starts again and ends with what is there now
    sv = server()
    fill(sv, 45)
    h = harness(sv)
    h.client.set_catalog(true)
    local changed = false
    for _ = 1, 400 do
        h.run(0.25)
        if not changed and h.client.S.cat.loading and h.client.S.cat.got >= 20 and h.client.S.cat.got < 45 then
            sv.rows[sv.nextRow] = { itemId = 4999, qty = 7 } -- (another character of the account stores something)
            sv.nextRow = sv.nextRow + 1
            sv.rev = sv.rev + 1
            changed = true
        end
    end

    h.settle()
    local S = h.client.S
    check(changed and S.cat.loaded and #S.cat.rows == 46 and S.cat.rev == sv.rev and S.cat.rows[46].itemId == 4999, 'a change while reading: ' .. #S.cat.rows .. ' rows')
    local seen = {}
    for _, row in ipairs(S.cat.rows) do
        check(not seen[row.id], 'a row twice: ' .. row.id)
        seen[row.id] = true
    end

    -- an answer that is lost is asked for again (a reading request), and the reading completes
    sv = server()
    fill(sv, 45)
    h = harness(sv)
    local dropped = 0
    h.drop = function(body)
        if string.match(body, ' page 20 ') and dropped < 1 then
            dropped = dropped + 1
            return 'answer'
        end
    end

    h.client.set_catalog(true)
    h.settle()
    check(dropped == 1 and h.client.S.cat.loaded and #h.client.S.cat.rows == 45, 'one lost answer: ' .. #h.client.S.cat.rows .. ' rows')

    -- a server that stops answering: the reading is given up (never half a trove passed off as the whole), Refresh reads again
    sv = server()
    fill(sv, 45)
    h = harness(sv)
    h.drop = function(body)
        if string.match(body, ' page 20 ') then
            return 'answer'
        end
    end

    h.client.set_catalog(true)
    h.settle()
    S = h.client.S
    check(not S.cat.loaded and not S.cat.loading and S.cat.failed == true and not h.client.busy(), 'given up: loaded ' .. tostring(S.cat.loaded))
    h.drop = nil
    h.client.refresh()
    h.settle()
    check(h.client.S.cat.loaded and #h.client.S.cat.rows == 45 and h.client.S.cat.failed == false, 'Refresh reads it again')

    -- a trove this character may not use: nothing of it is kept
    sv.refuseAll = 'visitor'
    h.client.refresh()
    h.settle()
    S = h.client.S
    check(S.avail == 'visitor' and #S.cat.rows == 0 and not S.cat.loaded, 'not available: the picture is emptied')

    -- another world under the same character name: the old picture is not shown for it
    sv = server()
    fill(sv, 30)
    h = harness(sv)
    h.client.set_catalog(true)
    h.settle()
    check(#h.client.S.cat.rows == 30, 'world A')
    for id in pairs(sv.rows) do
        sv.rows[id] = nil
    end

    sv.rows[900] = { itemId = 4096, qty = 3 }
    sv.scope = '00000000000000b2'
    sv.rev = 1
    h.client.zone(true)
    h.client.zone(false)
    h.settle()
    S = h.client.S
    check(S.scope == sv.scope and S.cat.on == true and S.cat.loaded and #S.cat.rows == 1 and S.cat.rows[1].id == 900, 'world B: its own single stack (' .. #S.cat.rows .. ')')

    -- a full trove of 1000 stacks: 50 questions, complete
    sv = server()
    fill(sv, 1000)
    h = harness(sv)
    h.client.set_catalog(true)
    h.settle(200)
    check(h.client.S.cat.loaded and #h.client.S.cat.rows == 1000 and h.sent('page') == 50, 'a full trove: ' .. #h.client.S.cat.rows .. ' rows in ' .. h.sent('page') .. ' questions')
    local span = h.times[#h.times] - h.times[1]
    check(span >= 49 and span < 120, string.format('reading a full trove takes about a minute (%.0f s here)', span))
end

-- ---------------------------------------------------------------------------------------------------------------------
-- Performance 1.2: the "rows" request, the list kept after own transfers, the order of waiting requests
-- ---------------------------------------------------------------------------------------------------------------------
local function fill12(sv, n)
    for i = 1, n do
        sv.rows[sv.nextRow] = { itemId = 4000 + i % 300, qty = 1 + i % 12 }
        sv.nextRow = sv.nextRow + 1
    end
end

-- the addon's complete list against the stand-in server's rows: ids, items, quantities and marks
local function same12(h, sv)
    local ids = {}
    for id in pairs(sv.rows) do
        ids[#ids + 1] = id
    end

    table.sort(ids)
    local rows = h.client.S.cat.rows
    if #rows ~= #ids then
        return false, #rows .. ' rows, the server has ' .. #ids
    end

    for i, id in ipairs(ids) do
        if rows[i].id ~= id or rows[i].itemId ~= sv.rows[id].itemId or rows[i].qty ~= sv.rows[id].qty or (rows[i].flags or '') ~= (sv.rows[id].flags or '') then
            return false, 'row ' .. i .. ' differs'
        end
    end

    return true, #rows .. ' rows'
end

-- the requests sent after wire position `from`, as "info rows rows"
local function ops12(h, from)
    local out = {}
    for i = (from or 0) + 1, #h.wire do
        out[#out + 1] = string.match(h.wire[i], '^2 %w+ (%a+)')
    end

    return table.concat(out, ' ')
end

local function bulk12(n)
    local sv = server()
    sv.bulk = true
    fill12(sv, n)
    local h = harness(sv)
    h.client.set_catalog(true)
    return sv, h
end

-- runs until cond() holds (at most `limit` seconds); returns the seconds it took
local function till12(h, cond, limit)
    local t0 = h.clock
    while not cond() and h.clock - t0 < (limit or 120) do
        h.run(0.25)
    end

    return h.clock - t0
end

section('(1.2) the whole trove with the "rows" request')
do
    local sv, h = bulk12(45)
    sv.rows[7].flags, sv.rows[9].flags, sv.rows[11].flags, sv.rows[12].flags = 's', 'sx', 'u', 'c'
    h.settle()
    local S = h.client.S
    local ok, why = same12(h, sv)
    check(S.cat.loaded and not S.cat.loading and ok, '45 stacks: ' .. tostring(why))
    check(ops12(h) == 'info rows', 'one request for 45 stacks: ' .. ops12(h))
    check(string.match(h.wire[2], '^2 %w+ rows ' .. sv.scope .. ' 0 200$') ~= nil, 'the request carries the scope: ' .. h.wire[2])
    check(S.cat.rows[7].signed and not S.cat.rows[7].extra and S.cat.rows[9].signed and S.cat.rows[9].extra and S.cat.rows[11].unknown
        and S.cat.rows[12].corrupt and not S.cat.rows[8].signed, 'the marks of the stacks')
    check(S.pageLoaded and #S.rows == 20 and S.more == true and S.pageRev == sv.rev and S.cat.rev == sv.rev and S.noBulk == nil, 'the first page and the revision as before')

    sv, h = bulk12(0)
    h.settle()
    check(h.client.S.cat.loaded and #h.client.S.cat.rows == 0 and ops12(h) == 'info rows', 'an empty trove: ' .. ops12(h))

    sv, h = bulk12(200)
    h.settle()
    check(h.client.S.cat.loaded and #h.client.S.cat.rows == 200 and ops12(h) == 'info rows', 'exactly 200: ' .. ops12(h))

    sv, h = bulk12(201)
    h.settle()
    ok, why = same12(h, sv)
    check(ok and ops12(h) == 'info rows rows', '201: ' .. ops12(h) .. ' ' .. tostring(why))

    sv, h = bulk12(450)
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and ops12(h) == 'info rows rows rows', '450 stacks in three requests: ' .. ops12(h))
    local asked = {}
    for _, body in ipairs(h.wire) do
        asked[#asked + 1] = string.match(body, ' rows %x+ (%d+ %d+)$')
    end

    check(table.concat(asked, ' / ') == '0 200 / 200 200 / 400 200', 'each part starts after the last row of the one before: ' .. table.concat(asked, ' / '))

    sv, h = bulk12(1000)
    h.settle(200)
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.sent('rows') == 5 and h.sent('page') == 0, '1000 stacks: ' .. h.sent('rows') .. ' requests, ' .. tostring(why))
    local span = h.times[#h.times] - h.times[1]
    check(span >= 5 and span <= 7, string.format('six lines a second apart (%.2f s from the first to the last)', span))
    for i = 2, #h.times do
        check(h.times[i] - h.times[i - 1] >= 1.0, 'two lines less than a second apart')
    end

    -- a smaller size the server chooses itself (it may give fewer than asked): still complete
    sv, h = bulk12(450)
    sv.bulkMax = 120
    h.settle()
    ok, why = same12(h, sv)
    check(ok and h.sent('rows') == 4, 'a server that gives 120 at a time: ' .. h.sent('rows') .. ' requests, ' .. tostring(why))

    -- the trove changes between two parts: the reading starts over and ends with what is there now; nothing twice
    sv, h = bulk12(450)
    local changed = false
    till12(h, function()
        if not changed and h.client.S.cat.loading and h.client.S.cat.got >= 200 then
            sv.rows[sv.nextRow] = { itemId = 4999, qty = 7 }
            sv.nextRow, sv.rev, changed = sv.nextRow + 1, sv.rev + 1, true
        end

        return changed
    end)
    check(changed and not h.client.S.cat.loaded, 'not complete while it is being read (and nothing of it is shown as the whole)')
    h.settle()
    S = h.client.S
    ok, why = same12(h, sv)
    check(S.cat.loaded and ok and #S.cat.rows == 451 and S.cat.rev == sv.rev, 'a change while reading: ' .. tostring(why))
    local seen = {}
    for _, row in ipairs(S.cat.rows) do
        check(not seen[row.id], 'a row twice: ' .. row.id)
        seen[row.id] = true
    end

    check(h.client.D.lastLoad ~= nil and h.client.D.lastLoad.restarts == 1 and h.client.D.lastLoad.rows == 451, 'the reading knows it started over once')
end

section('(1.2) answers that are incomplete, repeated, late or wrong are never taken for the trove')
do
    local function once(fn)
        local done = false
        return function(body, lines)
            if not done and string.match(body, ' rows ') then
                done = true
                return fn(lines) or lines
            end

            return lines
        end
    end

    -- a line is missing: the answer is not used, the same part is asked for again
    local sv, h = bulk12(450)
    h.mangle = once(function(lines) table.remove(lines, 2) end)
    h.settle()
    local ok, why = same12(h, sv)
    check(h.client.S.stats.spoiled == 1 and h.client.S.cat.loaded and ok and h.sent('rows') == 4, 'a missing line: ' .. tostring(why))

    -- the end line is missing: no answer at all, asked again after the timeout
    sv, h = bulk12(450)
    h.mangle = once(function(lines) table.remove(lines) end)
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.stats.timeouts == 1 and h.client.S.cat.loaded and ok, 'a missing end line: ' .. tostring(why))

    -- a line arrives twice, the same: it counts once
    sv, h = bulk12(450)
    h.mangle = once(function(lines) table.insert(lines, 3, lines[2]) end)
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.stats.spoiled == 0 and ok and h.sent('rows') == 3, 'a repeated line: ' .. tostring(why))

    -- two different lines under one number: not used
    sv, h = bulk12(450)
    h.mangle = once(function(lines) table.insert(lines, 3, (string.gsub(lines[2], '|rs|', '|rs|1,1,1|', 1))) end)
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.stats.spoiled == 1 and ok and h.sent('rows') == 4, 'two lines under one number: ' .. tostring(why))

    -- an answer that comes after its question was given up and asked again: ignored, the new one counts
    sv, h = bulk12(450)
    local late
    h.mangle = once(function(lines)
        late = lines
        return {}
    end)
    till12(h, function() return late ~= nil and h.sent('rows') == 2 end, 30)
    for _, l in ipairs(late or {}) do
        h.inbox[#h.inbox + 1] = l
    end

    h.settle()
    ok, why = same12(h, sv)
    check(late ~= nil and h.client.S.stats.ignored >= #late and h.client.S.cat.loaded and ok, 'a late answer: ' .. tostring(why))

    -- rows that cannot be read, a wrong number of rows, a wrong last id, too many rows: each time not an answer
    for name, fn in pairs({
        ['a row with two parts'] = function(lines) lines[1] = (string.gsub(lines[1], '|rs|[^|]+', '|rs|1,1', 1)) end,
        ['a row with a capital letter'] = function(lines) lines[1] = (string.gsub(lines[1], '|rs|[^|]+', '|rs|1,2S,1', 1)) end,
        ['an unknown mark'] = function(lines) lines[1] = (string.gsub(lines[1], '|rs|[^|]+', '|rs|1,2s,1,q', 1)) end,
        ['a step of nothing'] = function(lines) lines[1] = (string.gsub(lines[1], '|rs|[^|]+', '|rs|0,2s,1', 1)) end,
        ['one row less than said'] = function(lines) lines[#lines - 2] = (string.gsub(lines[#lines - 2], '|[^|]+$', '', 1)) end,
        ['another last id'] = function(lines) lines[#lines - 1] = (string.gsub(lines[#lines - 1], '|%d+$', '|999999', 1)) end,
        ['an empty line of rows'] = function(lines) lines[1] = (string.gsub(lines[1], '|rs|.*$', '|rs', 1)) end,
    }) do
        sv, h = bulk12(450)
        h.mangle = once(fn)
        h.settle()
        ok, why = same12(h, sv)
        check(h.client.S.stats.spoiled == 1 and h.client.S.cat.loaded and ok, name .. ': asked again, then complete (' .. tostring(why) .. ')')
    end

    -- a server whose answers stay wrong: given up, never half a trove passed off as the whole; Refresh reads again
    sv, h = bulk12(450)
    h.mangle = function(body, lines)
        if string.match(body, ' rows %x+ 200 ') then
            table.remove(lines, 2)
        end

        return lines
    end
    h.settle()
    local S = h.client.S
    check(not S.cat.loaded and not S.cat.loading and S.cat.failed == true and #S.cat.rows == 0 and not h.client.busy(), 'given up: nothing is shown as complete')
    h.mangle = nil
    h.client.refresh()
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.client.S.cat.failed == false, 'Refresh reads it again: ' .. tostring(why))

    -- a part that does not continue where the reading stands (it names another start): the reading is given up
    sv, h = bulk12(450)
    h.mangle = function(body, lines)
        if string.match(body, ' rows %x+ 200 ') then
            lines[#lines - 1] = (string.gsub(lines[#lines - 1], '|200|(%d+)$', function(last) return '|199|' .. (tonumber(last) - 1) end, 1))
        end

        return lines
    end
    h.settle()
    check(not h.client.S.cat.loaded and h.client.S.cat.failed == true, 'a part for another place in the trove is not joined on')

    -- the first answer does not come at all: failed, said so, nothing shown as complete
    sv, h = bulk12(45)
    h.drop = function(body) return string.match(body, ' rows ') and 'answer' or nil end
    h.settle()
    S = h.client.S
    -- (three tries per reading; the regular look at the server starts a new reading while there is no list at all)
    check(not S.cat.loaded and S.cat.failed == true and h.sent('rows') >= 3 and #S.cat.rows == 0 and S.status.level == 'bad',
        string.format('no answer: asked three times, then given up (loaded %s, failed %s, %d requests, status %s "%s")', tostring(S.cat.loaded),
            tostring(S.cat.failed), h.sent('rows'), S.status.level, S.status.text))
end

section('(1.2) an older server, another world, a change of area or character while reading')
do
    -- an older server does not know "rows": it is tried once, then the trove is read page by page, and stays so
    local sv = server()
    fill12(sv, 45)
    local h = harness(sv)
    h.client.set_catalog(true)
    h.settle()
    local ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.client.S.noBulk == true, 'an older server: ' .. tostring(why))
    check(ops12(h) == 'info rows page page page', 'tried once, then pages: ' .. ops12(h))
    local mark = #h.wire
    h.client.refresh()
    h.settle()
    check(ops12(h, mark) == 'info page page page', 'not tried again: ' .. ops12(h, mark))
    check(h.client.D.lastLoad ~= nil and h.client.D.lastLoad.bulk == false, 'the reading knows it went page by page')

    -- a server that stops knowing "rows" in the middle (it was replaced by an older one): from the start, page by page
    sv, h = bulk12(450)
    sv.afterBulk = function() sv.bulk = false end
    h.settle(200)
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.sent('rows') == 2 and h.sent('page') == 23, 'downgraded while reading: ' .. tostring(why))

    -- the server is another world than the one that answered "info": the reading is refused, the server is asked who
    -- it is, and only the new world's trove is read
    sv, h = bulk12(45)
    till12(h, function() return h.client.S.scopeFresh == true end, 10)
    local old = sv.scope
    for id in pairs(sv.rows) do
        sv.rows[id] = nil
    end

    sv.rows[900] = { itemId = 4096, qty = 3 }
    sv.scope, sv.rev = '00000000000000b2', 1
    h.settle()
    local S = h.client.S
    check((sv.epochRefused or 0) == 1 and S.scope == sv.scope and S.scope ~= old, 'the reading for the old world was refused')
    check(S.cat.loaded and #S.cat.rows == 1 and S.cat.rows[1].id == 900, 'world B: its own single stack (' .. #S.cat.rows .. ')')

    -- a change of area while the trove is being read: asked who the server is, then the reading is finished
    sv, h = bulk12(450)
    till12(h, function() return h.client.S.cat.loading and h.client.S.cat.got >= 200 end, 30)
    h.client.zone(true)
    h.run(1)
    check(not h.client.S.cat.loaded, 'not complete during the change of area')
    h.client.zone(false)
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok, 'after the change of area: ' .. tostring(why))

    -- another character logs in while the trove is being read: everything starts over for that character
    sv, h = bulk12(450)
    till12(h, function() return h.client.S.cat.loading and h.client.S.cat.got >= 200 end, 30)
    h.name = 'Other'
    h.run(0.25)
    check(#h.client.S.cat.rows == 0 and not h.client.S.cat.loaded and h.client.S.char == 'Other', 'nothing of the first character is kept')
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.client.S.cat.on == true, 'read again for the new character: ' .. tostring(why))
end

section('(1.2) after a transfer of its own the list is kept, when the answer proves it is still complete')
do
    local sv, h = bulk12(45)
    h.settle()
    local S = h.client.S
    check(S.info.used == 45, 'fixture')

    -- a whole stack taken out: its row is gone, nothing is read again
    local mark = #h.wire
    local far = S.cat.rows[44]
    h.client.select_row(far)
    h.settle()
    check(h.client.withdraw() == true, 'withdraw')
    h.settle()
    S = h.client.S
    local ok, why = same12(h, sv)
    check(ops12(h, mark) == 'item take', 'two requests, no reading: ' .. ops12(h, mark))
    check(S.pending == nil and S.cat.loaded and ok and S.cat.rev == sv.rev and S.pageRev == sv.rev and S.info.rev == sv.rev and S.info.used == 44,
        'the list after a whole stack: ' .. tostring(why))
    check(h.client.D.lastTransfer.kept == true and h.client.D.kept == 1, 'counted as kept')
    -- the regular look at the server later agrees and reads nothing
    h.run(25)
    check(h.sent('rows') == 1 and h.sent('page') == 0 and h.client.S.cat.loaded, 'the next "info" finds the same revision')

    -- a part of a stack: what the server says is left
    mark = #h.wire
    local third = h.client.S.cat.rows[3]
    local had = third.qty
    sv.rows[third.id].qty = 9
    sv.rev = sv.rev + 1
    h.client.refresh()
    h.settle()
    mark = #h.wire
    h.client.select_row(h.client.S.cat.rows[3])
    h.settle()
    h.client.set_quantity(4)
    check(h.client.withdraw() == true and had ~= nil, 'withdraw 4 of 9')
    h.settle()
    ok, why = same12(h, sv)
    check(ops12(h, mark) == 'item take' and ok and h.client.S.cat.rows[3].qty == 5 and h.client.S.info.used == 44, 'five left: ' .. tostring(why))

    -- a plain stack stored: the row the server names is added, in id order, and counts as a slot
    sv.inv[1] = { id = 4098, count = 12 }
    mark = #h.wire
    h.client.select_inventory(1)
    h.settle()
    h.client.set_quantity(5)
    check(h.client.deposit() == true, 'deposit 5')
    h.settle()
    S = h.client.S
    local last = S.cat.rows[#S.cat.rows]
    ok, why = same12(h, sv)
    check(ops12(h, mark) == 'inv put' and ok and last.itemId == 4098 and last.qty == 5 and last.fresh == nil and S.info.used == 45,
        'a plain deposit: ' .. ops12(h, mark) .. ' ' .. tostring(why))

    -- a stack with data of its own (here: the server describes extra data): the trove is read again
    sv.inv[2] = { id = 16535, count = 1, extra = '01' .. string.rep('00', 23) }
    mark = #h.wire
    h.client.select_inventory(2)
    h.settle()
    check(h.client.deposit() == true, 'deposit a stack with own data: ' .. h.client.S.status.text)
    h.settle()
    ok, why = same12(h, sv)
    check(ops12(h, mark) == 'inv put info rows' and ok and h.client.D.lastTransfer.kept == false, 'own data: read again (' .. ops12(h, mark) .. ')')

    -- something else changed the trove meanwhile (another character): the revision is not the next one, read again
    sv.rows[sv.nextRow] = { itemId = 4777, qty = 2 }
    sv.nextRow, sv.rev = sv.nextRow + 1, sv.rev + 1
    mark = #h.wire
    h.client.select_row(h.client.S.cat.rows[10])
    h.settle()
    check(h.client.withdraw() == true, 'withdraw while the trove changed elsewhere')
    h.settle()
    ok, why = same12(h, sv)
    check(string.find(ops12(h, mark), 'take info rows', 1, true) ~= nil and ok and h.client.S.cat.rev == sv.rev, 'changed elsewhere: read again (' .. ops12(h, mark) .. ')')

    -- an answer that was lost, the outcome learned from the status question: read again
    mark = #h.wire
    h.client.select_row(h.client.S.cat.rows[11])
    h.settle()
    local lost -- (the harness asks twice about each line: the same line gets the same answer)
    h.drop = function(body)
        if lost == nil and string.match(body, ' take ') then
            lost = body
        end

        return body == lost and 'answer' or nil
    end
    check(h.client.withdraw() == true, 'withdraw, answer lost')
    h.settle()
    h.drop = nil
    ok, why = same12(h, sv)
    check(lost ~= nil and h.client.S.pending == nil and string.find(ops12(h, mark), 'take stat info rows', 1, true) ~= nil and ok,
        'confirmed later: read again (' .. ops12(h, mark) .. ')')

    -- a row the list does not have as the answer describes it (the list was wrong): read again, and right afterwards
    h.client.S.cat.rows[5].qty = h.client.S.cat.rows[5].qty + 3 -- (a wrong picture, made up for the test)
    mark = #h.wire
    h.client.select_row(h.client.S.cat.rows[5])
    h.settle()
    check(h.client.withdraw() == true, 'withdraw from a row the list has wrong')
    h.settle()
    ok, why = same12(h, sv)
    check(string.find(ops12(h, mark), 'take info rows', 1, true) ~= nil and ok, 'the list did not fit the answer: read again')

    -- a transfer while the trove is still being read: nothing is kept half-way, the reading ends right
    sv, h = bulk12(1000)
    till12(h, function() return h.client.S.cat.loading and h.client.S.cat.got >= 200 end, 30)
    h.client.select_row(h.client.S.rows[1])
    till12(h, function() return h.client.S.sel ~= nil and h.client.S.sel.view ~= nil end, 30)
    check(h.client.S.cat.loading and not h.client.S.cat.loaded, 'fixture: still reading')
    check(h.client.withdraw() == true, 'withdraw while reading')
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.client.D.lastTransfer.kept == false, 'a transfer while reading: ' .. tostring(why))

    -- the reading failed earlier: the list is not complete, so it is not "kept" either
    sv, h = bulk12(450)
    h.drop = function(body) return string.match(body, ' rows %x+ 200 ') and 'answer' or nil end
    h.settle()
    check(h.client.S.cat.failed == true, 'fixture: a failed reading')
    h.drop = nil
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    h.settle()
    check(h.client.deposit() == true, 'deposit after a failed reading')
    h.settle()
    ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok and h.client.D.lastTransfer.kept == false, 'after a failed reading everything is read: ' .. tostring(why))

    -- without the whole-trove reading (window code that does not ask for it) nothing changes: info and the page
    sv = server()
    sv.bulk = true
    fill12(sv, 45)
    h = harness(sv)
    h.settle()
    sv.inv[1] = { id = 4098, count = 12 }
    mark = #h.wire
    h.client.select_inventory(1)
    h.settle()
    h.client.deposit()
    h.settle()
    check(ops12(h, mark) == 'inv put info page', 'one page only: as before (' .. ops12(h, mark) .. ')')

    -- five deposits one after the other: two lines each, nothing else
    sv, h = bulk12(450)
    h.settle()
    for slot = 1, 5 do
        sv.inv[slot] = { id = 4096, count = 12 }
    end

    mark = #h.wire
    local t0, longest = h.clock, 0
    for slot = 1, 5 do
        h.client.select_inventory(slot)
        longest = math.max(longest, till12(h, function() return h.client.S.sel ~= nil and h.client.S.sel.view ~= nil end, 30))
        check(h.client.deposit() == true, 'deposit ' .. slot .. ': ' .. h.client.S.status.text)
        till12(h, function() return h.client.S.pending == nil end, 30)
    end

    local total = h.clock - t0
    ok, why = same12(h, sv)
    -- two lines for each deposit. The regular look at the server ("info", every ten seconds) may take one turn in
    -- between: it is passed over by selections a few times, never for good. Nothing of the trove is read again.
    local sent = ops12(h, mark)
    local without = (string.gsub(sent, ' info', '', 1))
    check(without == 'inv put inv put inv put inv put inv put', 'two lines for each of five deposits: ' .. sent)
    check(h.sent('rows') == 3 and h.sent('page') == 0, 'no reading of the trove in between')
    check(ok and h.client.S.cat.loaded and h.client.S.info.used == 455 and sv.applied == 5, 'the list after five deposits: ' .. tostring(why))
    check(total <= 12 and longest <= 2.25, string.format('about two seconds each (%.2f s in all, %.2f s at most until a stack was ready)', total, longest))
    h.settle()
    check(not h.client.busy() and h.sent('rows') == 3, 'nothing left to do afterwards')
end

section('(1.2) the order of waiting requests')
do
    -- an older server and a full trove: fifty pages to read. A stack selected meanwhile does not wait for them.
    local sv = server()
    fill12(sv, 1000)
    local h = harness(sv)
    h.client.set_catalog(true)
    h.run(8)
    check(h.client.S.cat.loading and h.client.S.cat.got < 400, 'fixture: reading')
    sv.inv[1] = { id = 4098, count = 12 }
    local mark = #h.wire
    h.client.select_inventory(1)
    local ready = till12(h, function() return h.client.S.sel ~= nil and h.client.S.sel.view ~= nil end, 30)
    local sentBefore = 0
    for i = mark + 1, #h.wire do
        if string.match(h.wire[i], ' inv ') then
            break
        end

        sentBefore = sentBefore + 1
    end

    check(sentBefore <= 1 and ready <= 2.5, string.format('the selection goes next (%d line(s) before it, ready after %.2f s)', sentBefore, ready))
    -- ...and the transfer before everything that waits
    mark = #h.wire
    check(h.client.deposit() == true, 'deposit while reading')
    till12(h, function() return h.client.S.pending == nil end, 30)
    local position
    for i = mark + 1, #h.wire do
        if string.match(h.wire[i], ' put ') then
            position = i - mark
            break
        end
    end

    check(position ~= nil and position <= 2 and sv.applied == 1, 'the transfer is the next line: position ' .. tostring(position))
    for i = 2, #h.times do
        check(h.times[i] - h.times[i - 1] >= 1.0, 'two lines less than a second apart')
    end

    -- one request in flight at any time: no line went out while another one's answer was still awaited
    check(h.client.S.stats.spoiled == 0 and h.client.S.stats.timeouts == 0, 'no answer was lost to the reordering')

    -- selections every second for half a minute: the reading still moves on (about one line in four), and ends
    for slot = 2, 9 do
        sv.inv[slot] = { id = 4096, count = 12 }
    end

    local pagesBefore = h.sent('page')
    for i = 1, 30 do
        h.client.select_inventory(2 + i % 8)
        h.run(1)
    end

    local pages = h.sent('page') - pagesBefore
    check(pages >= 5 and pages <= 12, 'the reading is not starved by selections: ' .. pages .. ' pages in 30 s')
    h.client.clear_selection()
    h.settle(300)
    local ok, why = same12(h, sv)
    check(h.client.S.cat.loaded and ok, 'and it ends with the whole trove: ' .. tostring(why))

    -- a status question about an uncertain transfer goes before a waiting selection and before the reading
    sv = server()
    fill12(sv, 1000)
    h = harness(sv)
    h.client.set_catalog(true)
    h.settle(300)
    sv.inv[1], sv.inv[2] = { id = 4098, count = 12 }, { id = 4096, count = 12 }
    h.client.select_inventory(1)
    h.settle()
    local lost
    h.drop = function(body)
        if lost == nil and string.match(body, ' put ') then
            lost = body
        end

        return body == lost and 'answer' or nil
    end
    h.client.deposit()
    till12(h, function() return h.client.S.pending ~= nil and h.client.S.pending.state == 'unresolved' end, 30)
    h.drop = nil
    mark = #h.wire
    h.client.refresh() -- (a reading of 50 pages now waits)
    h.client.select_inventory(2)
    h.settle(300)
    check(string.match(ops12(h, mark), '^%a* ?stat') ~= nil or string.match(ops12(h, mark), '^stat') ~= nil, 'the status question first: ' .. string.sub(ops12(h, mark), 1, 40))
    check(h.client.S.pending == nil and sv.applied == 1, 'the uncertain transfer was settled')
end

section('(1.2) the timing counters')
do
    local sv, h = bulk12(450)
    h.settle()
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    h.settle()
    h.client.deposit()
    h.settle()
    local lines = h.client.diag_lines()
    local text = table.concat(lines, '\n')
    check(#lines >= 6 and string.find(text, 'last full reading: 450 stacks', 1, true) ~= nil and string.find(text, 'rows x3', 1, true) ~= nil
        and string.find(text, 'last transfer (put)', 1, true) ~= nil and string.find(text, 'list kept', 1, true) ~= nil, 'what "/trove perf" shows:\n' .. text)
    local D = h.client.D
    check(D.ops.rows.n == 3 and D.ops.rows.maxLines >= 10 and D.ops.put.n == 1 and D.lastLoad.requests == 3 and D.lastLoad.seconds > 0, 'the numbers behind it')
    h.client.diag_reset()
    check(#h.client.diag_lines() == 2 and h.client.D.transfers == 0, 'reset')
    for _, body in ipairs(h.wire) do
        check(not string.match(body, 'perf'), 'the counters send nothing')
    end
end

-- ---------------------------------------------------------------------------------------------------------------------
-- Responsiveness: plain stacks moved without asking first ("direct"), a press remembered until the server has answered
-- ("press ahead"), what is recorded about lines the game refused
-- ---------------------------------------------------------------------------------------------------------------------
local OWN_DATA = '01' .. string.rep('00', 23)

-- a server that knows "rows" and works fingerprints out for real, a complete list of n stacks, direct transfers on
local function direct12(n, more)
    local sv = server()
    sv.bulk, sv.realFp = true, true
    fill12(sv, n)
    local opts = { config = { direct = true } }
    for k, v in pairs(more or {}) do
        opts[k] = v
    end

    local h = harness(sv, opts)
    h.client.set_catalog(true)
    h.settle()
    return sv, h
end

section('(responsiveness) a plain stack is moved with the transfer alone')
do
    local sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12 }
    local mark = #h.wire

    -- a plain inventory stack: nothing is asked, the button is ready at once
    h.client.select_inventory(1)
    h.run(3)
    local S = h.client.S
    check(#h.wire == mark and S.sel ~= nil and S.sel.direct == true and S.sel.view == nil, 'selecting a plain stack sends nothing: ' .. ops12(h, mark))
    check(h.client.check_deposit() == 'ok' and h.client.can_split() == true and h.client.D.lastSelect == 0, 'ready at once: ' .. tostring(h.client.check_deposit()))
    local t0 = h.clock
    check(h.client.deposit() == true and h.note() ~= nil and h.note().state == 'sent', 'the deposit starts, its note is written first')
    check(h.client.S.status.level == 'muted' and h.client.S.pending ~= nil, 'not shown as done before the server has answered: ' .. h.client.S.status.text)
    local took = till12(h, function() return h.client.S.pending == nil end, 30)
    S = h.client.S
    local ok, why = same12(h, sv)
    check(ops12(h, mark) == 'put' and sv.applied == 1 and S.status.text == 'Stored 12 x item4098.' and S.status.level == 'ok', 'one line: ' .. ops12(h, mark) .. ' / ' .. S.status.text)
    check(ok and S.cat.loaded and h.client.D.lastTransfer.direct == true and h.client.D.lastTransfer.kept == true and h.client.D.direct == 1, 'the list is kept: ' .. tostring(why))
    check(took <= 0.75 and h.clock - t0 <= 0.75, string.format('done %.2f s after the press (no line was sent in the second before)', took))
    -- the fingerprint that went out is the server's own for that stack
    local sentFp = string.match(h.wire[#h.wire], ' put %x+ %S+ 1 4098 12 (%x+)$')
    check(sentFp == P.fingerprint(4098, 12, '', EXTRA) and #sentFp == 16, 'the fingerprint of the stack as the game shows it: ' .. tostring(sentFp))

    -- a part of a plain stack
    sv.inv[2] = { id = 4096, count = 12 }
    mark = #h.wire
    h.client.select_inventory(2)
    h.client.set_quantity(5)
    check(h.client.S.sel.qty == 5 and h.client.deposit() == true, 'deposit 5 of 12')
    h.settle()
    ok, why = same12(h, sv)
    check(ops12(h, mark) == 'put' and sv.inv[2].count == 7 and ok, 'a part: ' .. ops12(h, mark) .. ' ' .. tostring(why))
    -- (the fingerprint is of the WHOLE stack in the slot, as the server computes it; the quantity moved is its own word)
    check(string.match(h.wire[#h.wire], ' 2 4096 5 (%x+)$') == P.fingerprint(4096, 12, '', EXTRA), 'the fingerprint names the stack, not the part')

    -- a plain row of the complete list: withdrawn without a question, whole and in part
    mark = #h.wire
    local row = h.client.S.cat.rows[10]
    h.client.select_row(row)
    h.run(3)
    check(#h.wire == mark and h.client.S.sel.direct == true and h.client.check_withdraw() == 'ok', 'selecting a plain row sends nothing')
    check(h.client.withdraw() == true, 'withdraw')
    h.settle()
    ok, why = same12(h, sv)
    -- (the regular "info" may fall into the wait that follows; nothing of the trove is read again)
    check((string.gsub(ops12(h, mark), ' info', '')) == 'take' and sv.rows[row.id] == nil and ok and h.client.D.lastTransfer.direct == true,
        'a whole row: ' .. ops12(h, mark) .. ' ' .. tostring(why))

    local part
    for _, r in ipairs(h.client.S.cat.rows) do
        if r.qty >= 3 then
            part = r
            break
        end
    end

    mark = #h.wire
    local had = part.qty
    h.client.select_row(part)
    h.client.set_quantity(2)
    check(h.client.withdraw() == true, 'withdraw 2')
    h.settle()
    ok, why = same12(h, sv)
    check((string.gsub(ops12(h, mark), ' info', '')) == 'take' and sv.rows[part.id].qty == had - 2 and ok, 'a part of a row: ' .. tostring(why))

    -- pressing twice: one transfer
    sv.inv[3] = { id = 4097, count = 12 }
    mark = #h.wire
    local applied = sv.applied
    h.client.select_inventory(3)
    check(h.client.deposit() == true and h.client.deposit() == false and h.client.deposit() == false, 'only the first press starts a transfer')
    h.settle()
    check(ops12(h, mark) == 'put' and sv.applied == applied + 1, 'pressed three times, sent once: ' .. ops12(h, mark))

    -- five plain deposits one after the other: one line each
    for slot = 4, 8 do
        sv.inv[slot] = { id = 4096, count = 12 }
    end

    h.run(2)
    mark = #h.wire
    local start = h.clock
    for slot = 4, 8 do
        h.client.select_inventory(slot)
        check(h.client.deposit() == true, 'deposit ' .. slot .. ': ' .. h.client.S.status.text)
        till12(h, function() return h.client.S.pending == nil end, 30)
    end

    local sent = (string.gsub(ops12(h, mark), ' info', ''))
    ok, why = same12(h, sv)
    check(sent == 'put put put put put' and ok, 'five deposits, five lines: ' .. ops12(h, mark))
    check(h.clock - start <= 6.5, string.format('about a second each (%.2f s in all)', h.clock - start))
    for i = 2, #h.times do
        check(h.times[i] - h.times[i - 1] >= 1.0, 'two lines less than a second apart')
    end
end

section('(responsiveness) only a stack that is certainly plain goes directly')
do
    local sv, h = direct12(45)
    sv.rows[7].flags, sv.rows[8].flags, sv.rows[9].flags, sv.rows[11].flags = 's', 'x', 'u', 'c'
    sv.rev = sv.rev + 1
    h.client.refresh()
    h.settle()

    -- rows with a mark: asked about first, each of them
    for _, id in ipairs({ 7, 8, 9, 11 }) do
        local mark = #h.wire
        local row
        for _, r in ipairs(h.client.S.cat.rows) do
            if r.id == id then
                row = r
            end
        end

        h.client.select_row(row)
        check(h.client.S.sel.direct == nil and h.client.check_withdraw() == 'ahead', 'row ' .. id .. ' (' .. row.flags .. ') is not taken for plain')
        h.settle()
        check(ops12(h, mark) == 'item', 'the server is asked about row ' .. id .. ': ' .. ops12(h, mark))
        h.client.clear_selection()
    end

    -- inventory stacks that are not plain, or of which the game client shows too little
    local CASES = {
        ['own data (augments, charges)'] = { id = 16535, count = 1, extra = OWN_DATA },
        ['a signature in the data'] = { id = 671, count = 4, extra = string.rep('00', 12) .. '54657374' .. string.rep('00', 8) },
        ['in use (equipped, bazaar...)'] = { id = 16535, count = 1, flags = 5 },
    }
    for name, stack in pairs(CASES) do
        sv.inv[1] = stack
        local mark = #h.wire
        h.client.select_inventory(1)
        check(h.client.S.sel.direct == nil and h.client.check_deposit() == 'ahead', name .. ': not taken for plain')
        h.settle()
        check(ops12(h, mark) == 'inv', name .. ': the server is asked first (' .. ops12(h, mark) .. ')')
        h.client.clear_selection()
    end

    -- a game client that gives no own data at all: asked first, and the player confirms the server's description
    sv.inv[1] = { id = 4098, count = 12 }
    h.noExtra = true
    local mark = #h.wire
    h.client.select_inventory(1)
    check(h.client.S.sel.direct == nil, 'no own data from the game: not taken for plain')
    h.settle()
    check(ops12(h, mark) == 'inv' and h.client.check_deposit() == 'confirm', 'asked, then to be confirmed: ' .. tostring(h.client.check_deposit()))
    h.noExtra = false
    h.client.clear_selection()

    -- the list is not complete (it is being read again): a row is asked about first
    do
        local sv2, h2 = direct12(450)
        sv2.rev = sv2.rev + 1
        h2.client.refresh()
        till12(h2, function() return h2.client.S.cat.loading end, 10)
        check(h2.client.S.cat.loading, 'fixture: the list is being read again')
        h2.client.select_row(h2.client.S.cat.rows[1])
        check(h2.client.S.sel.direct == nil and h2.client.check_withdraw() == 'ahead', 'a list being read is not trusted')
        h2.settle()
    end

    -- the list failed to load: not trusted either
    sv.rev = sv.rev + 1
    h.drop = function(body) return string.match(body, ' rows ') and 'answer' or nil end
    h.client.refresh()
    h.settle()
    h.drop = nil
    check(h.client.S.cat.failed == true, 'fixture: a failed reading')
    h.client.select_row(h.client.S.cat.rows[1] or h.client.S.rows[1] or { id = 1, itemId = 4001, qty = 2 })
    check(h.client.S.sel.direct == nil, 'a failed list is not trusted')
    h.client.clear_selection()
    h.client.refresh()
    h.settle()

    -- the stack in the slot changed between the selection and the press: nothing is sent
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    h.shown = { [1] = { id = 4098, count = 7 } }
    mark = #h.wire
    check(h.client.check_deposit() == 'stale' and h.client.deposit() == false, 'the stack changed under the selection')
    h.run(3)
    check(ops12(h, mark) == '' and h.client.S.sel == nil, 'nothing sent: ' .. ops12(h, mark))
    h.shown = nil

    -- switched off: every selection is asked about first, as before
    sv, h = direct12(45, { config = { direct = false } })
    sv.inv[1] = { id = 4098, count = 12 }
    mark = #h.wire
    h.client.select_inventory(1)
    h.settle()
    check(ops12(h, mark) == 'inv' and h.client.check_deposit() == 'ok', 'direct off: ' .. ops12(h, mark))
end

section('(responsiveness) what the server refuses of a direct transfer')
do
    -- the server holds something else in the slot than the game shows (here: a signature): refused, nothing moves,
    -- and that stack is asked about first from then on
    local sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12, sig = 'Hidden' }
    local mark = #h.wire
    h.client.select_inventory(1)
    check(h.client.deposit() == true, 'a direct deposit of a stack the server sees differently')
    h.settle()
    local S = h.client.S
    check(sv.applied == 0 and S.pending == nil and h.note() == nil and S.status.text == P.message('stale') and S.status.level == 'bad' and S.sel == nil,
        'refused as stale, nothing moved: ' .. S.status.text)
    check(sv.inv[1].count == 12 and next(S.noDirect) ~= nil, 'the stack is still in the inventory; remembered')
    mark = #h.wire
    h.client.select_inventory(1)
    check(h.client.S.sel.direct == nil, 'not tried directly again')
    h.settle()
    check(ops12(h, mark) == 'inv' and h.client.S.sel.view ~= nil and h.client.S.sel.view.signature == 'Hidden', 'asked first: ' .. ops12(h, mark))
    -- ...and with the server's description the difference is plain to see (the game shows no signature)
    check(h.client.deposit() == true, 'the validated deposit of that stack')
    h.settle()
    check(sv.applied == 1, 'stored through the validated path')

    -- an item the server does not store at all: said so after the press, nothing moves, and remembered for the item
    sv, h = direct12(45)
    sv.inv[1], sv.inv[2] = { id = 10296, count = 1 }, { id = 10296, count = 1 }
    sv.refuseTransfer = 'ex'
    h.client.select_inventory(1)
    check(h.client.check_deposit() == 'ok' and h.client.deposit() == true, 'the press is taken')
    h.settle()
    S = h.client.S
    check(sv.applied == 0 and S.pending == nil and S.status.text == P.message('ex') and S.status.level == 'bad', 'the refusal is shown: ' .. S.status.text)
    local verdict, text = h.client.check_deposit()
    check(S.sel ~= nil and verdict == 'refused' and text == P.message('ex'), 'the selection stays, the button rests, the reason stands: ' .. tostring(verdict))
    mark = #h.wire
    h.client.select_inventory(2)
    verdict, text = h.client.check_deposit()
    check(verdict == 'refused' and text == P.message('ex') and h.client.deposit() == false, 'another stack of that item: refused at once')
    h.run(3)
    check(ops12(h, mark) == '' and sv.applied == 0, 'and nothing is sent for it: ' .. ops12(h, mark))
    sv.refuseTransfer = nil

    -- a refusal that is about the moment, not the item (the trove is full): not remembered
    sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12 }
    sv.refuseTransfer = 'full'
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    check(h.client.S.status.text == P.message('full') and h.client.check_deposit() == 'ok', 'full: shown, and the stack can be tried again')
    sv.refuseTransfer = nil
    check(h.client.deposit() == true, 'tried again')
    h.settle()
    check(sv.applied == 1 and h.client.S.status.level == 'ok', 'stored after room was made')

    -- a row that is gone on the server (taken out elsewhere a moment ago): refused, the list is read again and is right
    sv, h = direct12(45)
    local row = h.client.S.cat.rows[5]
    h.client.select_row(row)
    sv.rows[row.id] = nil
    sv.rev = sv.rev + 1
    mark = #h.wire
    check(h.client.withdraw() == true, 'withdraw a row that is gone')
    h.settle()
    S = h.client.S
    local ok, why = same12(h, sv)
    check(sv.applied == 0 and S.pending == nil and S.status.level == 'bad' and S.sel == nil, 'refused: ' .. S.status.text)
    check(ok and S.cat.loaded and string.find(ops12(h, mark), 'take', 1, true) == 1 and string.find(ops12(h, mark), 'rows', 1, true) ~= nil, 'the list is read again: ' .. tostring(why))

    -- a direct transfer whose answer is lost: uncertain, asked about, settled - never shown as done on a guess
    sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12 }
    local lost
    h.drop = function(body)
        if lost == nil and string.match(body, ' put ') then
            lost = body
        end

        return body == lost and 'answer' or nil
    end
    h.client.select_inventory(1)
    check(h.client.deposit() == true, 'a direct deposit whose answer is lost')
    h.run(3)
    check(h.client.S.pending ~= nil and h.client.S.status.level ~= 'ok', 'not shown as done while nothing is known: ' .. h.client.S.status.text)
    till12(h, function() return h.client.S.pending ~= nil and h.client.S.pending.state == 'unresolved' end, 30)
    check(h.client.S.pending ~= nil and h.client.blocked() ~= nil and h.note() ~= nil, 'uncertain: transfers are stopped, the note is kept')
    sv.inv[2] = { id = 4096, count = 12 }
    h.client.select_inventory(2)
    check(h.client.deposit() == false and h.sent('put') == 1, 'no second transfer while the first is uncertain')
    h.drop = nil
    h.settle()
    S = h.client.S
    ok, why = same12(h, sv)
    check(S.pending == nil and sv.applied == 1 and h.note() == nil and string.find(S.status.text, 'confirmed by the server', 1, true) ~= nil and ok,
        'settled by the status question: ' .. S.status.text)

    -- a request the server never got (lost on the way): it says so, the same request is sent again - one transfer
    sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12 }
    lost = nil
    h.drop = function(body)
        if lost == nil and string.match(body, ' put ') then
            lost = body
        end

        return body == lost and 'request' or nil
    end
    h.client.select_inventory(1)
    h.client.deposit()
    till12(h, function() return h.client.S.pending ~= nil and h.client.S.pending.state == 'absent' end, 60)
    check(h.client.S.pending ~= nil and h.client.S.pending.state == 'absent' and sv.applied == 0, 'the server never got it')
    h.drop = nil
    check(h.client.retry_pending() == true, 'send again')
    h.settle()
    check(sv.applied == 1 and h.client.S.pending == nil and h.sent('put') == 2, 'one transfer after the retry')
end

section('(responsiveness) a press before the server has described the stack is remembered, for that stack only')
do
    local sv, h = direct12(45)
    sv.inv[1] = { id = 16535, count = 1, extra = OWN_DATA }
    local mark = #h.wire

    -- pressed at once: nothing goes out before the server's answer; then exactly one deposit of that stack
    h.client.select_inventory(1)
    check(h.client.check_deposit() == 'ahead', 'the button is usable before the answer')
    check(h.client.deposit() == false and h.client.S.armed ~= nil and h.client.S.pending == nil, 'the press is remembered, nothing is sent yet')
    local verdict, text = h.client.check_deposit()
    check(verdict == 'armed' and string.find(text, 'as soon as the server has checked', 1, true) ~= nil and h.client.S.status.level == 'muted', 'the window says what it waits for: ' .. tostring(text))
    check(h.client.deposit() == false and h.client.deposit() == false, 'pressed again: still one')
    check(h.sent('put') == 0, 'nothing before the answer')
    h.settle()
    local S = h.client.S
    check(ops12(h, mark) == 'inv put info rows' and sv.applied == 1 and S.pending == nil and S.status.level == 'ok' and S.armed == nil,
        'asked, then stored once: ' .. ops12(h, mark) .. ' / ' .. S.status.text)
    check(h.client.D.armed == 1 and h.client.D.lastTransfer.direct == false, 'counted as a press that waited')
    -- the deposit carried the fingerprint the SERVER gave for that stack
    local putLine
    for i = mark + 1, #h.wire do
        if string.match(h.wire[i], ' put ') then
            putLine = h.wire[i]
        end
    end

    check(string.match(putLine or '', ' (%x+)$') == P.fingerprint(16535, 1, '', OWN_DATA), 'the server\'s fingerprint went with it')

    -- the quantity of a remembered press cannot be changed any more
    sv.inv[2] = { id = 671, count = 4, extra = string.rep('00', 12) .. '54657374' .. string.rep('00', 8) }
    h.client.select_inventory(2)
    h.client.deposit()
    h.client.set_quantity(1)
    check(h.client.S.sel.qty == 4, 'the quantity stays as it was pressed')
    h.settle()
    check(sv.applied == 2 and sv.inv[2] == nil, 'the whole stack went, as pressed')

    -- another stack is selected before the answer: the remembered press is dropped, nothing is stored
    sv, h = direct12(45)
    sv.inv[1], sv.inv[2] = { id = 16535, count = 1, extra = OWN_DATA }, { id = 16536, count = 1, extra = OWN_DATA }
    h.client.select_inventory(1)
    h.client.deposit()
    h.client.select_inventory(2)
    check(h.client.S.armed == nil and h.client.check_deposit() == 'ahead', 'a new selection forgets the press')
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0 and h.client.S.sel.slot == 2 and h.client.S.sel.view ~= nil, 'nothing was stored by selecting')

    -- A, then B pressed while A's answer is still on its way: B is stored, on B's own answer, never A
    sv, h = direct12(45)
    sv.inv[1], sv.inv[2] = { id = 16535, count = 1, extra = OWN_DATA }, { id = 16536, count = 1, extra = OWN_DATA }
    h.run(2)
    h.client.select_inventory(1)
    till12(h, function() return h.sent('inv') == 1 end, 5) -- A's question is out
    h.client.select_inventory(2)
    h.client.deposit()
    h.run(0.5) -- A's answer arrives
    check(h.sent('put') == 0 and h.client.S.armed ~= nil, 'A\'s answer does not carry B\'s press out')
    h.settle()
    check(sv.applied == 1 and sv.inv[1] ~= nil and sv.inv[2] == nil, 'B was stored, A was not')

    -- the selection is cleared, or the area changes, before the answer: nothing is stored
    sv, h = direct12(45)
    sv.inv[1] = { id = 16535, count = 1, extra = OWN_DATA }
    h.client.select_inventory(1)
    h.client.deposit()
    h.client.clear_selection()
    h.settle()
    check(sv.applied == 0 and h.client.S.armed == nil, 'cleared: nothing stored')
    h.client.select_inventory(1)
    h.client.deposit()
    h.client.zone(true)
    check(h.client.S.armed == nil, 'a change of area forgets the press')
    h.client.zone(false)
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0, 'nothing stored across a change of area')

    -- the server's answer does not allow it: nothing is sent, the reason is shown
    sv, h = direct12(45)
    sv.inv[1] = { id = 16535, count = 1, extra = OWN_DATA, policy = 'ex' }
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0 and h.client.S.armed == nil and h.client.S.status.text == P.message('ex') and h.client.S.status.level == 'bad',
        'refused by the answer: ' .. h.client.S.status.text)

    -- the game shows other details than the server: nothing is sent
    sv, h = direct12(45)
    sv.inv[1] = { id = 16535, count = 1, extra = OWN_DATA }
    h.shown = { [1] = { id = 16535, count = 1, extra = '02' .. string.rep('00', 23) } }
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0 and h.client.S.status.level == 'bad', 'a mismatch: ' .. h.client.S.status.text)
    h.shown = nil

    -- the stack changed while the answer was on its way: nothing is sent
    sv, h = direct12(45)
    sv.inv[1] = { id = 16535, count = 1, extra = OWN_DATA }
    h.client.select_inventory(1)
    h.client.deposit()
    h.shown = { [1] = { id = 16535, count = 1, extra = '03' .. string.rep('00', 23) } }
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0, 'changed meanwhile: nothing stored')
    h.shown = nil

    -- no answer at all: given up, said so, nothing is sent
    sv, h = direct12(45)
    sv.inv[1] = { id = 16535, count = 1, extra = OWN_DATA }
    h.drop = function(body) return string.match(body, ' inv ') and 'answer' or nil end
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0 and h.client.S.armed == nil and h.client.S.status.level == 'bad'
        and string.find(h.client.S.status.text, 'Nothing was sent', 1, true) ~= nil, 'no answer: ' .. h.client.S.status.text)
    h.drop = nil

    -- a game client without own data: the press leads to the confirmation, not to a deposit
    sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12 }
    h.noExtra = true
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    check(sv.applied == 0 and h.sent('put') == 0 and h.client.S.confirm ~= nil, 'the confirmation is asked, nothing is sent by itself')
    check(h.client.confirm_deposit() == true, 'confirmed')
    h.settle()
    check(sv.applied == 1, 'stored after the confirmation')
    h.noExtra = false

    -- a marked row, pressed at once: withdrawn once the server has described it
    sv, h = direct12(45)
    sv.rows[7].flags = 's'
    sv.rev = sv.rev + 1
    h.client.refresh()
    h.settle()
    local row
    for _, r in ipairs(h.client.S.cat.rows) do
        if r.id == 7 then
            row = r
        end
    end

    mark = #h.wire
    h.client.select_row(row)
    check(h.client.check_withdraw() == 'ahead' and h.client.withdraw() == false and h.client.withdraw() == false, 'the press is remembered')
    verdict = h.client.check_withdraw()
    check(verdict == 'armed' and h.sent('take') == 0, 'nothing before the answer')
    h.settle()
    check(string.find(ops12(h, mark), 'item take', 1, true) == 1 and sv.applied == 1 and sv.rows[7] == nil, 'asked, then withdrawn once: ' .. ops12(h, mark))

    -- a transfer is still being settled: a remembered press is not carried out on top of it
    sv, h = direct12(45)
    sv.inv[1], sv.inv[2] = { id = 4098, count = 12 }, { id = 16535, count = 1, extra = OWN_DATA }
    h.client.select_inventory(1)
    h.client.deposit()
    h.client.select_inventory(2)
    check(h.client.deposit() == false and h.client.S.armed == nil, 'no press is taken while a transfer is under way')
    h.settle()
    check(sv.applied == 1 and sv.inv[2] ~= nil, 'one transfer')
end

section('(0.5.5) items whose data the server rewrites on the way to the game')
do
    local function u32(n)
        local out = ''
        for _ = 1, 4 do
            out = out .. string.format('%02x', n % 256)
            n = math.floor(n / 256)
        end

        return out
    end

    -- what the game is given for an item with charges (src/map/packets/s2c/0x020_item_attr.cpp): byte 0 = 01, byte 3 =
    -- flags; while it waits, bytes 4-7 = next use and 8-11 = now + use delay
    local function packet(held, max, waits)
        local left = tonumber(string.sub(held, 3, 4), 16)
        local flags = 0x80 + (left < max and 0x10 or 0) + ((left > 0 and not waits) and 0x40 or 0) + (left == 0 and 0x20 or 0)
        local times = (left > 0 and waits) and (u32(700007200) .. u32(700000005)) or string.sub(held, 9, 24)
        return '01' .. string.sub(held, 3, 6) .. string.format('%02x', flags) .. times .. string.sub(held, 25)
    end

    local SIG = '54657374' .. string.rep('00', 8)
    local OTHER = '58657374' .. string.rep('00', 8)
    local NONE = string.rep('00', 12)
    local function held(charges, last, tail)
        return '00' .. charges .. '0000' .. (last and u32(700000000) or '00000000') .. '00000000' .. (tail or NONE)
    end

    local function try(id, server_data, shown)
        local sv, h = direct12(45)
        sv.inv[1] = { id = id, count = 1, extra = server_data }
        h.shown = { [1] = { id = id, count = 1, extra = shown } }
        h.client.select_inventory(1)
        h.settle()
        local verdict = h.client.check_deposit()
        h.client.deposit()
        h.settle()
        return verdict, sv.applied, h.sent('put')
    end

    check(#packet(held('01'), 1) == 48 and string.sub(packet(held('01'), 1), 1, 8) == '010100c0', 'fixture: ' .. packet(held('01'), 1))
    for name, c in pairs({
        ['never used (Echad Ring 1 / 1)'] = { held('01'), packet(held('01'), 1) },
        ['never used, flags without "ready"'] = { held('01'), packet(held('01'), 1, true) },
        ['used, waiting'] = { held('03', true), packet(held('03', true), 5, true) },
        ['used, ready again'] = { held('03', true), packet(held('03', true), 5) },
        ['no charges left'] = { held('00', true), packet(held('00', true), 5) },
        ['signed'] = { held('02', false, SIG), packet(held('02', false, SIG), 5) },
    }) do
        local verdict, applied, puts = try(27556, c[1], c[2])
        check(verdict == 'ok' and applied == 1 and puts == 1, 'charges, ' .. name .. ': ' .. verdict .. ' / ' .. applied)
    end

    for name, c in pairs({
        ['another number of charges'] = { 27556, held('03'), packet(held('02'), 5) },
        ['another signature'] = { 27556, held('03', false, SIG), packet(held('03', false, OTHER), 5) },
        ['another byte 2'] = { 27556, '00030100' .. string.rep('00', 20), packet(held('03'), 5) },
        ['another augment'] = { 16535, '0203' .. string.rep('00', 22), '0204' .. string.rep('00', 22) },
        ['a weapon, more than the points differ'] = { 19102, 'f401' .. string.rep('00', 22), '000001' .. string.rep('00', 21) },
    }) do
        local verdict, applied, puts = try(c[1], c[2], c[3])
        check(verdict == 'mismatch' and applied == 0 and puts == 0, name .. ' is refused: ' .. verdict .. ' / ' .. applied)
    end

    -- weapon skill points (500), the game shows none. As plain as it looks it goes directly, the server refuses that
    -- as "stale" (its data differs), and from then on it is asked about first and goes in
    local sv, h = direct12(45)
    local HELD = 'f401' .. string.rep('00', 22)
    sv.inv[1] = { id = 19102, count = 1, extra = HELD }
    h.shown = { [1] = { id = 19102, count = 1, extra = EXTRA } }
    h.client.select_inventory(1)
    h.client.deposit()
    h.settle()
    check(sv.applied == 0, 'the first press: the server sees other data')
    h.client.select_inventory(1)
    h.settle()
    check(h.client.check_deposit() == 'ok', 'a weapon with points: ' .. h.client.check_deposit())
    h.client.deposit()
    h.settle()
    check(sv.applied == 1, 'a weapon with points is stored')

    -- the same zeroed bytes on anything but a weapon: a real difference
    sv, h = direct12(45, { config = { direct = false } })
    sv.inv[1] = { id = 4098, count = 1, extra = HELD }
    h.shown = { [1] = { id = 4098, count = 1, extra = EXTRA } }
    h.client.select_inventory(1)
    h.settle()
    check(h.client.check_deposit() == 'mismatch', 'not a weapon: ' .. h.client.check_deposit())
end

section('(responsiveness) what is recorded about a line the game refuses')
do
    local sv, h = direct12(45)
    sv.inv[1] = { id = 4098, count = 12 }
    h.run(3)
    h.client.command_seen('/echo something else')
    h.client.select_inventory(1)
    h.rejectNext = 1
    h.client.deposit()
    h.settle()
    local D = h.client.D
    local rec = D.refused[1]
    check(#D.refused == 1 and h.client.S.stats.refused == 1 and sv.applied == 1, 'one line refused, the transfer still made once')
    check(rec ~= nil and rec.op == 'put' and rec.try == 1 and rec.outcome == 'sent again and answered', 'what it was and how it ended: ' .. tostring(rec and rec.outcome))
    check(rec ~= nil and type(rec.sinceOwn) == 'number' and rec.sinceOwn >= 1 and type(rec.sinceOther) == 'number' and type(rec.sinceArea) == 'number'
        and rec.spacing == 1.0, 'the times around it')
    local text = table.concat(h.client.diag_lines(), '\n')
    check(string.find(text, 'refused line 1: put (try 1)', 1, true) ~= nil and string.find(text, 'sent again and answered', 1, true) ~= nil, 'shown by "/trove perf":\n' .. text)
    -- nothing of the line itself, of the request id, the scope or the chat is kept or shown
    local reqid = string.match(h.wire[#h.wire], ' put %x+ (%S+) ')
    check(reqid ~= nil and not string.find(text, reqid, 1, true) and not string.find(text, sv.scope, 1, true) and not string.find(text, '!trove', 1, true)
        and not string.find(text, 'something else', 1, true), 'no content of any line')
    for _, r in ipairs(D.refused) do
        for k, v in pairs(r) do
            check(type(v) == 'number' or k == 'op' or k == 'outcome', 'a refused-line record holds numbers, the request type and the outcome only: ' .. k)
        end
    end

    -- a line refused again and again is given up; the record says so; a reading request is simply asked again later
    h.rejectNext = 10
    h.client.refresh()
    h.settle()
    local gaveUp = 0
    for _, r in ipairs(D.refused) do
        gaveUp = gaveUp + ((r.outcome == 'given up after 4 refusals' and r.op == 'info') and 1 or 0)
    end

    check(#D.refused >= 5 and gaveUp >= 1, 'given up is recorded: ' .. gaveUp .. ' of ' .. #D.refused)
    h.rejectNext = nil
    -- the list holds the last twenty at most
    while #D.refused < 20 do
        D.refused[#D.refused + 1] = { op = 'info', try = 1, outcome = 'x' }
    end

    h.run(3)
    h.rejectNext = 1
    h.client.refresh()
    h.settle()
    check(#D.refused == 20 and D.refused[20].outcome == 'sent again and answered', 'the record keeps the last twenty: ' .. #D.refused)
    h.client.diag_reset()
    check(#h.client.D.refused == 0 and h.client.D.direct == 0 and h.client.D.armed == 0, 'reset')
end

-- ---------------------------------------------------------------------------------------------------------------------
-- Merge Stacks: the estimate, the question, the request and its recovery
-- ---------------------------------------------------------------------------------------------------------------------
-- a server that can merge, with: item 4381 as 2 and 8 and a signed 3; item 4096 as 5, 5, 5; item 4097 as a full 12
local function merge12(more, serverMore)
    local sv = server()
    sv.bulk, sv.realFp, sv.merge = true, true, true
    for k, v in pairs(serverMore or {}) do
        sv[k] = v
    end

    for _, r in ipairs({ { 4381, 2 }, { 4381, 8 }, { 4381, 3, 's' }, { 4096, 5 }, { 4096, 5 }, { 4096, 5 }, { 4097, 12 } }) do
        sv.rows[sv.nextRow] = { itemId = r[1], qty = r[2], flags = r[3] }
        sv.nextRow = sv.nextRow + 1
    end

    local opts = { config = { direct = true } }
    for k, v in pairs(more or {}) do
        opts[k] = v
    end

    local h = harness(sv, opts)
    h.client.set_catalog(true)
    h.settle()
    return sv, h
end

section('(merge) the estimate and the question')
do
    local sv, h = merge12()
    local verdict, text, est = h.client.check_merge()
    check(verdict == 'ok' and text == nil, 'something can be joined: ' .. tostring(verdict))
    -- 2 + 8 -> one stack (one slot); 5 + 5 + 5 -> 12 and 3 (one slot); the signed 3 and the full 12 do not count
    check(est ~= nil and est.stacks == 5 and est.into == 3 and est.freed == 2 and est.items == 2, 'the estimate: ' .. (est and (est.stacks .. ' into ' .. est.into) or '?'))

    -- the button opens the question; nothing is sent by it
    local mark = #h.wire
    check(h.client.merge() == true and h.client.S.mergeAsk ~= nil and h.client.S.mergeAsk.estimate.freed == 2, 'the question is open')
    verdict = h.client.check_merge()
    check(verdict == 'ask' and h.client.merge() == false, 'pressed again while the question is open: nothing more')
    h.run(3)
    check(ops12(h, mark) == '' and sv.applied == 0 and h.client.S.pending == nil, 'the button alone sends nothing: ' .. ops12(h, mark))

    -- "Cancel" closes it; so do a selection and a change of area
    h.client.cancel_merge()
    check(h.client.S.mergeAsk == nil and h.client.confirm_merge() == false and h.sent('merge') == 0, 'cancelled: a later yes does nothing')
    h.client.merge()
    h.client.select_row(h.client.S.cat.rows[1])
    check(h.client.S.mergeAsk == nil, 'a selection closes the question')
    h.client.clear_selection()
    h.client.merge()
    h.client.zone(true)
    check(h.client.S.mergeAsk == nil, 'a change of area closes the question')
    h.client.zone(false)
    h.settle()
    check(sv.applied == 0 and h.sent('merge') == 0, 'nothing was merged along the way')

    -- when nothing can be estimated or joined, the button rests
    sv, h = merge12({ noStack = true })
    verdict, text = h.client.check_merge()
    check(verdict == 'wait' and h.client.merge() == false and h.client.S.mergeAsk == nil, 'no stack sizes from the game: no estimate, no merge: ' .. tostring(verdict))
    sv, h = merge12({ stack = 99 })
    verdict, text, est = h.client.check_merge()
    check(verdict == 'ok' and est.freed == 3 and est.into == 2, 'with larger stacks the estimate follows: ' .. tostring(est and est.freed))
    sv, h = merge12()
    for id, r in pairs(sv.rows) do
        if r.flags == nil and r.qty < 12 then
            sv.rows[id] = nil
        end
    end

    sv.rev = sv.rev + 1
    h.client.refresh()
    h.settle()
    verdict, text, est = h.client.check_merge()
    check(verdict == 'none' and est.freed == 0 and h.client.merge() == false and h.client.S.mergeAsk == nil, 'nothing to join: ' .. tostring(verdict))

    -- what the server never joins is not counted: Rare items, Exclusive items (the game's item data says which)
    sv, h = merge12({ flags = { [4381] = 0x8000 } })
    verdict, text, est = h.client.check_merge()
    check(verdict == 'ok' and est.freed == 1 and est.stacks == 3 and est.items == 1, 'a Rare item is not counted: ' .. tostring(est and est.freed))
    sv, h = merge12({ flags = { [4096] = 0x0040 + 0x2000 + 0x4000 } })
    verdict, text, est = h.client.check_merge()
    check(verdict == 'ok' and est.freed == 1 and est.stacks == 2, 'an Exclusive item is not counted: ' .. tostring(est and est.freed))
    sv, h = merge12({ flags = { [4381] = 0x8000, [4096] = 0x6040 } })
    check(h.client.check_merge() == 'none', 'only Rare and Exclusive stacks: nothing to join')
    -- ...while ammunition is (an equippable item: the "can equip" flag, and others that are neither Rare nor
    -- Exclusive, make no difference - the server joins plain stacks of arrows and bolts like any other)
    sv, h = merge12({ flags = { [4381] = 0x0800 + 0x0004, [4096] = 0x0800, [4097] = 0x0040 } })
    verdict, text, est = h.client.check_merge()
    check(verdict == 'ok' and est.freed == 2 and est.stacks == 5, 'ammunition is counted: ' .. tostring(est and est.freed))
    -- the list is not complete: no estimate
    sv = server()
    sv.bulk, sv.merge = true, true
    fill12(sv, 450)
    h = harness(sv, { config = { direct = true } })
    h.client.set_catalog(true)
    till12(h, function() return h.client.S.cat.loading and h.client.S.cat.got >= 200 end, 30)
    verdict = h.client.check_merge()
    check(verdict == 'wait' and h.client.merge() == false, 'while the trove is being read: ' .. tostring(verdict))
    h.settle()
    -- the window does not read the whole trove (no list to estimate from): not offered
    sv, h = merge12()
    h.client.set_catalog(false)
    check(h.client.check_merge() == 'off', 'without the whole-trove list')
end

section('(merge) the request: sent once after the yes, the server\'s result shown, the trove read again')
do
    local sv, h = merge12()
    h.client.merge()
    local mark = #h.wire
    check(h.client.confirm_merge() == true and h.note() ~= nil and h.note().op == 'merge' and h.note().state == 'sent', 'the request is recorded before it is sent')
    check(h.client.S.pending ~= nil and h.client.S.status.text == 'Merging stacks...' and h.client.S.status.level == 'muted', 'not shown as done yet: ' .. h.client.S.status.text)
    check(h.client.merge() == false and h.client.confirm_merge() == false, 'pressed again while it runs: nothing more')
    h.settle()
    local S = h.client.S
    local ok, why = same12(h, sv)
    check(string.match(h.wire[mark + 1], '^2 %w+ merge ' .. sv.scope .. ' [%w_%-]+$') ~= nil, 'the request line: ' .. tostring(h.wire[mark + 1]))
    check(string.find(ops12(h, mark), 'merge info rows', 1, true) == 1 and h.sent('merge') == 1 and sv.merges == 1, 'one request, then the trove is read again: ' .. ops12(h, mark))
    -- the SERVER's numbers: 2 slots freed, 5 stacks left (not the estimate's wording)
    check(S.pending == nil and h.note() == nil and S.status.level == 'ok' and S.status.text == 'Merged: 2 slots freed, 5 stacks now.', 'the result: ' .. S.status.text)
    check(ok and S.cat.loaded and #S.cat.rows == 5 and S.info.used == 5 and S.cat.rev == sv.rev, 'the list after the merge: ' .. tostring(why))
    check(h.client.check_merge() == 'none' and h.client.D.merges == 1, 'nothing more to join')

    -- the joined stack can be taken out directly afterwards (its row is the server's)
    local joined
    for _, row in ipairs(S.cat.rows) do
        if row.itemId == 4381 and not row.signed then
            joined = row
        end
    end

    check(joined ~= nil and joined.qty == 10, 'two and eight are ten in one row')
    h.client.select_row(joined)
    check(h.client.withdraw() == true, 'withdraw the joined stack')
    h.settle()
    check(sv.rows[joined.id] == nil and h.client.S.status.level == 'ok', 'withdrawn')

    -- the server joins less than the list suggested (its own rules: here its stack size is 99, so it joins more;
    -- the other way round below): the result shown is always the server's
    sv, h = merge12(nil, { stack = 99 })
    h.client.merge()
    h.client.confirm_merge()
    h.settle()
    check(h.client.S.status.text == 'Merged: 3 slots freed, 4 stacks now.', 'the server\'s own result: ' .. h.client.S.status.text)

    -- the server finds nothing to join although the list suggested it: said so, nothing changed
    sv, h = merge12({ stack = 99 }, { stack = 5 })
    local before = sv.rev
    h.client.merge()
    h.client.confirm_merge()
    h.settle()
    S = h.client.S
    check(S.pending == nil and S.status.text == P.message('nothing') and S.status.level == 'bad' and sv.rev == before and (sv.merges or 0) == 0, 'nothing to join on the server: ' .. S.status.text)
    check(S.mergeOff == nil and h.client.check_merge() == 'ok', 'the button stays (the server can merge)')

    -- a transfer is under way: no merge on top of it; and no transfer while a merge runs
    sv, h = merge12()
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    h.client.deposit()
    check(h.client.merge() == false and h.client.S.mergeAsk == nil, 'no merge while a transfer runs')
    h.settle()
    h.client.merge()
    h.client.confirm_merge()
    sv.inv[2] = { id = 4096, count = 12 }
    h.client.select_inventory(2)
    check(h.client.deposit() == false, 'no transfer while a merge runs')
    h.settle()
    check(sv.merges == 1 and sv.applied == 2, 'one transfer, one merge')

    -- transfers are not allowed right now (in combat): the button and the yes both rest
    sv, h = merge12()
    sv.can, sv.block = false, 'combat'
    h.client.refresh()
    h.settle()
    check(h.client.merge() == false and h.client.S.mergeAsk == nil and h.client.S.status.text == P.message('combat'), 'in combat: ' .. h.client.S.status.text)
end

section('(merge) a server that cannot merge, uncertain outcomes, cancelling')
do
    -- an older server does not know the request: nothing happened, and the button is gone for the session
    local sv, h = merge12(nil, { merge = false })
    check(h.client.check_merge() == 'ok', 'offered until the server says it cannot')
    h.client.merge()
    h.client.confirm_merge()
    h.settle()
    local S = h.client.S
    check(S.pending == nil and h.note() == nil and S.mergeOff == 'badreq' and S.status.level == 'bad' and string.find(S.status.text, 'cannot merge', 1, true) ~= nil,
        'an older server: ' .. S.status.text)
    check(h.client.check_merge() == 'off' and h.client.merge() == false and h.sent('merge') == 1, 'not offered again')
    local ok, why = same12(h, sv)
    check(ok and (sv.merges or 0) == 0, 'nothing changed: ' .. tostring(why))
    -- transfers work as before
    sv.inv[1] = { id = 4098, count = 12 }
    h.client.select_inventory(1)
    check(h.client.deposit() == true, 'a deposit on the older server')
    h.settle()
    check(sv.applied == 1, 'stored')

    -- a server whose database has no merge table yet
    sv, h = merge12()
    sv.refuseTransfer = 'nomerge'
    h.client.merge()
    h.client.confirm_merge()
    h.settle()
    check(h.client.S.mergeOff == 'nomerge' and h.client.S.status.text == P.message('nomerge') and h.client.check_merge() == 'off', 'no merge table: ' .. h.client.S.status.text)

    -- the answer is lost: uncertain, transfers stop, the server is asked about that request - and it was carried out
    sv, h = merge12()
    local lost
    h.drop = function(body)
        if lost == nil and string.match(body, ' merge ') then
            lost = body
        end

        return body == lost and 'answer' or nil
    end
    h.client.merge()
    h.client.confirm_merge()
    till12(h, function() return h.client.S.pending ~= nil and h.client.S.pending.state == 'unresolved' end, 30)
    check(h.client.S.pending ~= nil and h.client.S.status.level ~= 'ok' and h.client.blocked() ~= nil and h.note() ~= nil, 'uncertain: not shown as done, transfers stopped')
    check(h.client.merge() == false, 'no second merge while the first is uncertain')
    h.drop = nil
    h.settle()
    S = h.client.S
    ok, why = same12(h, sv)
    check(S.pending == nil and sv.merges == 1 and h.sent('merge') == 1 and S.status.text == 'Merged: 2 slots freed, 5 stacks now. (confirmed by the server)' and ok,
        'settled by the status question: ' .. S.status.text)

    -- the request never reached the server: it says so; sent again - one merge
    sv, h = merge12()
    lost = nil
    h.drop = function(body)
        if lost == nil and string.match(body, ' merge ') then
            lost = body
        end

        return body == lost and 'request' or nil
    end
    h.client.merge()
    h.client.confirm_merge()
    till12(h, function() return h.client.S.pending ~= nil and h.client.S.pending.state == 'absent' end, 60)
    check(h.client.S.pending ~= nil and h.client.S.pending.state == 'absent' and (sv.merges or 0) == 0, 'the server never got it')
    h.drop = nil
    check(h.client.retry_pending() == true, 'send again')
    h.settle()
    check(sv.merges == 1 and h.client.S.pending == nil and h.sent('merge') == 2, 'one merge after the retry')
    -- (the same request id both times)
    local first, second
    for _, body in ipairs(h.wire) do
        local id = string.match(body, ' merge %x+ ([%w_%-]+)$')
        if id then
            first, second = first or id, id
        end
    end

    check(first ~= nil and first == second, 'the retry carries the same request id')

    -- ...or cancelled instead: the server refuses that id from then on, nothing is merged
    sv, h = merge12()
    lost = nil
    h.drop = function(body)
        if lost == nil and string.match(body, ' merge ') then
            lost = body
        end

        return body == lost and 'request' or nil
    end
    h.client.merge()
    h.client.confirm_merge()
    till12(h, function() return h.client.S.pending ~= nil and h.client.S.pending.state == 'absent' end, 60)
    h.drop = nil
    check(h.client.cancel_pending() == true, 'cancel it')
    h.settle()
    check(h.client.S.pending == nil and (sv.merges or 0) == 0 and h.note() == nil, 'cancelled: nothing merged')
    ok, why = same12(h, sv)
    check(ok, 'the list is the server\'s: ' .. tostring(why))

    -- the addon is reloaded with a merge still uncertain: the note is found, the server asked, the outcome shown
    sv, h = merge12()
    lost = nil
    h.drop = function(body)
        if lost == nil and string.match(body, ' merge ') then
            lost = body
        end

        return body == lost and 'answer' or nil
    end
    h.client.merge()
    h.client.confirm_merge()
    h.run(3)
    local files = h.files
    check(sv.merges == 1 and h.note() ~= nil, 'fixture: carried out, the answer lost, the note on disk')
    local h2 = harness(sv, { config = { direct = true }, files = files })
    h2.client.set_catalog(true)
    h2.settle()
    check(h2.client.S.pending == nil and h2.note() == nil and h2.sent('merge') == 0 and string.find(h2.client.S.status.text, 'confirmed by the server', 1, true) ~= nil,
        'after a reload: ' .. h2.client.S.status.text)
    ok, why = same12(h2, sv)
    check(ok and sv.merges == 1, 'one merge, the list right: ' .. tostring(why))

    -- another world answers (the scope changed): refused, nothing merged, the server is asked who it is
    sv, h = merge12()
    h.client.merge()
    sv.scope = '00000000000000b2'
    h.client.confirm_merge()
    h.settle()
    check((sv.merges or 0) == 0 and h.client.S.pending == nil and h.client.S.scope == sv.scope, 'a merge for another world is not carried out')
end

print(string.format('client: %d checks, %d failures', checks, failures))
os.exit(failures == 0 and 0 or 1)
