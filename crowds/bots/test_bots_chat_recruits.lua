-- Stand-in test: a squad mate that is out as a recruit does not answer party chat as a bot player (bots_chat.lua B.onParty).
--   luajit test_bots_chat_recruits.lua [bots_chat.lua]
local MODULE = arg and arg[1] or 'bots_chat.lua'
local passed, failed = 0, 0
local function check(name, cond, detail)
    if cond then passed = passed + 1 else failed = failed + 1 print('FAIL  ' .. name .. (detail and ('  -- ' .. tostring(detail)) or '')) end
end

package.preload['modules/custom/lua/bots_dialogue'] = function() return nil end
xi = {}
math.random = function(a, b) return a or 0 end -- (the first of a list; and "one bot answers" every time)
local function bot(id, name) return { getID = function() return id end, getName = function() return name end } end
local player = { getName = function() return 'Hurami' end }
local aldric, humef = bot(16000500, 'Aldric'), bot(16000001, 'Humef')

local function run(mates, text, bots)
    local B = dofile(MODULE)
    local asked = {}
    B.setup(function(b) asked[#asked + 1] = b:getName() return {} end)
    xi.recruits = mates
    B.onParty(player, text, bots)
    return table.concat(asked, ',')
end

local enlisted = { mateOf = function(id) return id == 16000500 and 31 or nil end }
check('no recruits module: a bot player named in party chat answers', run(nil, 'Aldric are you there?', { aldric, humef }) == 'Aldric')
check('an enlisted mate named in party chat does not answer as a bot player', run(enlisted, 'Aldric are you there?', { aldric, humef }) == 'Humef')
check('only enlisted mates in the party: no bot player answers', run(enlisted, 'anyone?', { aldric }) == '')
check('the other bot players answer as before', run(enlisted, 'Humef?', { aldric, humef }) == 'Humef')
check('the recruits module failing: as before', run({ mateOf = function() error('away') end }, 'Aldric?', { aldric }) == 'Aldric')
print(string.format('%d passed, %d failed', passed, failed))
if failed > 0 then error('tests failed') end
