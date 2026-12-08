# XITrove

Account-wide item storage for XI: Forever Offline. The storage lives on the server; this addon is its window.

**Status: development build (M2).** Not for characters you care about yet: the launcher switch and the backup and
restore protection are not part of this build, and the server keeps XITrove switched off unless it is turned on by hand.

## Using it

| Command | What it does |
|---|---|
| `/trove` | show or hide the window |
| `/trove refresh` | ask the server again |

- **Left:** your inventory. **Right:** your whole trove (it is read from the server when the window opens; a large
  trove takes a moment, and the list says how far it is).
- Select an item, set the quantity, press **Deposit** or **Withdraw**.
- Or **drag** it (0.5.1): drag a row from your inventory onto the list on the right to store it, or a stored row onto
  your inventory to take it out. A **double-click** on a row sends the whole stack to the other side. While a stored
  row is dragged and the squad bags are shown, a strip below the lists names the other places: drop it on one to move it
  there. A drop does exactly what the buttons do (one transfer at a time, the same checks); if you had selected that
  stack and lowered its quantity first, that quantity is moved.
- **Search** by name, pick a **category** (weapons, armor, consumables, scrolls, crystals, materials, furnishings,
  other: the game's own item types) and an **order** (as stored, name, quantity, category) for each list.
- Stacks of the same plain item are shown as **one line** with their sum ("Dhalmel Meat x24"). Click the line to see
  the stacks. This is a way of showing them only: nothing is merged, and a deposit or a withdrawal is always for the
  one stack you selected. A signed or augmented item, a charged item, and anything in use is always its own line.
- Items have the game's own pictures.
- **Theme:** Classic, Squad or Crimson, the same three as the Squads menu and Gambits. The theme you pick in any of
  them is used by all of them for that character.
- Characters on the same account share one trove. A second account (dualbox) has its own.
- In combat you can look, but not move items.
- While you visit a friend's world, your trove stays at home.

## What it does and does not do

- It only shows things and sends requests (`/say !trove ...`, hidden from your chat log). The server decides and carries
  out every transfer. The addon never changes an item, a slot or a packet.
- One transfer at a time. If the server's answer does not arrive, the addon does **not** send the transfer again: it
  asks the server what became of it and waits. Only when the server says it has not received it can you send it again
  (the very same request) or cancel it. Cancelling is done by the server: it writes the request down as cancelled and
  refuses it from then on, so a line that arrives late cannot move the item after all.
- A small note about a transfer that is still being checked is kept in `config/addons/XITrove/`, so reloading the addon
  or restarting the game cannot lose track of it. The note belongs to one world and one character: the server names both,
  and a character of the same name in another world or on another account never sees it.
- It works on its own: it needs neither Gambits nor FFXIPort, and reads none of their files.

## Files

| File | Role |
|---|---|
| `XITrove.lua` | Ashita events, game data, files |
| `client.lua` | requests, answers, the state the window shows (no game or ImGui code: tested on its own) |
| `protocol.lua` | the chat protocol (reference: the server's `modules/custom/lua/xitrove.lua`) |
| `ui.lua` | the window |
| `view.lua` | search, categories, order, stacks shown as one line (no game or ImGui code: tested on its own) |
| `icons.lua` | the game's item pictures, made once and kept |
| `theme.lua` | pushes the theme for XITrove's own window |
| `xifo_ui.lua` | the shared look of the XI: Forever Offline windows: XITrove's own identical copy of the file in the Squads menu and Gambits, so XITrove loads alone |

## Credits

The palettes are those of FFXIPort 1.2.0 (`ffxiport/ui/theme.lua`, Copyright (C) 2026 wildthing, GPL-3.0-only), as
the Squads menu and Gambits use them (`xifo_ui.lua`). XITrove is part of XI: Forever Offline and is distributed under the kit's licence.

## Protocol 2 (M3)

The addon and the server must be of the same generation. From M3 every request that moves or cancels something
(`put`, `take`, `void`) or asks what became of one (`stat`) carries the *scope* the server named in its last `info`
answer: 16 hex characters that stand for the world's epoch, where its database runs, the character and the time the
character was created. The server compares it with its own value and answers `epoch` when they differ - after the
launcher restored the whole world, in a copy of the world elsewhere, or for another character that got the same id.
The addon then asks the server who it is again and repeats nothing by itself; a note from before is left where it
was and never sent again. An addon and a server of different protocol versions answer each other with "version", and
nothing is moved.

The launcher copies this addon into Ashita but never loads it. Switch XITrove on on the launcher's RULES page first,
then load the addon (Addons page, or `/addon load XITrove`).

## Merge stacks

The **Merge stacks** button in the Trove heading joins stored stacks of the same item so that they take fewer slots
(2 and 8 of an item become one stack of 10). The server does it, in one step, and says how many slots it freed.
Before that the window asks, with an estimate made from the list it shows; the server's own rules decide, so the
result can be smaller than the estimate. Signed, augmented and charged stacks, full stacks and items that cannot be
divided are never joined. The button is there only when the server can merge, and usable once the whole trove has
been read and something can be joined.

## Squad bags (0.5.0)

Every squad mate of your character can have a bag of its own, kept by the server beside your trove.

- **Squad bags** (a button beside Refresh) asks the server for your mates. After that a **Show** selector lets the list
  on the right show your trove or the bag of one mate. Players who never press it send nothing extra.
- With a bag shown, **Deposit** puts the selected inventory stack into that bag and **Withdraw** takes a stack out of it,
  exactly as with the trove (the same safety, the same recovery after a lost line).
- **Move to** (below Withdraw, once the bags are known) sends the selected stored stack straight to another place: from
  the trove to a bag, from a bag to the trove, or from one bag to another, without going through your inventory.
- `/trove bag <slot>` opens the window on the bag of the mate in that squad slot. The Squads menu's **Bag** button on a
  mate's card sends this.
- Merge stacks works on the trove only.

Squad bags are level 3 of a choice made in the launcher for the whole world (1 = no trove, 2 = trove, 3 = trove and
squad bags; not released yet). At level 3 mates eat, drink and take medicine only out of their own bags and nothing is
free. Below level 3 the window shows nothing about bags at all (the server says so in its `info` answer); what is in
the bags waits untouched until the world is at level 3 again. A server from before squad bags simply does not offer
them.