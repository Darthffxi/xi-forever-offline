-- Crystal Boy completion rules.
-- One entry per game, keyed by the ROM's internal title (shown by /cb list).
-- A game counts as finished when its conditions match the game's memory:
--   memory = 'save'  the battery save (the same bytes as the .sav file)
--   memory = 'ram'   the Game Boy's work RAM while the game runs
-- Conditions (offsets start at 0):
--   { at = 0x1A0, equals = 3 }            byte equals a value
--   { at = 0x1A0, mask = 0x0F, equals = 3 } compare only some bits
--   { at = 0x10, size = 2, min = 500 }     2- or 4-byte numbers (little endian)
--   { at = 0x20, bits_set = 0x80 }  { at = 0x20, bits_clear = 0x01 }  { at = 5, nonzero = true }
-- Use all = { ... } (every condition) or any = { ... } (at least one).
-- Or, for games whose ending cannot be measured: playtime_hours = 10  (finished after that much real play).
-- Either one is enough. An entry with neither never counts as finished.
--
-- Finding the right bytes: shortly before the ending, type  /cb snap before
-- then finish the game and save, and type  /cb snap after  and  /cb diff before after
-- The changed bytes are listed in chat and in config\addons\crystalboy\snaps.

return {
    ['SEIKEN DENSETSU'] = {
        name = 'Final Fantasy Adventure',
        playtime_hours = 10,   -- a first playthrough is about 10 hours
        memory = 'ram',
        all = {
            -- the ending bytes, if they are ever measured (/cb record during the ending)
        },
    },
    ['SAGA']     = { name = 'Final Fantasy Legend',     playtime_hours = 8 },
    ['SAGA2 DX'] = { name = 'Final Fantasy Legend II',  playtime_hours = 12 },
    ['SAGA2']    = { name = 'Final Fantasy Legend II',  playtime_hours = 12 },
    ['SAGA3 DX'] = { name = 'Final Fantasy Legend III', playtime_hours = 15 },
    ['SAGA3']    = { name = 'Final Fantasy Legend III', playtime_hours = 15 },

    -- Forever XI Duel: our own fighting game. Arcade is six bouts and Story eighteen.
    ['FOREVER XI DUEL'] = { name = 'Forever XI Duel', playtime_hours = 2 },
    -- (2026-12-14) Flappy Moogle (Gobbiebag Part III) and Forever Folk (Part IV). Legend of Jueno and Dragonland no
    -- longer ship. Times are the play that counts as finished: a fair stretch of flying, a few seasons of farming.
    ['FLAPPY MOOGLE']   = { name = 'Flappy Moogle',   playtime_hours = 2 },
    ['FOREVERFOLKN GB'] = { name = 'Forever Folk',    playtime_hours = 10 },
    -- (2026-12-15) Hex Pop! / Shantotto's Spire (Gobbiebag Part V): twelve rooms to the crown
    ['SHANTOTTO POP']   = { name = 'Hex Pop',         playtime_hours = 3 },
}
