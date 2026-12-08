-- XITrove addon: ui.lua and theme.lua against a recording stand-in for ImGui (no game).
-- Checks what the window offers in each state, that disabled buttons do nothing, and that every Begin / Push has its
-- End / Pop - also when a draw call fails half-way. It cannot check how the window looks: that needs the game.
local here = (arg and arg[0] or ''):match('^(.*)[/\\]') or '.'
local ADDON = os.getenv('XITROVE_ADDON_DIR') or (here .. '/../../addons-src/XITrove')
local P = dofile(ADDON .. '/protocol.lua')
local Xifo = dofile(ADDON .. '/xifo_ui.lua')
local Theme = dofile(ADDON .. '/theme.lua')
local View = dofile(ADDON .. '/view.lua')
local Icons = dofile(ADDON .. '/icons.lua')
local UI = dofile(ADDON .. '/ui.lua')
Theme.init(Xifo)
Theme.set('classic') -- (the checks of the old window were written against Classic; the themes have their own section)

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

-- the constants ui.lua and theme.lua look up with rawget(_G, ...)
local n = 0
for _, name in ipairs({ 'ImGuiCol_WindowBg', 'ImGuiCol_ChildBg', 'ImGuiCol_PopupBg', 'ImGuiCol_Text', 'ImGuiCol_TextDisabled', 'ImGuiCol_Border',
    'ImGuiCol_Separator', 'ImGuiCol_FrameBg', 'ImGuiCol_FrameBgHovered', 'ImGuiCol_FrameBgActive', 'ImGuiCol_Button', 'ImGuiCol_ButtonHovered',
    'ImGuiCol_ButtonActive', 'ImGuiCol_Header', 'ImGuiCol_HeaderHovered', 'ImGuiCol_HeaderActive', 'ImGuiCol_CheckMark', 'ImGuiCol_SliderGrab',
    'ImGuiCol_ScrollbarGrab', 'ImGuiCol_TableHeaderBg', 'ImGuiCol_TableBorderStrong', 'ImGuiCol_TableBorderLight', 'ImGuiCol_TableRowBg',
    'ImGuiCol_TableRowBgAlt', 'ImGuiCol_TitleBg', 'ImGuiCol_TitleBgActive', 'ImGuiCol_TitleBgCollapsed', 'ImGuiStyleVar_WindowPadding',
    'ImGuiStyleVar_FramePadding', 'ImGuiStyleVar_ItemSpacing', 'ImGuiStyleVar_ItemInnerSpacing', 'ImGuiStyleVar_CellPadding',
    'ImGuiCol_ScrollbarBg', 'ImGuiCol_ScrollbarGrabHovered', 'ImGuiCol_ScrollbarGrabActive', 'ImGuiStyleVar_WindowRounding',
    'ImGuiStyleVar_ChildRounding', 'ImGuiStyleVar_FrameRounding', 'ImGuiStyleVar_PopupRounding', 'ImGuiStyleVar_FrameBorderSize' }) do
    n = n + 1
    _G[name] = n
end

-- A recording ImGui. click = label prefix of the button / selectable that reports a click this frame.
local function mock()
    local m = { colors = 0, vars = 0, child = 0, table = 0, disabled = 0, combo = 0, texts = {}, buttons = {}, selectables = {}, calls = 0,
                maxColors = 0, underflow = false, images = {}, dummies = 0, inputs = {}, combos = {}, tips = {} }
    local g = {}
    local function hit(label)
        return m.click ~= nil and string.sub(label, 1, #m.click) == m.click
    end

    local function count()
        m.calls = m.calls + 1
        if m.failAt and m.calls == m.failAt then
            error('mock imgui failure')
        end
    end

    function g.PushStyleColor(id, color)
        count()
        assert(type(id) == 'number' and type(color) == 'table' and #color == 4, 'PushStyleColor arguments')
        m.colors = m.colors + 1
        m.maxColors = math.max(m.maxColors, m.colors)
    end

    function g.PopStyleColor(k)
        m.colors = m.colors - (k or 1)
        m.underflow = m.underflow or m.colors < 0
    end

    function g.PushStyleVar(id, v)
        count()
        m.vars = m.vars + 1
    end

    function g.PopStyleVar(k)
        m.vars = m.vars - (k or 1)
        m.underflow = m.underflow or m.vars < 0
    end

    function g.BeginChild(id, size, flags)
        count()
        m.child = m.child + 1
        return true
    end

    function g.EndChild()
        m.child = m.child - 1
        m.underflow = m.underflow or m.child < 0
    end

    function g.BeginTable(id, cols, flags, size)
        count()
        if m.noTables then
            return false
        end

        m.table = m.table + 1
        return true
    end

    function g.EndTable()
        m.table = m.table - 1
        m.underflow = m.underflow or m.table < 0
    end

    function g.BeginDisabled(on)
        count()
        m.disabled = m.disabled + 1
    end

    function g.EndDisabled()
        m.disabled = m.disabled - 1
        m.underflow = m.underflow or m.disabled < 0
    end

    function g.Button(label, size)
        count()
        m.buttons[#m.buttons + 1] = { label = label, enabled = m.disabled == 0 }
        return hit(label) -- (a real ImGui never reports a click on a disabled button; this one does, to test ui.lua's own guard)
    end

    function g.Selectable(label, selected, flags)
        count()
        m.selectables[#m.selectables + 1] = { label = label, selected = selected == true, inCombo = m.combo > 0 }
        return hit(label)
    end

    -- a search field: m.type = { ['##xt-find-inv'] = 'text' } types into it this frame
    function g.InputTextWithHint(label, hint, buf, size)
        count()
        if m.noHint then
            error('this ImGui has no hinted field')
        end

        assert(type(buf) == 'table' and type(buf[1]) == 'string', 'InputText buffer')
        m.inputs[#m.inputs + 1] = label
        if m.type and m.type[label] ~= nil then
            buf[1] = m.type[label]
            return true
        end

        return false
    end

    -- the plain field (an ImGui without the hinted one, or whose hinted one fails: m.noHint)
    function g.InputText(label, buf, size)
        count()
        assert(type(buf) == 'table' and type(buf[1]) == 'string', 'InputText buffer')
        m.inputs[#m.inputs + 1] = label
        m.plainInputs = (m.plainInputs or 0) + 1
        if m.type and m.type[label] ~= nil then
            buf[1] = m.type[label]
            return true
        end

        return false
    end

    -- a drop-down: m.open = '##xt-cat-inv' opens that one this frame (its entries are then drawn as selectables)
    function g.BeginCombo(label, preview)
        count()
        m.combos[#m.combos + 1] = { label = label, preview = preview }
        if m.open == label then
            m.combo = m.combo + 1
            return true
        end

        return false
    end

    function g.EndCombo()
        m.combo = m.combo - 1
        m.underflow = m.underflow or m.combo < 0
    end

    function g.Image(texture, size)
        count()
        assert(texture ~= nil and type(size) == 'table' and size[1] > 0, 'Image arguments')
        m.images[#m.images + 1] = texture
    end

    function g.Dummy(size)
        count()
        m.dummies = m.dummies + 1
    end

    function g.TextUnformatted(text)
        count()
        m.tips[#m.tips + 1] = text
    end

    function g.BeginTooltip()
        return true
    end

    function g.EndTooltip() end

    function g.Text(text)
        count()
        m.texts[#m.texts + 1] = text
    end

    function g.TextColored(color, text)
        count()
        assert(type(color) == 'table' and #color == 4, 'TextColored without a colour: ' .. tostring(text))
        m.texts[#m.texts + 1] = text
    end

    function g.TextWrapped(text)
        count()
        m.texts[#m.texts + 1] = text
    end

    function g.InputInt(label, buf)
        count()
        if m.typeQty then
            buf[1] = m.typeQty
            return true
        end

        return false
    end

    -- m.avail = { w, h }: the room the window has (default 640 x 420)
    function g.GetContentRegionAvail()
        local a = m.avail or { 640, 420 }
        return a[1], a[2]
    end

    -- text is measured as m.charW (default 7) per character and m.lineH (default 14) high: a bigger font or UI scale
    -- is a bigger m.charW / m.lineH. m.noMeasure: an ImGui that cannot measure.
    if not m.noMeasure then
        function g.CalcTextSize(text)
            return #tostring(text) * (m.charW or 7), m.lineH or 14
        end
    end

    -- the layout of the lists' controls: m.widths[label] = the width set for that field or drop-down,
    -- m.sameLine[label] = it was put on the row of the item before it
    m.widths, m.sameLine = {}, {}
    local nextWidth, sameLine
    local function placed(label)
        m.widths[label], m.sameLine[label] = nextWidth, sameLine == true
        nextWidth, sameLine = nil, nil
    end

    for _, name in ipairs({ 'InputTextWithHint', 'InputText', 'BeginCombo', 'Button' }) do
        local inner = g[name]
        g[name] = function(label, ...)
            if not (name == 'InputTextWithHint' and m.noHint) then
                placed(label)
            end

            return inner(label, ...)
        end
    end

    function g.SetNextItemWidth(w)
        count()
        nextWidth = w
    end

    function g.SameLine()
        count()
        sameLine = true
    end

    for _, name in ipairs({ 'Text', 'TextColored', 'TextWrapped', 'Selectable', 'Dummy', 'Image', 'Separator' }) do
        local inner = g[name]
        if inner then
            g[name] = function(...)
                sameLine = nil
                return inner(...)
            end
        end
    end

    for _, name in ipairs({ 'Separator', 'TableSetupColumn', 'TableNextRow', 'TableSetColumnIndex', 'SetTooltip' }) do
        g[name] = g[name] or function()
            count()
        end
    end

    function g.IsItemHovered()
        return m.hover == true
    end

    m.g = g
    function m.balanced()
        return m.colors == 0 and m.vars == 0 and m.child == 0 and m.table == 0 and m.disabled == 0 and m.combo == 0 and not m.underflow
    end

    -- the rows of the two lists (not the entries of an opened drop-down)
    function m.rows()
        local out = {}
        for _, sel in ipairs(m.selectables) do
            if not sel.inCombo then
                out[#out + 1] = sel
            end
        end

        return out
    end

    function m.has(text)
        for _, t in ipairs(m.texts) do
            if string.find(t, text, 1, true) then
                return true
            end
        end

        return false
    end

    function m.button(prefix)
        for _, b in ipairs(m.buttons) do
            if string.sub(b.label, 1, #prefix) == prefix then
                return b
            end
        end
    end

    return m
end

-- a stand-in for client.lua: the state the window reads, and a record of what the window called
local function client(state)
    local c = { calls = {} }
    c.S = { char = 'Tester', avail = nil, info = { used = 2, capacity = 1000, rev = 3, canTransfer = true, block = '', locked = '' },
            rows = {}, more = false, pageLoaded = true, sel = nil, confirm = nil, pending = nil, status = { text = '', level = 'muted' } }
    for k, v in pairs(state or {}) do
        if v == false and k ~= 'more' and k ~= 'pageLoaded' then
            c.S[k] = nil
        else
            c.S[k] = v
        end
    end

    c.blockedText, c.depositVerdict, c.withdrawVerdict, c.isBusy = nil, { 'ok' }, { 'ok' }, false
    for _, name in ipairs({ 'refresh', 'select_inventory', 'select_row', 'set_quantity', 'deposit', 'confirm_deposit', 'cancel_confirm', 'withdraw',
        'check_pending', 'retry_pending', 'cancel_pending', 'page_next', 'page_prev', 'set_catalog', 'merge', 'confirm_merge', 'cancel_merge' }) do
        c[name] = function(a)
            c.calls[#c.calls + 1] = { name = name, arg = a }
        end
    end

    function c.called(name)
        for _, call in ipairs(c.calls) do
            if call.name == name then
                return call
            end
        end
    end

    function c.blocked()
        return c.blockedText
    end

    function c.check_deposit()
        return c.depositVerdict[1], c.depositVerdict[2]
    end

    function c.check_withdraw()
        return c.withdrawVerdict[1], c.withdrawVerdict[2]
    end

    function c.busy()
        return c.isBusy
    end

    function c.page_number()
        return c.page or 1
    end

    return c
end

local INVENTORY = { [1] = { id = 4098, count = 12, flags = 0 }, [2] = { id = 16535, count = 1, flags = 5 }, [4] = { id = 4096, count = 3, flags = 0 } }

-- the item resources of the stand-in game (Type and Flags as the game has them: view.lua's categories)
local RESOURCE = {
    [4096] = { Type = 8 }, [4097] = { Type = 8 }, [4098] = { Type = 8 }, [16535] = { Type = 4 }, [10775] = { Type = 5, MaxCharges = 3 },
    [4381] = { Type = 7, Flags = 0x0200 }, [671] = { Type = 1 }, [4609] = { Type = 7, Flags = 0x0280 },
}

-- one frame: the theme pushed, the window drawn, the theme popped (as XITrove.lua does it).
-- more: { icon = function, prefs = table, themed = function(name), keep = true (the lists keep what was typed and opened) }
local function frame(c, m, inventory, more)
    more = more or {}
    if not more.keep then
        UI.lists.inv.search[1], UI.lists.trove.search[1], UI.lists.inv.expanded, UI.lists.trove.expanded = '', '', {}, {}
        UI.lists.inv.shown, UI.lists.trove.shown = nil, nil
    end

    UI.lists.noHint = nil

    UI.init({
        imgui = m.g, theme = Theme, client = c, protocol = P, view = View, xifo = Xifo,
        inventory = { max = function() return 30 end, get = function(slot) return (inventory or INVENTORY)[slot] end },
        item_name = function(id) return 'item' .. id end,
        item = more.item or function(id) return RESOURCE[id] or {} end,
        icon = more.icon, prefs = more.prefs, on_theme = more.themed,
    })
    local token = Theme.push(m.g)
    local ok, err = pcall(UI.draw)
    Theme.pop(m.g, token)
    return ok, err
end

section('the theme')
do
    local m = mock()
    local token = Theme.push(m.g)
    -- xifo_ui's window colours (25: the Gambits window's 22 and three more scrollbar colours) and five for tables;
    -- Classic has no rounding and no frame border: the four shared metrics and the table cell padding
    check(#Xifo.window_colors(Theme.colors) == 25 and token.colors == 30 and token.vars == 5 and m.colors == 30 and m.vars == 5,
        'pushed ' .. token.colors .. ' colours and ' .. token.vars .. ' style values')
    Theme.pop(m.g, token)
    Theme.pop(m.g, token) -- a second pop of the same token does nothing
    check(m.balanced(), 'push and pop do not balance')

    -- a push that fails half-way: pop closes exactly what was pushed
    m = mock()
    m.failAt = 10
    token = Theme.push(m.g)
    check(token.colors == 9 and m.colors == 9, 'colours pushed before the failure: ' .. token.colors)
    Theme.pop(m.g, token)
    check(m.balanced(), 'a failed push leaves the stack unbalanced')

    -- an ImGui without one of the constants: nothing is pushed blind
    local keep = _G.ImGuiCol_TitleBgCollapsed
    _G.ImGuiCol_TitleBgCollapsed = nil
    m = mock()
    token = Theme.push(m.g)
    check(token.colors == 29, 'a missing constant was pushed: ' .. token.colors)
    Theme.pop(m.g, token)
    check(m.balanced(), 'balance with a missing constant')
    _G.ImGuiCol_TitleBgCollapsed = keep

    local c = Theme.colors
    check(c.gold[1] == 0.82 and c.gold[2] == 0.63 and c.gold[3] == 0.22 and c.window[1] == 0.105 and c.goGold[3] == 0.10 and c.bad[1] == 0.90,
        'the Classic values')
    local count = 0
    for _ in pairs(Theme.THEMES) do
        count = count + 1
    end

    check(count == 3 and Theme.THEMES.classic == Theme.colors and Theme.THEMES == Xifo.THEMES, 'the three themes are xifo_ui\'s own tables')
    check(Theme.times({ 0.9, 0.5, 0.1, 0.7 }, 1.25)[1] == 1.0 and Theme.times({ 0.9, 0.5, 0.1, 0.7 }, 1.25)[4] == 0.7, 'times()')
end

section('states of the window')
do
    -- logged out
    local c, m = client({ char = false, info = false }), mock()
    check(frame(c, m) and m.balanced(), 'logged out: draw')
    check(m.has('Log in to use your trove.') and #m.selectables == 0 and m.button('Refresh').enabled == false, 'logged out: content')

    -- visitor: the message, nothing else
    c, m = client({ avail = 'visitor', info = false }), mock()
    check(frame(c, m) and m.balanced(), 'visitor: draw')
    check(m.has('Your trove stays in your home world while you are visiting.'), 'visitor: the message')
    check(#m.selectables == 0 and m.button('Deposit') == nil and m.button('Withdraw') == nil and m.child == 0, 'visitor: lists or transfer buttons')

    -- switched off
    c, m = client({ avail = 'disabled', info = false }), mock()
    check(frame(c, m) and m.balanced() and m.has(P.message('disabled')) and #m.selectables == 0, 'disabled')

    -- loading
    c, m = client({ pageLoaded = false, info = false }), mock()
    check(frame(c, m) and m.balanced() and m.has('Loading...'), 'loading')

    -- empty trove, inventory listed
    c, m = client(), mock()
    check(frame(c, m) and m.balanced(), 'empty: draw')
    check(m.has('Nothing stored yet.') and m.has('2 / 1000 slots') and m.has('3 / 30') and #m.selectables == 3, 'empty: content (' .. #m.selectables .. ' rows)')
    check(m.has('Select an item on the left'), 'empty: the hint')

    -- rows, flags, page buttons
    local rows = { { id = 5, itemId = 4096, qty = 12 }, { id = 9, itemId = 16535, qty = 1, signed = true }, { id = 11, itemId = 60000, qty = 1, unknown = true },
                   { id = 12, itemId = 4097, qty = 2, corrupt = true } }
    c, m = client({ rows = rows, more = true }), mock()
    check(frame(c, m) and m.balanced() and #m.selectables == 7, 'rows: draw')
    check(m.button('>').enabled == true and m.button('<').enabled == false, 'rows: page buttons')
    local labels = {}
    for _, sel in ipairs(m.selectables) do
        labels[#labels + 1] = sel.label
    end

    local all = table.concat(labels, ' ; ')
    check(string.find(all, 'item16535 *', 1, true) and string.find(all, 'Unknown item 60000', 1, true), 'rows: labels: ' .. all)

    -- a full trove is pointed out in the header
    c, m = client({ info = { used = 1000, capacity = 1000, rev = 3, canTransfer = true, block = '', locked = '' } }), mock()
    check(frame(c, m) and m.has('1000 / 1000 slots'), 'full')

    -- locked: the warning, lists stay, transfer buttons disabled with the reason
    c = client({ rows = rows, info = { used = 4, capacity = 1000, rev = 3, canTransfer = false, block = '', locked = 'restored' },
                 sel = { side = 'trove', row = 5, itemId = 4096, count = 12, qty = 12, view = { qty = 12, stack = 12, policy = '' } } })
    c.blockedText = P.message('restored')
    m = mock()
    m.click = 'Withdraw'
    check(frame(c, m) and m.balanced(), 'locked: draw')
    check(m.has('nothing can be moved until the server owner has checked it') and #m.selectables == 7, 'locked: warning and lists')
    check(m.button('Withdraw').enabled == false and c.called('withdraw') == nil, 'locked: a withdrawal was possible')
    for _, b in ipairs(m.buttons) do
        check(not string.find(string.lower(b.label), 'unlock', 1, true) and not string.find(string.lower(b.label), 'repair', 1, true), 'a self-service button: ' .. b.label)
    end

    -- the status line
    c, m = client({ status = { text = 'Stored 5 x item4098.', level = 'ok' } }), mock()
    check(frame(c, m) and m.has('Stored 5 x item4098.'), 'status text')
    c, m = client(), mock()
    c.isBusy = true
    check(frame(c, m) and m.has('Talking to the server...') and m.button('Refresh').enabled == false, 'busy')
end

section('selecting, quantity, deposit and withdraw buttons')
do
    -- a click on an inventory row selects that slot
    local c, m = client(), mock()
    m.click = 'item4096'
    frame(c, m)
    check(c.called('select_inventory') and c.called('select_inventory').arg == 4, 'click on an inventory row')

    local rows = { { id = 5, itemId = 4097, qty = 12 } }
    c, m = client({ rows = rows }), mock()
    m.click = 'item4097'
    frame(c, m)
    check(c.called('select_row') and c.called('select_row').arg == rows[1], 'click on a trove row')

    -- an inventory stack selected and checked: Deposit enabled, a click deposits
    local view = { slot = 1, itemId = 4098, qty = 12, stack = 12, policy = '', canSplit = true, fp = '0123456789abcdef', extra = string.rep('00', 24), signature = '' }
    local sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5, view = view }
    c, m = client({ sel = sel }), mock()
    m.click = 'Deposit'
    check(frame(c, m) and m.balanced(), 'deposit: draw')
    check(m.button('Deposit').enabled and c.called('deposit') ~= nil and m.has('Stack code: 01234567'), 'deposit: click')
    local selected = 0
    for _, s in ipairs(m.selectables) do
        selected = selected + (s.selected and 1 or 0)
    end

    check(selected == 1, 'exactly one selected row: ' .. selected)

    -- quantity controls
    c, m = client({ sel = sel }), mock()
    m.click = '+'
    frame(c, m)
    check(c.called('set_quantity') and c.called('set_quantity').arg == 6, 'the + button')
    c, m = client({ sel = sel }), mock()
    m.click = 'All'
    frame(c, m)
    check(c.called('set_quantity').arg == 12, 'the All button')
    c, m = client({ sel = sel }), mock()
    m.typeQty = 9
    frame(c, m)
    check(c.called('set_quantity').arg == 9, 'typing a quantity')
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 1, view = view } }), mock()
    m.click = '-'
    frame(c, m)
    check(m.button('-').enabled == false and c.called('set_quantity') == nil, 'the - button at 1')

    -- an item that cannot be split: quantity fixed to the whole stack
    local whole = { slot = 1, itemId = 4098, qty = 12, stack = 12, policy = '', canSplit = false, fp = '0123456789abcdef' }
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5, view = whole } }), mock()
    frame(c, m)
    check(c.called('set_quantity').arg == 12 and m.button('+') == nil, 'an unsplittable stack')

    -- review 4: a stack that only goes whole shows the quantity a deposit moves, never "1" for a stack of more
    local function exact(mm, text)
        for _, shown in ipairs(mm.texts) do
            if shown == text then
                return true
            end
        end

        return false
    end

    local function quantities(mm)
        local out = {}
        for _, shown in ipairs(mm.texts) do
            if string.sub(shown, 1, 9) == 'Quantity:' then
                out[#out + 1] = shown
            end
        end

        return table.concat(out, ' ; ')
    end

    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 12, view = whole } }), mock()
    m.click = 'Deposit'
    frame(c, m)
    check(exact(m, 'Quantity: 12 (the whole stack)') and not exact(m, 'Quantity: 1'), 'whole stack of 12 shows: ' .. quantities(m))
    check(c.called('deposit') ~= nil and c.called('set_quantity') == nil and m.button('-') == nil and m.button('All') == nil, 'whole stack: controls')
    -- (still at a partial quantity from before the server said it cannot be split: shown and set to the whole stack)
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 1, view = whole } }), mock()
    frame(c, m)
    check(exact(m, 'Quantity: 12 (the whole stack)') and c.called('set_quantity').arg == 12, 'whole stack, quantity still 1: ' .. quantities(m))
    local single = { slot = 2, itemId = 16535, qty = 1, stack = 1, policy = '', canSplit = false, fp = '0123456789abcdef' }
    c, m = client({ sel = { side = 'inv', slot = 2, id = 16535, count = 1, qty = 1, view = single } }), mock()
    frame(c, m)
    check(exact(m, 'Quantity: 1'), 'a single item shows: ' .. quantities(m))
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 5, qty = 5 } }), mock() -- the server has not described it yet
    c.depositVerdict = { 'wait', 'Asking the server about this item...' }
    frame(c, m)
    check(exact(m, 'Quantity: 5 (the whole stack)') and m.button('Deposit').enabled == false, 'before the server\'s description: ' .. quantities(m))
    -- a stack that can be split still shows its own controls and the chosen quantity
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5, view = view } }), mock()
    frame(c, m)
    check(exact(m, 'Quantity:') and exact(m, 'of 12') and m.button('+') ~= nil and not exact(m, 'Quantity: 12 (the whole stack)'), 'a splittable stack: ' .. quantities(m))

    -- not allowed: the button is disabled, a click does nothing, the reason is shown
    for _, case in ipairs({
        { name = 'combat', blocked = P.message('combat'), verdict = { 'ok' }, reason = P.message('combat') },
        { name = 'unsupported', verdict = { 'refused', P.message('script') }, reason = P.message('script') },
        { name = 'stale', verdict = { 'stale', P.message('stale') }, reason = P.message('stale') },
        { name = 'mismatch', verdict = { 'mismatch', 'The game and the server show different details' }, reason = 'different details' },
        { name = 'waiting', verdict = { 'wait', 'Asking the server about this item...' }, reason = 'Asking the server' },
    }) do
        c, m = client({ sel = sel }), mock()
        c.blockedText, c.depositVerdict = case.blocked, case.verdict
        m.click = 'Deposit'
        check(frame(c, m) and m.balanced(), case.name .. ': draw')
        check(m.button('Deposit').enabled == false and c.called('deposit') == nil, case.name .. ': a deposit was possible')
        check(m.has(case.reason), case.name .. ': the reason is not shown')
    end

    -- (responsiveness) the buttons do not wait for the server:
    --   'ok' without a description of the stack (a plain stack, moved directly): usable, and a part can be chosen
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 12 } }), mock()
    c.can_split = function() return true end
    m.click = 'Deposit'
    check(frame(c, m) and m.balanced() and m.button('Deposit').enabled == true and c.called('deposit') ~= nil, 'a plain stack: the button is usable at once')
    check(exact(m, 'Quantity:') and exact(m, 'of 12') and m.button('+') ~= nil, 'a plain stack: a part can be chosen before any answer: ' .. quantities(m))
    check(not m.has('Asking the server'), 'a plain stack: nothing is being asked')
    --   'ahead' (the server is being asked): usable - the press is remembered; no reason line stands in the way
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 12 } }), mock()
    c.depositVerdict = { 'ahead', 'Asking the server about this item...' }
    m.click = 'Deposit'
    check(frame(c, m) and m.button('Deposit').enabled == true and c.called('deposit') ~= nil, 'being asked: the button is usable')
    check(exact(m, 'Quantity: 12 (the whole stack)'), 'being asked: the whole stack until the server says a part may go')
    --   'armed' (a press waits for the answer): the button rests, the window says what it waits for
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 12 } }), mock()
    c.depositVerdict = { 'armed', 'Storing it as soon as the server has checked this item...' }
    m.click = 'Deposit'
    check(frame(c, m) and m.button('Deposit').enabled == false and c.called('deposit') == nil, 'a press waits: no second press')
    check(m.has('as soon as the server has checked'), 'a press waits: said so')
    --   the same for a withdrawal
    local stored = { side = 'trove', row = 7, itemId = 4096, count = 12, qty = 12 }
    c, m = client({ sel = stored }), mock()
    m.click = 'Withdraw'
    check(frame(c, m) and m.button('Withdraw').enabled == true and c.called('withdraw') ~= nil and exact(m, 'of 12'), 'a plain row: usable at once')
    c, m = client({ sel = stored }), mock()
    c.withdrawVerdict = { 'ahead', 'Asking the server about this item...' }
    m.click = 'Withdraw'
    check(frame(c, m) and m.button('Withdraw').enabled == true and c.called('withdraw') ~= nil, 'a row being asked about: usable')
    c, m = client({ sel = stored }), mock()
    c.withdrawVerdict = { 'armed', 'Withdrawing it as soon as the server has checked this item...' }
    m.click = 'Withdraw'
    check(frame(c, m) and m.button('Withdraw').enabled == false and c.called('withdraw') == nil and m.has('as soon as the server has checked'),
        'a withdrawal that waits: no second press, said so')
    --   and a reason why nothing can be moved at all still closes the button, whatever the verdict
    c, m = client({ sel = stored }), mock()
    c.blockedText, c.withdrawVerdict = P.message('combat'), { 'ahead', 'Asking the server about this item...' }
    m.click = 'Withdraw'
    check(frame(c, m) and m.button('Withdraw').enabled == false and c.called('withdraw') == nil and m.has(P.message('combat')), 'in combat: closed')

    -- (Merge Stacks) the button in the trove's heading, the question below the lists, the running merge
    do
        local rows = { { id = 5, itemId = 4096, qty = 5 }, { id = 6, itemId = 4096, qty = 6 } }
        local function merging(verdict, text, est, state)
            local st = { rows = rows, cat = { on = true, loaded = true, loading = false, rows = rows, got = #rows } }
            for k, v in pairs(state or {}) do
                st[k] = v
            end

            local mc = client(st)
            mc.check_merge = function() return verdict, text, est end
            return mc, mock()
        end

        local est = { stacks = 2, into = 1, freed = 1, items = 1 }
        -- something to join: the button is there and usable; a press asks the client to open the question
        local mc, mm = merging('ok', nil, est)
        mm.click = 'Merge stacks'
        check(frame(mc, mm, {}) and mm.balanced() and mm.button('Merge stacks') ~= nil and mm.button('Merge stacks').enabled == true and mc.called('merge') ~= nil,
            'merge: the button is usable')
        check(mc.called('confirm_merge') == nil, 'merge: the button alone confirms nothing')
        -- nothing to join, or the trove not read yet: the button rests
        for _, case in ipairs({ { 'none', 'No stored stacks can be joined into fewer.' }, { 'wait', 'The trove has to be read completely before stacks can be merged.' },
                                { 'ask', nil } }) do
            mc, mm = merging(case[1], case[2], est)
            mm.click = 'Merge stacks'
            check(frame(mc, mm, {}) and mm.button('Merge stacks') ~= nil and mm.button('Merge stacks').enabled == false and mc.called('merge') == nil,
                'merge: the button rests (' .. case[1] .. ')')
        end

        -- a server that cannot merge: no button at all
        mc, mm = merging('off', 'This server cannot merge stacks.', nil)
        check(frame(mc, mm, {}) and mm.balanced() and mm.button('Merge stacks') == nil, 'merge: not offered by a server that cannot')
        -- transfers are not allowed right now: the button rests
        mc, mm = merging('ok', nil, est)
        mc.blockedText = P.message('combat')
        mm.click = 'Merge stacks'
        check(frame(mc, mm, {}) and mm.button('Merge stacks').enabled == false and mc.called('merge') == nil, 'merge: closed while transfers are')

        -- the question: the estimate, said to be one; Merge and Cancel
        mc, mm = merging('ask', nil, est, { mergeAsk = { estimate = { stacks = 14, into = 9, freed = 5, items = 3 } } })
        mm.click = 'Merge##xt-merge-yes'
        check(frame(mc, mm, {}) and mm.balanced() and mc.called('confirm_merge') ~= nil and mc.called('cancel_merge') == nil, 'merge: the yes')
        check(mm.has('Merge stacks?') and mm.has('About 14 stacks would become 9, freeing about 5 slots.'), 'merge: the question names the estimate')
        check(mm.has('An estimate') and mm.has('The server joins what its own rules allow'), 'merge: said to be an estimate, the server decides')
        mc, mm = merging('ask', nil, est, { mergeAsk = { estimate = { stacks = 2, into = 1, freed = 1, items = 1 } } })
        mm.click = 'Cancel##xt-merge-no'
        check(frame(mc, mm, {}) and mc.called('cancel_merge') ~= nil and mc.called('confirm_merge') == nil and mm.has('freeing about 1 slot.'), 'merge: the no')
        -- ...and while transfers are closed, the yes rests too
        mc, mm = merging('ask', nil, est, { mergeAsk = { estimate = est } })
        mc.blockedText = P.message('combat')
        mm.click = 'Merge##xt-merge-yes'
        check(frame(mc, mm, {}) and mc.called('confirm_merge') == nil, 'merge: no yes while transfers are closed')

        -- a merge that runs or is uncertain: shown as what it is, with the transfers' own recovery buttons
        mc, mm = merging('ok', nil, est, { pending = { op = 'merge', qty = 0, itemId = 0, state = 'sent' } })
        check(frame(mc, mm, {}) and mm.balanced() and mm.has('Merging stacks') and not mm.has('Withdrawing'), 'merge: running')
        mc, mm = merging('ok', nil, est, { pending = { op = 'merge', qty = 0, itemId = 0, state = 'absent' } })
        mm.click = 'Send again'
        check(frame(mc, mm, {}) and mc.called('retry_pending') ~= nil and mm.button('Cancel transfer') ~= nil, 'merge: never reached the server')
        mc, mm = merging('ok', nil, est, { pending = { op = 'merge', qty = 0, itemId = 0, state = 'unresolved' } })
        check(frame(mc, mm, {}) and mm.button('Check now') ~= nil, 'merge: uncertain')

        -- the same in every theme, with ImGui's stacks balanced (the theme in use is put back afterwards)
        local themeBefore = Theme.name
        for _, name in ipairs({ 'classic', 'squad', 'crimson' }) do
            Theme.set(name)
            mc, mm = merging('ask', nil, est, { mergeAsk = { estimate = est } })
            check(frame(mc, mm, {}) and mm.balanced() and mm.button('Merge stacks') ~= nil, 'merge: drawn in ' .. name)
        end

        Theme.set(themeBefore)
    end

    -- the confirmation step
    c, m = client({ sel = sel }), mock()
    c.S.confirm = { sel = sel }
    c.depositVerdict = { 'confirm', 'Check the item details below, then confirm.' }
    m.click = 'Confirm deposit'
    check(frame(c, m) and m.balanced() and c.called('confirm_deposit') ~= nil and m.button('Deposit') == nil, 'confirm')
    check(m.has('This is how the server describes the stack'), 'confirm: the explanation')
    c, m = client({ sel = sel }), mock()
    c.S.confirm = { sel = sel }
    m.click = 'Cancel'
    frame(c, m)
    check(c.called('cancel_confirm') ~= nil and c.called('confirm_deposit') == nil, 'confirm: cancel')

    -- instance details: signature, charges, own data
    local ring = { side = 'trove', row = 9, itemId = 10775, count = 1, qty = 1,
                   view = { qty = 1, stack = 1, policy = '', signature = 'Tester', extra = '0002' .. string.rep('00', 22), fp = 'aabbccddeeff0011' } }
    c, m = client({ rows = { { id = 9, itemId = 10775, qty = 1 } }, sel = ring }), mock()
    m.click = 'Withdraw'
    check(frame(c, m) and m.balanced(), 'withdraw: draw')
    check(m.has('Signed: Tester') and m.has('Charges: 2 / 3') and m.has('Quantity: 1'), 'instance details: ' .. table.concat(m.texts, ' ; '))
    check(c.called('withdraw') ~= nil, 'withdraw: click')
    local sword = { side = 'trove', row = 9, itemId = 16535, count = 1, qty = 1, view = { qty = 1, stack = 1, policy = '', extra = '02' .. string.rep('00', 23) } }
    c, m = client({ sel = sword }), mock()
    frame(c, m)
    check(m.has('Has its own data'), 'augmented item')

    -- a damaged row: Withdraw disabled, the reason shown
    c, m = client({ sel = { side = 'trove', row = 12, itemId = 4097, count = 2, qty = 2, view = { qty = 2, corrupt = true, policy = '' } } }), mock()
    c.withdrawVerdict = { 'refused', P.message('corrupt') }
    m.click = 'Withdraw'
    frame(c, m)
    check(m.button('Withdraw').enabled == false and c.called('withdraw') == nil and m.has(P.message('corrupt')), 'damaged row')

    -- header and page buttons
    c, m = client({ rows = rows, more = true }), mock()
    m.click = '>'
    frame(c, m)
    check(c.called('page_next') ~= nil, 'next page')
    c, m = client({ rows = rows }), mock()
    c.page = 2
    m.click = '<'
    frame(c, m)
    check(c.called('page_prev') ~= nil and m.has('Page 2'), 'previous page')
    c, m = client(), mock()
    m.click = 'Refresh'
    frame(c, m)
    check(c.called('refresh') ~= nil, 'refresh')
end

section('a transfer whose outcome is not known')
do
    local sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5 }
    for _, case in ipairs({
        { state = 'sent', text = 'Waiting for the server...', buttons = {} },
        { state = 'unresolved', text = 'No other transfer can start', buttons = { 'Check now' } },
        { state = 'conflict', text = 'No other transfer can start', buttons = { 'Check now' } },
        { state = 'absent', text = 'Storing 5 x item4098', buttons = { 'Send again', 'Cancel transfer' } },
    }) do
        local c, m = client({ sel = sel, pending = { op = 'put', qty = 5, itemId = 4098, state = case.state, reqid = 'x1' } }), mock()
        check(frame(c, m) and m.balanced(), case.state .. ': draw')
        check(m.has(case.text) and m.has('Storing 5 x item4098'), case.state .. ': text')
        check(m.button('Deposit') == nil and m.button('Withdraw') == nil, case.state .. ': a transfer button is shown')
        for _, label in ipairs(case.buttons) do
            check(m.button(label) ~= nil, case.state .. ': no "' .. label .. '" button')
        end

        if case.state ~= 'absent' then
            check(m.button('Send again') == nil and m.button('Cancel transfer') == nil, case.state .. ': retry or cancel offered')
        end
    end

    local c, m = client({ pending = { op = 'take', qty = 2, itemId = 4096, state = 'absent', reqid = 'x1' } }), mock()
    m.click = 'Send again'
    frame(c, m)
    check(c.called('retry_pending') ~= nil and c.called('cancel_pending') == nil and m.has('Withdrawing 2 x item4096'), 'send again')
    c, m = client({ pending = { op = 'take', qty = 2, itemId = 4096, state = 'absent', reqid = 'x1' } }), mock()
    m.click = 'Cancel transfer'
    frame(c, m)
    check(c.called('cancel_pending') ~= nil and c.called('retry_pending') == nil, 'cancel')
    c, m = client({ pending = { op = 'take', qty = 2, itemId = 4096, state = 'unresolved', reqid = 'x1' } }), mock()
    m.click = 'Check now'
    frame(c, m)
    check(c.called('check_pending') ~= nil, 'check now')
end

section('a failure anywhere in a frame leaves ImGui\'s stacks balanced')
do
    local rows = { { id = 5, itemId = 4096, qty = 12 }, { id = 9, itemId = 16535, qty = 1, signed = true } }
    local view = { slot = 1, itemId = 4098, qty = 12, stack = 12, policy = '', canSplit = true, fp = '0123456789abcdef', extra = string.rep('00', 24), signature = '' }
    local function state()
        return client({ rows = rows, more = true, sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5, view = view },
                        status = { text = 'x', level = 'warn' } })
    end

    local m = mock()
    check(frame(state(), m), 'fixture: the frame draws')
    local total = m.calls
    check(total > 100, 'fixture: calls in a frame: ' .. total)
    local unbalanced, survived = 0, 0
    for at = 1, total do
        m = mock()
        m.failAt = at
        local ok = frame(state(), m)
        survived = survived + (ok and 1 or 0)
        if not m.balanced() then
            unbalanced = unbalanced + 1
            if unbalanced <= 3 then
                print(string.format('  unbalanced after a failure at call %d: colors %d vars %d child %d table %d disabled %d', at, m.colors, m.vars,
                    m.child, m.table, m.disabled))
            end
        end
    end

    check(unbalanced == 0, unbalanced .. ' of ' .. total .. ' failure points leave a stack unbalanced')
    check(survived <= 40, 'most failures were swallowed silently: ' .. survived)

    -- tables that do not open, an inventory that fails, item names that fail
    m = mock()
    m.noTables = true
    check(frame(state(), m) and m.balanced() and #m.selectables == 0, 'tables that do not open')
    m = mock()
    UI.init({ imgui = m.g, theme = Theme, client = state(), protocol = P, view = View, xifo = Xifo,
              inventory = { max = function() error('no inventory') end, get = function() error('no inventory') end },
              item_name = function() error('no names') end, item = function() error('no items') end,
              icon = function() error('no pictures') end })
    local token = Theme.push(m.g)
    local ok, err = pcall(UI.draw)
    Theme.pop(m.g, token)
    check(ok and m.balanced() and #m.selectables == 2 and string.sub(m.selectables[1].label, 1, 9) == 'Item 4096', 'game data that fails: ' .. tostring(err))
end

section('(1.1) the three themes are the Squads menu\'s and Gambits\' own')
do
    -- the same tables as xifo_ui's, value for value; nothing of XITrove's own
    for _, name in ipairs({ 'classic', 'squad', 'crimson' }) do
        check(Theme.set(name) == name and Theme.colors == Xifo.THEMES[name] and Theme.name == name, name .. ': the palette is xifo_ui\'s table')
        local m = mock()
        local token = Theme.push(m.g)
        local rounded = Xifo.THEMES[name].rounding ~= nil
        check(token.colors == 30 and token.vars == (rounded and 10 or 5), name .. ': ' .. token.colors .. ' colours, ' .. token.vars .. ' style values')
        Theme.pop(m.g, token)
        check(m.balanced(), name .. ': balance')
        local c, mm = client({ rows = { { id = 5, itemId = 4096, qty = 12 } } }), mock()
        check(frame(c, mm) and mm.balanced() and #mm.rows() == 4, name .. ': the window draws')
    end

    check(Theme.set('nonsense') == 'crimson' and Theme.set(nil) == 'crimson' and Xifo.DEFAULT == 'crimson', 'anything else: the default, Crimson')
    -- XITrove's xifo_ui.lua is the same text as the Squads menu's and Gambits' (each add-on loads its own copy)
    local function slurp(path)
        local f = io.open(path, 'rb')
        if not f then
            return nil
        end

        local text = f:read('*a')
        f:close()
        return (text:gsub('\r\n', '\n'))
    end

    local mine = slurp(ADDON .. '/xifo_ui.lua')
    for _, other in ipairs({ 'Gambits', 'servermenu' }) do
        local theirs = slurp(ADDON .. '/../' .. other .. '/xifo_ui.lua')
        check(theirs == nil or theirs == mine, 'xifo_ui.lua differs from the copy in addons-src/' .. other)
    end

    check(mine ~= nil and slurp(ADDON .. '/../Gambits/xifo_ui.lua') ~= nil, 'the copies are there to compare')
    local cr = Xifo.THEMES.crimson
    check(Theme.colors.goGold == cr.goGold and Theme.colors.title == cr.title and Theme.states == Xifo.states(cr), 'Crimson: its own title bar and row states')
    -- the picker: the three names, the one in use shown, a pick is handed on (the shell writes the shared choice)
    Theme.set('crimson')
    local picked
    local c, m = client(), mock()
    m.open, m.click = '##xt-theme', 'Squad'
    check(frame(c, m, nil, { themed = function(name) picked = name end }) and m.balanced(), 'picker: draw')
    local shown = {}
    for _, sel in ipairs(m.selectables) do
        if sel.inCombo then
            shown[#shown + 1] = sel.label:match('^[^#]+') .. (sel.selected and '*' or '')
        end
    end

    check(table.concat(shown, ',') == 'Classic,Squad,Crimson*' and picked == 'squad', 'picker: ' .. table.concat(shown, ',') .. ' -> ' .. tostring(picked))
    c, m = client(), mock()
    check(frame(c, m) and #m.combos == 4, 'without a theme handler there is no theme picker: ' .. #m.combos .. ' drop-downs') -- (2 lists x category, order)
    Theme.set('classic')
end

section('(1.1) item pictures')
do
    local asked = {}
    local function icon(id)
        asked[#asked + 1] = id
        return id ~= 4096 and ('tex' .. id) or nil -- (4096 has no picture)
    end

    local rows = { { id = 5, itemId = 4096, qty = 12 }, { id = 9, itemId = 16535, qty = 1 } }
    local c, m = client({ rows = rows }), mock()
    check(frame(c, m, nil, { icon = icon }) and m.balanced(), 'draw')
    -- 3 inventory rows + 2 trove rows: a picture where there is one, an empty square of the same size where there is none
    check(#m.images == 3 and m.dummies == 2 and #asked == 5, string.format('%d pictures, %d empty squares, %d asked', #m.images, m.dummies, #asked))
    -- the selected item has its picture in the details too
    c, m = client({ rows = rows, sel = { side = 'trove', row = 9, itemId = 16535, count = 1, qty = 1, view = { qty = 1, stack = 1, policy = '' } } }), mock()
    frame(c, m, nil, { icon = icon })
    check(#m.images == 4, 'details: ' .. #m.images)
    -- no picture source at all, or one that fails: the same rows, no picture, nothing breaks
    c, m = client({ rows = rows }), mock()
    check(frame(c, m) and m.balanced() and #m.images == 0 and m.dummies == 5 and #m.rows() == 5, 'no picture source')
    c, m = client({ rows = rows }), mock()
    check(frame(c, m, nil, { icon = function() error('boom') end }) and m.balanced() and #m.images == 0 and #m.rows() == 5, 'a picture source that fails')

    -- icons.lua: made once, a few per frame, a failure tried again only after ten seconds
    local made, clock = 0, 1000
    local ffi = { new = function() return { [0] = 'raw' } end, cast = function(kind, v) return kind == 'uint32_t' and 4242 or v end,
                  C = { D3DFMT_A8R8G8B8 = 21, D3DPOOL_MANAGED = 1, D3DX_DEFAULT = -1,
                        D3DXCreateTextureFromFileInMemoryEx = function(device, bitmap) made = made + 1 return bitmap == 'bad' and 1 or 0 end } }
    local d3d8 = { gc_safe_release = function(v) return v end }
    local res = { [1] = { Bitmap = 'x', ImageSize = 10 }, [2] = { Bitmap = 'bad', ImageSize = 10 }, [3] = { ImageSize = 0 } }
    local icons = Icons.new({ item = function(id) return res[id] or { Bitmap = 'x', ImageSize = 10 } end, ffi = ffi, d3d8 = d3d8,
                              device = function() return 'device' end, time = function() return clock end })
    check(icons.get(1) == 4242 and icons.get(1) == 4242 and made == 1, 'made once, then kept: ' .. made)
    check(icons.get(2) == nil and icons.get(2) == nil and made == 2, 'a failure is not tried again at once: ' .. made)
    check(icons.get(3) == nil and made == 2, 'an item without a picture')
    clock = clock + 11
    icons.frame()
    icons.get(2)
    check(made == 3, 'tried again after ten seconds')
    icons.frame()
    local got = 0
    for id = 100, 140 do
        got = got + (icons.get(id) and 1 or 0)
    end

    check(got == Icons.PER_FRAME, 'only a few new pictures in one frame: ' .. got)
    icons.frame()
    check(icons.get(100) ~= nil and icons.get(120) ~= nil, 'the next frame makes more')
    check(Icons.new({}).get(1) == nil and Icons.new({ item = function() return res[1] end }).get(1) == nil, 'no ffi / d3d8: no pictures, no error')
    local broken = Icons.new({ item = function() error('no resources') end, ffi = ffi, d3d8 = d3d8, device = function() return 'device' end })
    check(broken.get(1) == nil, 'a resource manager that fails')
end

section('(1.1) search, category and order of both lists')
do
    local inv = { [1] = { id = 4098, count = 12, flags = 0 }, [2] = { id = 16535, count = 1, flags = 0 }, [3] = { id = 4381, count = 5, flags = 0 },
                  [4] = { id = 4096, count = 3, flags = 0 } }
    local rows = { { id = 5, itemId = 4096, qty = 12 }, { id = 9, itemId = 16535, qty = 1 }, { id = 11, itemId = 4381, qty = 4 } }
    local function labels(m)
        local out = {}
        for _, sel in ipairs(m.rows()) do
            out[#out + 1] = (sel.label:match('^[^#]+'))
        end

        return table.concat(out, ',')
    end

    local c, m = client({ rows = rows }), mock()
    check(frame(c, m, inv) and labels(m) == 'item4098,item16535,item4381,item4096,item4096,item16535,item4381', 'as stored: ' .. labels(m))
    check(#m.inputs == 2 and #m.combos == 4, 'a search field, a category and an order for each list')

    -- typing into the inventory's search field narrows the inventory only
    c, m = client({ rows = rows }), mock()
    m.type = { ['##xt-find-inv'] = '4381' }
    check(frame(c, m, inv) and labels(m) == 'item4381,item4096,item16535,item4381', 'search the inventory: ' .. labels(m))
    -- ...and stays typed on the next frame; the x button clears it. The count of what is shown stands with the heading
    -- (drawn before the controls), so it is there from the frame after the one the text was typed in.
    m = mock()
    check(frame(c, m, inv, { keep = true }) and labels(m) == 'item4381,item4096,item16535,item4381' and m.has('1 shown'), 'the search text stays')
    m = mock()
    m.click = 'x##xt-clear-inv'
    frame(c, m, inv, { keep = true })
    m = mock()
    check(frame(c, m, inv, { keep = true }) and #m.rows() == 7, 'cleared')
    check(m.button('x##xt-clear-inv').enabled == false, 'nothing to clear: the button is inert')

    -- an ImGui whose hinted field fails: the plain field is used, from then on without trying again
    c, m = client({ rows = rows }), mock()
    m.noHint = true
    m.type = { ['##xt-find-inv'] = '4381' }
    check(frame(c, m, inv) and m.balanced() and m.plainInputs == 2 and labels(m) == 'item4381,item4096,item16535,item4381', 'the plain search field: ' .. labels(m))
    check(UI.lists.noHint == true, 'remembered')

    -- the trove's search
    c, m = client({ rows = rows }), mock()
    m.type = { ['##xt-find-trove'] = 'item1' }
    check(frame(c, m, inv) and labels(m) == 'item4098,item16535,item4381,item4096,item16535', 'search the trove: ' .. labels(m))
    c, m = client({ rows = rows }), mock()
    m.type = { ['##xt-find-trove'] = 'nothing like it' }
    check(frame(c, m, inv) and m.has('No stored item matches.') and #m.rows() == 4, 'no match')

    -- categories and orders come from the kept choices
    local prefs = { inv_cat = 'crystal', trove_sort = 'qty' }
    c, m = client({ rows = rows }), mock()
    check(frame(c, m, inv, { prefs = prefs }) and labels(m) == 'item4098,item4096,item4096,item4381,item16535', 'crystals only; trove by quantity: ' .. labels(m))
    -- picking in a drop-down changes the kept choice
    prefs = {}
    c, m = client({ rows = rows }), mock()
    m.open, m.click = '##xt-cat-trove', 'Weapons'
    frame(c, m, inv, { prefs = prefs })
    check(prefs.trove_cat == 'weapon' and prefs.inv_cat == nil, 'picked a category: ' .. tostring(prefs.trove_cat))
    c, m = client({ rows = rows }), mock()
    check(frame(c, m, inv, { prefs = prefs }) and labels(m) == 'item4098,item16535,item4381,item4096,item16535', 'the trove shows weapons: ' .. labels(m))
    c, m = client({ rows = rows }), mock()
    m.open, m.click = '##xt-sort-inv', 'Name Z-A'
    frame(c, m, inv, { prefs = prefs })
    check(prefs.inv_sort == 'name_desc', 'picked an order')
    c, m = client({ rows = rows }), mock()
    check(frame(c, m, inv, { prefs = prefs }) and string.sub(labels(m), 1, 37) == 'item4381,item4098,item4096,item16535,', 'inventory Z-A: ' .. labels(m))
    -- every category and order the view has is offered
    c, m = client({ rows = rows }), mock()
    m.open = '##xt-cat-inv'
    frame(c, m, inv)
    local offered = 0
    for _, sel in ipairs(m.selectables) do
        offered = offered + (sel.inCombo and 1 or 0)
    end

    check(offered == #View.CATEGORIES, 'categories offered: ' .. offered)
end

section('(1.1b) categories with item resources as the game gives them (userdata, real types and flags)')
do
    -- What the playtest of 0.2.0 found: the trove held Fire, Ice, Earth and Wind Crystals, "Crystals" showed
    -- "No stored item matches." The game's resources are userdata; the window only took Lua tables for resources,
    -- so every item was "Other". Here the window gets the real types and flags (real_items.lua) as userdata.
    local REAL = dofile(here .. '/real_items.lua')
    if type(newproxy) == 'function' then
        local function game_item(id)
            local fields = REAL.items[id]
            if fields == nil then
                return nil
            end

            local u = newproxy(true)
            getmetatable(u).__index = function(_, k) return fields[k] end
            return u
        end

        -- the trove of the playtest, and one item of every other category
        local rows = { { id = 1, itemId = 4096, qty = 12 }, { id = 2, itemId = 4097, qty = 12 }, { id = 3, itemId = 4099, qty = 5 },
                       { id = 4, itemId = 4098, qty = 12 }, { id = 5, itemId = 640, qty = 12 }, { id = 6, itemId = 4148, qty = 12 },
                       { id = 7, itemId = 4609, qty = 1 }, { id = 8, itemId = 16535, qty = 1 }, { id = 9, itemId = 12440, qty = 1 },
                       { id = 10, itemId = 21, qty = 1 }, { id = 11, itemId = 513, qty = 1 } }
        local inv = { [1] = { id = 4096, count = 12, flags = 0 }, [2] = { id = 16465, count = 1, flags = 0 }, [3] = { id = 4376, count = 12, flags = 0 } }
        local function shown(prefs)
            local c, m = client({ rows = rows }), mock()
            local ok = frame(c, m, inv, { prefs = prefs, item = game_item })
            local out = {}
            for _, sel in ipairs(m.rows()) do
                out[#out + 1] = (sel.label:match('^item(%d+)'))
            end

            return ok and table.concat(out, ','), m
        end

        local got, m = shown({ trove_cat = 'crystal', inv_cat = 'crystal' })
        check(got == '4096,4096,4097,4099,4098' and not m.has('No stored item matches.'), 'Crystals shows the four crystals of the trove (and the one carried): ' .. tostring(got))
        local EXPECT = { weapon = '16465,16535', armor = '12440', usable = '4376,4148', scroll = '4609', material = '640', furnishing = '21', other = '513' }
        for cat, want in pairs(EXPECT) do
            got = shown({ trove_cat = cat, inv_cat = cat })
            check(got == want, cat .. ': ' .. tostring(got))
        end

        -- in order of category, the crystals stand together (not everything as "Other" in name order)
        got = shown({ trove_sort = 'category', inv_cat = 'armor' })
        check(got == '16535,12440,4148,4609,4096,4097,4098,4099,640,21,513', 'by category: ' .. tostring(got))
    else
        print('   (this Lua cannot make userdata: these checks run under LuaJIT, the Lua of the game)')
    end
end

section('(1.1b) the lists\' controls: sizes and rows at different window widths and text sizes')
do
    local rows = { { id = 5, itemId = 4096, qty = 12 } }
    local function longest(options)
        local n = 0
        for _, o in ipairs(options) do
            n = math.max(n, #o.label)
        end

        return n
    end

    -- one frame in a window `w` wide whose text is `charW` wide per character and `lineH` high
    local function layout(w, charW, lineH, setup)
        local c, m = client({ rows = rows }), mock()
        m.avail, m.charW, m.lineH = { w, 420 }, charW, lineH
        if setup then
            setup(m)
        end

        local ok = frame(c, m)
        return ok and m.balanced(), m
    end

    for _, case in ipairs({ { 700, 7, 14, 'the smallest window' }, { 860, 7, 14, 'the default window' }, { 1100, 7, 14, 'a wide window' },
                            { 1600, 7, 14, 'a very wide window' }, { 860, 9, 18, 'the default window, larger text' },
                            { 1100, 11, 22, 'a wide window, large text' }, { 700, 11, 22, 'the smallest window, large text' },
                            { 1600, 14, 28, 'a very wide window, very large text' } }) do
        local w, charW, lineH, what = case[1], case[2], case[3], case[4]
        local ok, m = layout(w, charW, lineH)
        check(ok, what .. ': draws')
        local panel = math.floor((w - 6) / 2) - 16 -- (the inventory's panel: half the window less its frame)
        for _, side in ipairs({ 'inv', 'trove' }) do
            local catW, sortW = m.widths['##xt-cat-' .. side], m.widths['##xt-sort-' .. side]
            local searchW = m.widths['##xt-find-' .. side]
            local needCat = longest(View.CATEGORIES) * charW + lineH -- (the longest entry and the arrow's square)
            local needSort = longest(View.SORTS) * charW + lineH
            local twoRows = m.sameLine['##xt-cat-' .. side] == false
            check(catW ~= nil and sortW ~= nil and searchW ~= nil, what .. ' ' .. side .. ': every control has a width')
            -- no entry is cut off or pushed against the arrow, as long as the panel can hold the two drop-downs at all
            if 2 * 6 + needCat + needSort + 40 <= panel then
                check(catW >= needCat + 12 and sortW >= needSort + 12,
                    string.format('%s %s: the drop-downs show their longest entry (%d >= %d, %d >= %d)', what, side, catW, needCat + 12, sortW, needSort + 12))
            end

            check(searchW >= 60, what .. ' ' .. side .. ': a search field one can type in: ' .. tostring(searchW))
            check(m.sameLine['##xt-sort-' .. side] == true, what .. ' ' .. side .. ': the order stands beside the category')
            if twoRows then
                -- the search has its own row; the two drop-downs share the next one and do not run out of the panel
                check(searchW >= panel - 40 and catW + sortW + 6 <= panel + 1,
                    string.format('%s %s: two rows inside the panel (%d + %d in %d)', what, side, catW, sortW, panel))
            else
                check(searchW >= 120 and searchW + catW + sortW + 40 <= panel + 40 and searchW + catW + sortW <= panel,
                    string.format('%s %s: one row inside the panel (%d + %d + %d in %d)', what, side, searchW, catW, sortW, panel))
            end
        end
    end

    -- a narrow window puts the drop-downs on a second row; a wide one keeps everything on one
    local _, narrow = layout(700, 7, 14)
    local _, wide = layout(1100, 7, 14)
    check(narrow.sameLine['##xt-cat-inv'] == false and wide.sameLine['##xt-cat-inv'] == true, 'narrow: two rows; wide: one row')
    -- the widths 0.2.0 had (104 and 92) were too small for "Consumables" / "Furnishings" and "Name A-Z" with an arrow
    check(wide.widths['##xt-cat-inv'] > 104 and wide.widths['##xt-sort-inv'] > 92,
        'wider than before: ' .. wide.widths['##xt-cat-inv'] .. ', ' .. wide.widths['##xt-sort-inv'])
    -- both lists are laid out alike, in every theme
    for _, name in ipairs({ 'classic', 'squad', 'crimson' }) do
        Theme.set(name)
        local ok, m = layout(860, 7, 14)
        check(ok and m.widths['##xt-cat-inv'] == m.widths['##xt-cat-trove'] and m.widths['##xt-sort-inv'] == m.widths['##xt-sort-trove']
            and m.widths['##xt-cat-inv'] == wide.widths['##xt-cat-inv'], name .. ': the same sizes in both lists and in every theme')
    end

    Theme.set(Xifo.DEFAULT)
    -- an ImGui that cannot measure text: an estimate is used, nothing fails
    local ok, m = layout(860, 7, 14, function(mm) mm.g.CalcTextSize = nil end)
    check(ok and m.widths['##xt-cat-inv'] >= longest(View.CATEGORIES) * 7 + 14, 'no text measuring: estimated widths')
    ok, m = layout(860, 7, 14, function(mm) mm.g.CalcTextSize = function() error('no') end end)
    check(ok and m.widths['##xt-cat-inv'] >= longest(View.CATEGORIES) * 7 + 14, 'failing text measuring: estimated widths')
    -- (Ashita's ImGui gives sizes as two numbers; a binding that gives a table is read too)
    ok, m = layout(860, 7, 14, function(mm) mm.g.CalcTextSize = function(t) return { #t * 7, 14 } end end)
    check(ok and m.widths['##xt-cat-inv'] == wide.widths['##xt-cat-inv'], 'a table-returning text measure')
end

section('(1.1) equal plain stacks are one line')
do
    local NONE = string.rep('0', 48)
    -- two plain stacks of Dhalmel Meat (12 each), one signed stack of Silver Sheet beside a plain one, an equipped sword
    local inv = { [1] = { id = 4381, count = 12, flags = 0, extra = NONE }, [2] = { id = 4381, count = 12, flags = 0, extra = NONE },
                  [3] = { id = 671, count = 4, flags = 0, extra = '01' .. string.rep('0', 46) }, [4] = { id = 671, count = 6, flags = 0, extra = NONE },
                  [5] = { id = 16535, count = 1, flags = 5, extra = NONE }, [6] = { id = 16535, count = 1, flags = 0, extra = NONE },
                  [7] = { id = 4096, count = 3, flags = 0 } } -- (a client that does not give the item's own data)
    local function labels(m)
        local out = {}
        for _, sel in ipairs(m.rows()) do
            out[#out + 1] = (sel.label:match('^[^#]+')) .. (sel.selected and '<' or '')
        end

        return table.concat(out, ',')
    end

    local c, m = client(), mock()
    check(frame(c, m, inv) and m.balanced(), 'draw')
    check(labels(m) == '+ item4381,item671 *,item671,item16535,item16535,item4096', 'inventory: ' .. labels(m))
    check(m.has('x24') and m.has('7 / 30'), 'the line shows the sum, the count still counts stacks')
    -- the signed sheet, the equipped sword and the stack whose own data is not known are lines of their own (no group
    -- of the two sheets, of the two swords)

    -- a click on the line opens it and selects its first stack
    m = mock()
    m.click = '+ item4381'
    frame(c, m, inv)
    check(c.called('select_inventory') and c.called('select_inventory').arg == 1, 'opening selects the first stack: slot ' .. tostring(c.called('select_inventory') and c.called('select_inventory').arg))
    c = client({ sel = { side = 'inv', slot = 1, id = 4381, count = 12, qty = 12 } })
    m = mock()
    check(frame(c, m, inv, { keep = true }) and labels(m) == '- item4381,      stack 1 of 2<,      stack 2 of 2,item671 *,item671,item16535,item16535,item4096',
        'opened: ' .. labels(m))
    check(m.has('one of 2 stacks, x24 in all') and m.has('Quantity: 12 (the whole stack)'), 'the details say which stack and how much of the whole')
    -- a click on the second stack selects that slot; the transfer buttons are for that one stack
    m = mock()
    m.click = '      stack 2 of 2'
    frame(c, m, inv, { keep = true })
    local last
    for _, call in ipairs(c.calls) do
        if call.name == 'select_inventory' then
            last = call.arg
        end
    end

    check(last == 2, 'the second stack: slot ' .. tostring(last))
    -- a click on the opened line closes it and selects nothing
    c = client({ sel = { side = 'inv', slot = 2, id = 4381, count = 12, qty = 12 } })
    m = mock()
    m.click = '- item4381'
    frame(c, m, inv, { keep = true })
    check(c.called('select_inventory') == nil, 'closing selects nothing')
    m = mock()
    check(frame(c, m, inv, { keep = true }) and string.sub(labels(m), 1, 11) == '+ item4381<', 'closed again, shown as selected (one of its stacks is): ' .. labels(m))

    -- the trove: rows the server marks (signed, own data, unknown, damaged) or that are not confirmed yet are never in a group
    local rows = { { id = 1, itemId = 4381, qty = 12 }, { id = 2, itemId = 4381, qty = 12 }, { id = 3, itemId = 671, qty = 4, signed = true },
                   { id = 4, itemId = 671, qty = 6 }, { id = 5, itemId = 16535, qty = 1, extra = true }, { id = 6, itemId = 16535, qty = 1 },
                   { id = 7, itemId = 4096, qty = 3, unknown = true }, { id = 8, itemId = 4096, qty = 3, corrupt = true },
                   { id = 9, itemId = 4098, qty = 2, fresh = true }, { id = 10, itemId = 4098, qty = 2 } }
    c, m = client({ rows = rows }), mock()
    check(frame(c, m, {}) and m.balanced(), 'trove: draw')
    check(labels(m) == '+ item4381,item671 *,item671,item16535 *,item16535,Unknown item 4096,item4096,item4098,item4098', 'trove: ' .. labels(m))
    m = mock()
    m.click = '+ item4381'
    frame(c, m, {})
    check(c.called('select_row') and c.called('select_row').arg == rows[1], 'opening a trove line selects its first row')
    -- a withdrawal is for ONE row: the selected stack's own id and quantity, never the sum
    c = client({ rows = rows, sel = { side = 'trove', row = 2, itemId = 4381, count = 12, qty = 12, view = { qty = 12, stack = 12, policy = '' } } })
    m = mock()
    m.click = 'Withdraw'
    frame(c, m, {})
    check(c.called('withdraw') ~= nil and m.has('of 12') and not m.has('of 24') and m.has('one of 2 stacks, x24 in all'), 'withdraw one stack of a group')
    for _, b in ipairs(m.buttons) do
        check(not string.find(string.lower(b.label), 'all stacks', 1, true) and not string.find(string.lower(b.label), 'merge', 1, true), 'a multi-stack button: ' .. b.label)
    end
end

section('(1.1) the whole trove, not one page')
do
    local function many(n, from)
        local rows = {}
        for i = 1, n do
            rows[i] = { id = (from or 0) + i, itemId = 4000 + i, qty = i }
        end

        return rows
    end

    local info = { used = 45, capacity = 1000, rev = 3, canTransfer = true, block = '', locked = '' }
    -- complete: all 45 stacks are listed, no page buttons
    local c, m = client({ info = info, rows = many(20), more = true, cat = { on = true, loaded = true, loading = false, rows = many(45), got = 45 } }), mock()
    check(frame(c, m, {}) and m.balanced() and #m.rows() == 45, 'all stacks listed: ' .. #m.rows())
    check(m.has('45 stacks') and m.button('>') == nil and m.button('<') == nil and not m.has('Page 1'), 'no pages')
    -- a search covers all of them
    m = mock()
    m.type = { ['##xt-find-trove'] = 'item4045' }
    check(frame(c, m, {}) and #m.rows() == 1 and m.rows()[1].label:match('^item4045'), 'a search finds a stack beyond the first page')
    -- still being read: what has been read is listed and the window says so
    c, m = client({ info = info, rows = many(20), more = true,
                    cat = { on = true, loaded = false, loading = true, rows = {}, got = 40, build = { rows = many(40), rev = 3 } } }), mock()
    check(frame(c, m, {}) and m.balanced() and #m.rows() == 40 and m.has('Reading 40 of 45...'), 'reading: ' .. #m.rows())
    m = mock()
    m.type = { ['##xt-find-trove'] = 'item4045' }
    check(frame(c, m, {}) and #m.rows() == 0 and m.has('No item read so far matches.'), 'a search while reading says it is not complete')
    check(m.button('Refresh').enabled == true, 'Refresh stays usable while the trove is read')
    -- a reading that failed
    c, m = client({ info = info, rows = many(20), more = true,
                    cat = { on = true, loaded = false, loading = false, failed = true, rows = {}, got = 20 } }), mock()
    check(frame(c, m, {}) and m.balanced() and m.has('0 of 45 read. Press Refresh.'), 'failed')
    -- a newer reading under way: the last complete one stays on screen
    c, m = client({ info = info, rows = many(20), more = true,
                    cat = { on = true, loaded = true, loading = true, rows = many(45), got = 20, build = { rows = many(20), rev = 4 } } }), mock()
    check(frame(c, m, {}) and #m.rows() == 45 and m.has('45 stacks'), 'the complete list stays while it is read again')
    -- nothing stored
    c, m = client({ info = { used = 0, capacity = 1000, rev = 1, canTransfer = true, block = '', locked = '' },
                    cat = { on = true, loaded = true, loading = false, rows = {}, got = 0 } }), mock()
    check(frame(c, m, {}) and m.has('Nothing stored yet.') and m.has('0 stacks'), 'empty')
end

section('(1.1) layout')
do
    -- the details are one line while nothing is selected, and hold picture, name, quantity and button when something is
    local c, m = client(), mock()
    frame(c, m)
    check(m.has('Select an item on the left') and m.button('Deposit') == nil and m.button('Withdraw') == nil, 'nothing selected: the hint only')
    local view = { slot = 1, itemId = 4098, qty = 12, stack = 12, policy = '', canSplit = true, fp = '0123456789abcdef', extra = string.rep('00', 24), signature = 'Tester' }
    c, m = client({ sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5, view = view } }), mock()
    frame(c, m)
    check(m.has('item4098') and m.has('x 12  (inventory)') and m.has('Signed: Tester') and m.has('Stack code: 01234567') and m.button('Deposit') ~= nil,
        'selected: everything in the details')
    -- a full trove is pointed out; item names with a % are never read as a format
    c, m = client({ status = { text = 'Stored 5 x Hi-Potion (50%).', level = 'ok' } }), mock()
    check(frame(c, m) and m.has('Stored 5 x Hi-Potion (50%%).'), 'a % in a wrapped text is escaped')
    -- a reason for an inert row is given where the mouse is
    c, m = client(), mock()
    m.hover = true
    frame(c, m)
    local found = false
    for _, text in ipairs(m.tips) do
        found = found or text == 'This item is equipped.'
    end

    check(found, 'the tip of an equipped item')
end

section('squad bags: the place selector, the bag\'s heading, Move')
do
    -- a client that knows bags (0.5.0): where / refresh_bags / set_bag / check_move / move
    local function bagClient(state)
        local c = client(state)
        c.place = { 0, 'Trove', 2, 1000 }
        c.moveVerdict = { 'ok' }
        function c.where()
            return c.place[1], c.place[2], c.place[3], c.place[4]
        end

        for _, name in ipairs({ 'refresh_bags', 'set_bag', 'move' }) do
            c[name] = function(a)
                c.calls[#c.calls + 1] = { name = name, arg = a }
            end
        end

        function c.check_move()
            return c.moveVerdict[1], c.moveVerdict[2]
        end

        return c
    end

    local BAGS = { { slot = 1, name = 'Altair', used = 3, capacity = 150 }, { slot = 4, name = 'Vega', used = 150, capacity = 150 } }

    -- before the player asked for them: one button, nothing else; pressing it asks the server
    local c, m = bagClient(), mock()
    m.click = 'Squad bags'
    check(frame(c, m) and m.balanced() and m.button('Squad bags') ~= nil and c.called('refresh_bags') ~= nil, 'the Squad bags button asks for the bags')
    check(m.button('Move') == nil and not m.has('Show'), 'no selector and no Move before the bags are known')

    -- a server without bags: nothing is offered
    c, m = bagClient({ bagsOff = 'badreq' }), mock()
    check(frame(c, m) and m.balanced() and m.button('Squad bags') == nil, 'not offered where the server has no bags')

    -- a client from before bags (the stand-in without those functions): the window is as it was
    c, m = client(), mock()
    check(frame(c, m) and m.balanced() and m.button('Squad bags') == nil and m.has('2 / 1000 slots'), 'an older client: unchanged')

    -- the bags are known: a selector with the trove and every mate; a pick shows that bag
    c, m = bagClient({ bags = BAGS, bag = 0, bagMode = true }), mock()
    m.open, m.click = '##xt-place', '4 Vega'
    check(frame(c, m) and m.balanced() and c.called('set_bag') ~= nil and c.called('set_bag').arg == 4, 'picking a mate shows its bag')
    local seen = {}
    for _, sel in ipairs(m.selectables) do
        if sel.inCombo then
            seen[#seen + 1] = sel.label
        end
    end

    check(#seen == 3 and string.find(seen[1], 'Trove', 1, true) and string.find(seen[2], '1 Altair  3/150', 1, true), 'the selector\'s entries: ' .. table.concat(seen, ' | '))
    c, m = bagClient({ bags = BAGS, bag = 0 }), mock()
    m.open, m.click = '##xt-place', 'Trove'
    check(frame(c, m) and c.called('set_bag') == nil, 'picking the place already shown does nothing')

    -- a bag is shown: its name over the list, its own count in the header, a full bag said so
    c, m = bagClient({ bags = BAGS, bag = 4 }), mock()
    c.place = { 4, 'Vega\'s bag', 150, 150 }
    check(frame(c, m) and m.balanced() and m.has('Vega\'s bag') and m.has('150 / 150 slots'), 'the bag\'s heading and count')
    check(not m.has('2 / 1000 slots'), 'the trove\'s count is shown for a bag')

    -- a stored stack is selected: Move to another place
    local stored = { side = 'trove', row = 7, itemId = 4096, count = 12, qty = 12 }
    c, m = bagClient({ bags = BAGS, bag = 0, sel = stored }), mock()
    m.click = 'Move##xt-move'
    check(frame(c, m) and m.balanced() and m.button('Move##xt-move').enabled == true and c.called('move') ~= nil and c.called('move').arg == 1,
        'Move sends the stack to the first other place (Altair): ' .. tostring(c.called('move') and c.called('move').arg))
    -- (the place chosen last is remembered: from Vega's bag it is still Altair)
    c, m = bagClient({ bags = BAGS, bag = 4, sel = stored }), mock()
    c.place = { 4, 'Vega\'s bag', 150, 150 }
    m.click = 'Move##xt-move'
    check(frame(c, m) and c.called('move') ~= nil and c.called('move').arg == 1, 'the place chosen last is remembered')
    UI.moveTo = nil
    c, m = bagClient({ bags = BAGS, bag = 4, sel = stored }), mock()
    c.place = { 4, 'Vega\'s bag', 150, 150 }
    m.click = 'Move##xt-move'
    check(frame(c, m) and c.called('move') ~= nil and c.called('move').arg == 0, 'from a bag the first other place is the trove')
    UI.moveTo = 4 -- a remembered place that is the one shown now is not offered: the first other one is taken
    c, m = bagClient({ bags = BAGS, bag = 4, sel = stored }), mock()
    m.click = 'Move##xt-move'
    check(frame(c, m) and c.called('move') ~= nil and c.called('move').arg == 0, 'never a move to the place shown')
    UI.moveTo = nil
    c, m = bagClient({ bags = BAGS, bag = 0, sel = stored }), mock()
    c.moveVerdict = { 'refused', 'no' }
    m.click = 'Move##xt-move'
    check(frame(c, m) and m.button('Move##xt-move').enabled == false and c.called('move') == nil, 'a stack that cannot be moved: the button is closed')
    c, m = bagClient({ bags = BAGS, bag = 0, sel = stored }), mock()
    c.blockedText = P.message('combat')
    m.click = 'Move##xt-move'
    check(frame(c, m) and m.button('Move##xt-move').enabled == false and c.called('move') == nil, 'in combat: closed')
    -- no other place (no mates): no Move
    c, m = bagClient({ bags = {}, bag = 0, sel = stored }), mock()
    check(frame(c, m) and m.balanced() and m.button('Move##xt-move') == nil, 'no mates: no Move')
    -- a move under way is named
    c, m = bagClient({ bags = BAGS, pending = { op = 'move', qty = 3, itemId = 4096, state = 'sent' } }), mock()
    check(frame(c, m) and m.balanced() and m.has('Moving 3 x item4096'), 'a running move is named')
end

section('drag & drop and double-click (DD1)')
do
    -- the recording ImGui, plus what a drag needs: the mouse, the rectangles of the children and of the last item.
    -- m.active = label prefix of the row held down; m.dragging / m.released / m.down = the left button;
    -- m.double = label prefix of the row double-clicked; m.mouse = { x, y }.
    local LEFT, RIGHT = { 0, 0, 300, 300 }, { 310, 0, 600, 300 }
    local function dragMock()
        local m = mock()
        local g = m.g
        m.rects = { ['##xt-left'] = LEFT, ['##xt-right'] = RIGHT, ['##xt-detail'] = { 0, 310, 600, 390 } }
        m.mouse, m.down = { 150, 100 }, true
        local stack = {}
        local beginChild, endChild = g.BeginChild, g.EndChild
        g.BeginChild = function(id, ...)
            stack[#stack + 1] = id
            return beginChild(id, ...)
        end
        g.EndChild = function()
            stack[#stack] = nil
            return endChild()
        end
        local function rect()
            return m.rects[stack[#stack]] or { 0, 0, 640, 420 }
        end
        g.GetWindowPos = function() local r = rect() return r[1], r[2] end
        g.GetWindowSize = function() local r = rect() return r[3] - r[1], r[4] - r[2] end
        for _, name in ipairs({ 'Selectable', 'Button' }) do
            local inner = g[name]
            g[name] = function(label, ...)
                m.last = label
                return inner(label, ...)
            end
        end
        local function is(prefix)
            return prefix ~= nil and m.last ~= nil and string.sub(m.last, 1, #prefix) == prefix
        end
        g.IsItemActive = function() return is(m.active) end
        g.IsMouseDragging = function() return m.dragging == true end
        g.IsMouseReleased = function() return m.released == true end
        g.IsMouseDown = function() return m.down == true end
        g.IsMouseDoubleClicked = function() return m.double ~= nil end
        g.IsItemHovered = function()
            if m.double ~= nil then
                return is(m.double)
            end
            return m.hover == true
        end
        g.GetMousePos = function() return m.mouse[1], m.mouse[2] end
        -- a place of the strip "<slot> <name>##xt-drop<slot>" lies at x = 100 * slot, y = 350..370
        local function itemRect()
            local k = m.last and tonumber(string.match(m.last, '##xt%-drop(%d+)$'))
            if k == nil then
                return { -50, -50, -40, -40 }
            end
            return { 100 * k, 350, 100 * k + 80, 370 }
        end
        g.GetItemRectMin = function() local r = itemRect() return r[1], r[2] end
        g.GetItemRectMax = function() local r = itemRect() return r[3], r[4] end
        return m
    end

    local function bagClient(state)
        local c = client(state)
        c.moveVerdict = { 'ok' }
        function c.where()
            return c.S.bag or 0, 'Trove', 2, 1000
        end
        for _, name in ipairs({ 'refresh_bags', 'set_bag', 'move' }) do
            c[name] = function(a)
                c.calls[#c.calls + 1] = { name = name, arg = a }
            end
        end
        function c.check_move()
            return c.moveVerdict[1], c.moveVerdict[2]
        end
        return c
    end

    local function reset()
        UI.drag, UI.dropMove, UI.note = nil, nil, nil
    end

    local ROWS = { { id = 5, itemId = 4096, qty = 12 } }
    local BAGS = { { slot = 1, name = 'Altair', used = 3, capacity = 150 }, { slot = 4, name = 'Vega', used = 10, capacity = 150 } }

    -- an ImGui without the functions a drag needs: no drag & drop, the window as before (every other section)
    reset()
    local c, m = client({ rows = ROWS }), mock()
    m.click = nil
    check(frame(c, m) and m.balanced() and UI.drag == nil, 'an ImGui without drag support: nothing changes')

    -- inventory -> trove: the drag begins on the row held down, the ghost says what a release would do
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    check(frame(c, m) and m.balanced() and UI.drag ~= nil and UI.drag.side == 'inv' and UI.drag.slot == 1, 'the drag of an inventory row begins')
    check(m.has('Drop it on the list on the right to store it.') and c.called('deposit') == nil, 'while dragging: the hint, nothing sent')
    m = dragMock()
    m.mouse = { 400, 100 }
    check(frame(c, m, nil, { keep = true }) and m.balanced() and m.has('Release to store it'), 'over the trove: the ghost says Release to store it')
    m = dragMock()
    m.mouse, m.released = { 400, 100 }, true
    check(frame(c, m, nil, { keep = true }) and m.balanced(), 'the release: draw')
    check(c.called('select_inventory') ~= nil and c.called('select_inventory').arg == 1 and c.called('deposit') ~= nil and UI.drag == nil,
        'released on the trove: select + Deposit')

    -- the stack already selected keeps its quantity field: no new selection, only Deposit
    reset()
    c, m = client({ rows = ROWS, sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 5 } }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    frame(c, m)
    m = dragMock()
    m.mouse, m.released = { 400, 100 }, true
    frame(c, m, nil, { keep = true })
    check(c.called('select_inventory') == nil and c.called('deposit') ~= nil, 'the selected stack: Deposit with its quantity, no new selection')

    -- released on the list it came from: nothing
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    frame(c, m)
    m = dragMock()
    m.mouse, m.released = { 100, 100 }, true
    check(frame(c, m, nil, { keep = true }) and m.balanced() and c.called('deposit') == nil and c.called('select_inventory') == nil and UI.drag == nil,
        'released on its own list: nothing')

    -- released outside both lists: nothing
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    frame(c, m)
    m = dragMock()
    m.mouse, m.released = { 900, 900 }, true
    check(frame(c, m, nil, { keep = true }) and c.called('deposit') == nil and UI.drag == nil, 'released elsewhere: nothing')

    -- the button let go where the window did not see it: the drag ends, nothing sent
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    frame(c, m)
    m = dragMock()
    m.down, m.mouse = false, { 400, 100 }
    check(frame(c, m, nil, { keep = true }) and UI.drag == nil and c.called('deposit') == nil, 'a release not seen: the drag ends')

    -- the stack changed while it was dragged: nothing sent, and the window says so
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    frame(c, m)
    m = dragMock()
    m.mouse, m.released = { 400, 100 }, true
    local changed = { [1] = { id = 4098, count = 5, flags = 0 }, [4] = INVENTORY[4] }
    check(frame(c, m, changed, { keep = true }) and c.called('deposit') == nil and c.called('select_inventory') == nil, 'a changed stack: nothing sent')
    m = dragMock()
    check(frame(c, m, changed, { keep = true }) and m.has('That stack changed while you dragged it. Nothing was sent.'), 'a changed stack: the note')

    -- no drag from an equipped item, while transfers are blocked, while a transfer is checked, while a deposit asks
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item16535##xt-inv', true
    check(frame(c, m) and m.balanced() and UI.drag == nil, 'an equipped item is not dragged')
    c, m = client({ rows = ROWS }), dragMock()
    c.blockedText = P.message('combat')
    m.active, m.dragging = 'item4098##xt-inv', true
    check(frame(c, m) and UI.drag == nil, 'blocked (combat): no drag')
    c, m = client({ rows = ROWS, pending = { op = 'put', qty = 1, itemId = 4098, state = 'sent' } }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    check(frame(c, m) and UI.drag == nil, 'a transfer being checked: no drag')
    c, m = client({ rows = ROWS, confirm = { sel = {} } }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    check(frame(c, m) and UI.drag == nil, 'a deposit waiting for its confirmation: no drag')

    -- blocked between the start and the release: nothing sent, the reason shown
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4098##xt-inv', true
    frame(c, m)
    c.blockedText = P.message('combat')
    m = dragMock()
    m.mouse, m.released = { 400, 100 }, true
    check(frame(c, m, nil, { keep = true }) and c.called('deposit') == nil, 'blocked at the release: nothing sent')

    -- trove -> inventory: select the row + Withdraw
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4096##xt-trove', true
    check(frame(c, m) and UI.drag ~= nil and UI.drag.side == 'trove' and m.has('Drop it on your inventory to take it out.'), 'the drag of a stored row begins')
    m = dragMock()
    m.mouse, m.released = { 100, 100 }, true
    check(frame(c, m, nil, { keep = true }) and m.balanced(), 'the withdrawal release: draw')
    check(c.called('select_row') ~= nil and c.called('select_row').arg.id == 5 and c.called('withdraw') ~= nil, 'released on the inventory: select + Withdraw')

    -- the list shows another place by the release: nothing sent
    reset()
    c, m = bagClient({ rows = ROWS, bags = BAGS, bag = 0 }), dragMock()
    m.active, m.dragging = 'item4096##xt-trove', true
    frame(c, m)
    c.S.bag = 4
    m = dragMock()
    m.mouse, m.released = { 100, 100 }, true
    check(frame(c, m, nil, { keep = true }) and c.called('withdraw') == nil and c.called('select_row') == nil, 'another place shown now: nothing sent')

    -- squad bags: a strip of the other places; a release on one = select + Move there
    reset()
    c, m = bagClient({ rows = ROWS, bags = BAGS, bag = 0 }), dragMock()
    m.active, m.dragging = 'item4096##xt-trove', true
    check(frame(c, m) and m.balanced() and m.has('Or move it to') and m.button('1 Altair##xt-drop1') ~= nil and m.button('4 Vega##xt-drop4') ~= nil
        and m.button('Trove##xt-drop0') == nil, 'the strip: the mates, not the place shown')
    m = dragMock()
    m.mouse = { 420, 360 }
    check(frame(c, m, nil, { keep = true }) and m.has('Release to move it to 4 Vega'), 'over a place: the ghost names it')
    m = dragMock()
    m.mouse, m.released = { 420, 360 }, true
    check(frame(c, m, nil, { keep = true }) and m.balanced(), 'the move release: draw')
    check(c.called('select_row') ~= nil and c.called('move') ~= nil and c.called('move').arg == 4 and c.called('withdraw') == nil, 'released on Vega: select + Move to 4')

    -- the server has not described the stack yet: the drop waits for it instead of asking for another press
    reset()
    local stored = { side = 'trove', row = 5, itemId = 4096, count = 12, qty = 12 }
    c, m = bagClient({ rows = ROWS, bags = BAGS, bag = 0, sel = stored }), dragMock()
    c.moveVerdict = { 'ahead' }
    m.active, m.dragging = 'item4096##xt-trove', true
    frame(c, m)
    m = dragMock()
    m.mouse, m.released = { 120, 360 }, true
    check(frame(c, m, nil, { keep = true }) and c.called('move') == nil and UI.dropMove ~= nil and UI.dropMove.to == 1, 'ahead: the drop waits')
    m = dragMock()
    m.down = false
    check(frame(c, m, nil, { keep = true }) and m.has('Moving it as soon as the server has checked this item...') and c.called('move') == nil, 'ahead: the window says so')
    c.moveVerdict = { 'ok' }
    m = dragMock()
    m.down = false
    check(frame(c, m, nil, { keep = true }) and c.called('move') ~= nil and c.called('move').arg == 1 and UI.dropMove == nil, 'described: the move is sent once')
    -- another selection meanwhile: the waiting drop is given up
    reset()
    c, m = bagClient({ rows = ROWS, bags = BAGS, bag = 0, sel = stored }), dragMock()
    c.moveVerdict = { 'ahead' }
    m.active, m.dragging = 'item4096##xt-trove', true
    frame(c, m)
    m = dragMock()
    m.mouse, m.released = { 120, 360 }, true
    frame(c, m, nil, { keep = true })
    c.S.sel = { side = 'inv', slot = 1, id = 4098, count = 12, qty = 12 }
    c.moveVerdict = { 'ok' }
    m = dragMock()
    m.down = false
    check(frame(c, m, nil, { keep = true }) and c.called('move') == nil and UI.dropMove == nil, 'another selection: the waiting drop is given up')

    -- no bags known: no strip
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.active, m.dragging = 'item4096##xt-trove', true
    check(frame(c, m) and not m.has('Or move it to'), 'no bags: no strip')

    -- double-click: the whole stack to the other side
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    m.double, m.down = 'item4098##xt-inv', false
    check(frame(c, m) and m.balanced() and c.called('select_inventory') ~= nil and c.called('deposit') ~= nil and c.called('withdraw') == nil,
        'double-click on an inventory row: Deposit')
    c, m = client({ rows = ROWS }), dragMock()
    m.double, m.down = 'item4096##xt-trove', false
    check(frame(c, m) and c.called('select_row') ~= nil and c.called('withdraw') ~= nil and c.called('deposit') == nil, 'double-click on a stored row: Withdraw')
    c, m = client({ rows = ROWS }), dragMock()
    m.double, m.down = 'item16535##xt-inv', false
    check(frame(c, m) and c.called('deposit') == nil, 'double-click on an equipped item: nothing')
    reset()
    c, m = client({ rows = ROWS }), dragMock()
    c.blockedText = P.message('combat')
    m.double, m.down = 'item4098##xt-inv', false
    check(frame(c, m) and c.called('deposit') == nil, 'double-click while blocked: nothing sent')
    m = dragMock()
    m.down = false
    check(frame(c, m, nil, { keep = true }) and m.has(P.message('combat')), 'double-click while blocked: the reason')

    -- a failure in the middle of a drag frame leaves ImGui's stacks balanced
    for at = 1, 60 do
        reset()
        c, m = bagClient({ rows = ROWS, bags = BAGS, bag = 0 }), dragMock()
        m.active, m.dragging = 'item4096##xt-trove', true
        frame(c, m)
        m = dragMock()
        m.mouse, m.failAt = { 420, 360 }, at
        frame(c, m, nil, { keep = true })
        check(m.balanced(), 'unbalanced after a failure at call ' .. at)
    end

    reset()
end

print(string.format('ui: %d checks, %d failures', checks, failures))
os.exit(failures == 0 and 0 or 1)
