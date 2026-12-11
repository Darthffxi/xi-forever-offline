# discordpresence

Discord Rich Presence for XI: Forever Offline. While you play, your Discord profile shows your job, level and zone,
and how long you have been playing:

```
Playing XI: Forever Offline
MNK 12 / WAR 6
West Ronfaure
00:42 elapsed
```

It is switched on once with the update that brings it. Turn it off in the launcher (OPTIONS > Addons) or with
`/drp off` in game. Without the Discord app running it does nothing.

## Commands

| Command | Does |
| --- | --- |
| `/drp` | What it is doing now: connected, connecting, or why not. |
| `/drp on` / `off` | Shows the presence, or clears it and lets go of Discord. |
| `/drp name on` / `off` | Your character's name on your profile. Off by default. |
| `/drp sub on` / `off` | The support job beside the main job. On by default. |
| `/drp id <number>` | Another Discord application than the built-in one. `/drp id default` goes back. |

Your choices are kept for all your characters in `Ashita\config\addons\discordpresence\settings.txt`.

## What it shares

Your main job and level, your support job and level (unless `/drp sub off`), the zone you are in, and the time since
the game started. Your character's name only with `/drp name on`. Nothing is sent to the game server, and nothing
leaves your PC except through the Discord app you already run. In Discord, **User Settings > Activity Privacy >
Share your detected activities** decides whether others see it.

## How it works

The Discord app listens on a pipe on your own PC (`\\.\pipe\discord-ipc-0` to `-9`). The add-on opens it through
LuaJIT's FFI, says which application it is, and sends one `SET_ACTIVITY` when your job, level or zone changes (at most
one every 4 seconds). There is no helper program and no DLL.

- **Windows:** the Discord app as it is.
- **Linux and the Steam Deck:** GE-Proton puts the *Wine Discord RPC Bridge* into the game's prefix as the service
  `discord-bridge`. It passes the pipe on to the Linux Discord app (native, Flatpak or Snap). The add-on starts that
  service when the pipe is not there, and asks again if Discord was restarted.
  The launcher shows Proton's container the folder where that Discord app keeps its socket.

Back at the character screen the presence is cleared; when the add-on unloads, too.

## The Discord application

Discord shows a presence under an *application*: its name is the "Playing ..." line and its Rich Presence art assets
hold the picture. The ID is public, as every game's is, and belongs in `DEFAULT_CLIENT_ID` at the top of
`discordpresence.lua`. With no ID the add-on stays idle.

To make one (<https://discord.com/developers/applications>):

1. **New Application**, named `XI: Forever Offline`.
2. Copy the **Application ID** into `DEFAULT_CLIENT_ID` (or try it first with `/drp id <number>`).
3. **Rich Presence > Art Assets:** upload the picture with the key `xiforever`.
