--[[
panel_feed.lua (2026-12-13): reads the squad server's short answers to "!squad panel". One file, kept as IDENTICAL copies
in addons-src/servermenu/, addons-src/squadexp/ and addons-src/squadtrade/ (dev/squad-tests/test_panel_feed.lua checks it).

The server (squad_panel_diff.lua) sends the whole list of mates once, with a number, and after that only the lines that
changed since the answer with that number. Every add-on sees the same lines, so each one keeps the last whole answer here
and gets a short one back as the whole answer it stands for:

  local feed = F.new();
  local lines = feed:take(payload);     -- payload = what follows "squadpanel:"
      nil    an ordinary line: read it as always
      {...}  read these lines instead (none while a short answer is still coming in)
  feed:word()                           -- "k<number>": the answer this add-on holds, for "!squad panel all k<number>"
  feed.lost                             -- true after a short answer it could not use: ask again (word() is "k0" then)
]]
local F = {};
local Feed = {};
Feed.__index = Feed;

function F.new()
    return setmetatable({ id = nil, lines = nil, coming = nil, lost = false }, Feed);
end

function Feed:word()
    return 'k' .. string.format('%d', self.id or 0);
end

-- the whole answer from the old lines, the map ("1-20,+2,23-54") and the new lines; nil when they do not fit together
function F.build(old, map, fresh)
    local out, n = {}, 0;
    for part in map:gmatch('[^,]+') do
        local plus = tonumber(part:match('^%+(%d+)$') or '');
        if plus then
            for _ = 1, plus do
                n = n + 1;
                if fresh[n] == nil then return nil; end
                out[#out + 1] = fresh[n];
            end
        else
            local a, b = part:match('^(%d+)%-(%d+)$');
            a = tonumber(a or part);
            b = tonumber(b or part);
            if a == nil or b == nil or a < 1 or b > #old then return nil; end
            for i = a, b do out[#out + 1] = old[i]; end
        end
    end
    if n ~= #fresh then return nil; end
    return out;
end

function Feed:drop()
    self.id, self.lines, self.coming = nil, nil, nil;
end

function Feed:take(payload)
    local id, count = payload:match('^full|(%d+)|(%d+)$');
    if id then
        self:drop();
        self.lost = false;
        self.coming = { id = tonumber(id), count = tonumber(count), lines = {} };
        return {};
    end

    local base, new, map = payload:match('^dlt|(%d+)|(%d+)|([%d%-,%+]*)$');
    if base then
        self.coming = { base = tonumber(base), id = tonumber(new), map = map, lines = {} };
        return {};
    end

    local c = self.coming;
    local line = payload:match('^d|(.*)$');
    if line then
        if c and c.base then c.lines[#c.lines + 1] = line; end
        return {};
    end

    local done, fresh = payload:match('^dend|(%d+)|(%d+)$');
    if done then
        local whole = nil;
        if c and c.base and c.base == self.id and c.id == tonumber(done) and #c.lines == tonumber(fresh) then
            whole = F.build(self.lines, c.map, c.lines);
        end
        if whole == nil then
            self:drop();
            self.lost = true;
            return {};
        end
        self.id, self.lines, self.coming, self.lost = c.id, whole, nil, false;
        local out = {};
        for i, l in ipairs(whole) do out[i] = l; end
        out[#out + 1] = 'end';
        return out;
    end

    if c and not c.base then   -- (a whole answer is coming in: read as always, and kept)
        if payload == 'end' then
            if #c.lines == c.count then self.id, self.lines = c.id, c.lines; end
            self.coming = nil;
        else
            c.lines[#c.lines + 1] = payload;
        end
    end
    return nil;
end

return F;
