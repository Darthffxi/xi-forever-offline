# XITrove — operator recovery procedure for the whole-world restore

For the person who looks after an installation when a whole-world restore did not finish, when the launcher refuses to start because of one, or when the database itself does not start. It says what the launcher does by itself, what the operator may do, and what must never be done.

Supported: one launcher folder for the kit's own MariaDB, on Windows, on this computer.

How the restore works, in one sentence: the backup is read into a new MariaDB data folder beside the one in use, and the two folders are then exchanged by two renames. The database folder of before is kept until **you** remove it.

## 1. Rules

1. In the MariaDB folder (`mariadb_dir` in `config.json`), do not delete, rename, move or edit by hand:
   - `data`, and any folder beginning with `data-new-`, `data-before-restore-` or `data-failed-`;
   - `xitrove-restore.guard.json`.
2. In the launcher's `backups` folder, do not delete or edit `xitrove-restore.journal`, or the backup that is being restored and its `.manifest.json`.
3. Do not start MariaDB or the game servers by hand while a journal or a guard exists.
4. Never delete a single file **inside** a data folder (for example an `.ibd` file), whatever a MariaDB error message suggests.
5. Before any manual step: close the launcher, and make a copy of the launcher's `backups` folder and of the MariaDB folder (all `data*` folders and the guard file).
6. Write down what you did, when and why.

The folder `data-before-restore-…` is the database exactly as it was stopped before the restore. Nothing but your own explicit command removes it.

## 2. First: see where things stand

In the launcher folder:

```
python launcher_trove.py status
```

It reads files first and works when the database does not answer.

| Line | Meaning |
|---|---|
| `restore journal: none` / `PRESENT (phase …)` | An unfinished restore. `building`: the new folder was still being made; the world in use is untouched. `ready`: the new folder is complete; nothing was exchanged. `old-stopped`, `swap-1`, `swap-2`: the exchange. `verified`: done; only the journal was left. `going back`: a way back was begun |
| `on disk now: …` | Which folders exist |
| `restore guard in the database folder: …` | `none`; this folder's unfinished restore; left by a finished restore of this folder; or **present and not of this launcher folder** |
| `database folder: present / MISSING` | Whether `data` exists |
| `folder of before a restore: … (… MB)` | A kept database of before, and the command that removes it |
| `backup / restore lock: free / HELD by … process 1234` | Whether a backup or restore is running right now |
| `database: does not answer` | MariaDB is not running (normal during an unfinished restore) |

## 3. An interrupted restore

The launcher says a restore was interrupted, and nothing starts.

1. Close the game and the game servers.
2. Choose:
   - **Finish:** CHARACTERS page, Whole database, "Finish the interrupted restore", or `python launcher_trove.py recover`.
   - **Go back:** `python launcher_trove.py rollback`.
3. What each does depends on how far the restore had come:

| Phase in `status` | Finish | Go back |
|---|---|---|
| `building` | The half-made new folder is deleted. **Nothing was restored**; the world is as it was. Begin the restore again if you want it | The same |
| `ready`, `old-stopped`, `swap-1` | The exchange is carried out and the restored world checked | The new folder is deleted; the world is as it was |
| `swap-1` or `swap-2` with no `data` folder | The new folder becomes `data`; the restored world is checked | The folder of before becomes `data` again, unchanged |
| `swap-2` | The restored world is checked and the restore completed | The restored world is taken out; the folder of before becomes `data` again, unchanged |
| `verified` | The restored world is checked once more; if it passes, the restore is completed. If it does not pass, it stays closed | The restored world is taken out; the folder of before becomes `data` again, unchanged |

4. Both are safe to repeat. A way back once begun is continued by either command.
   If "Finish" answers that **the game servers are running**: nothing was stopped and nothing was exchanged. Close the game servers and choose again.
5. Afterwards `status` shows no journal and no guard, and PLAY works.

If the answer is "The database folders are not in a state this restore can have left" (`mixed`), go to section 6.

If "Go back" answers that **the database folder of before cannot be established as the one that was stopped**: something added, removed or changed a file in `data-before-restore-…` after it was stopped (or it is not that folder). Nothing was renamed. "Finish" is still possible if the restored world passes its check. Otherwise this is section 6: look at the folder before deciding to use it.

## 4. "A backup or a restore of this database is running"

The lock is held by a process that is working and is released when that process ends.

1. Wait. A restore builds a database, reads the world in and checks it twice.
2. `status` names the process. Look at it in Task Manager.
3. If you are certain it is stuck, end **that process** — the one with that number, after checking its name. The lock is free the moment it is gone. Then section 3.

The launcher never ends a process by itself. **Never end the MariaDB of the database in use this way.** The restore may run a second MariaDB for its new folder; ending the launcher leaves that one running, and "Finish" or "Go back" stops it properly.

## 5. A rename was refused ("the folder … could not be renamed")

A program holds a file in the folder: a virus scanner, a file-sync program (OneDrive, Dropbox), an Explorer or command window open inside it. Nothing was moved; the restore stopped where it was and is closed.

1. Close windows opened inside the MariaDB folder; pause the sync program or scanner for that folder.
2. Section 3. If it is refused again, something still holds a file.

Do not copy the folder into place by hand instead.

## 6. Folders in a state the restore cannot have left (`mixed`), or a journal that cannot be used

Nothing was touched, and nothing starts. The launcher will not guess. Work out what is there:

1. `status`, and list the MariaDB folder.
2. Which folder is which:
   - a folder with a file `xitrove-dir.json` in it was built by a restore (the file names the restore's id);
   - `data-before-restore-<id>` is the database of before the restore with that id;
   - a folder without that file that is named `data` is a database nobody restored into.
3. Decide which database you want to play: the one of before, or the restored one. If the restored one was never reported as complete, prefer the one of before.
4. With the launcher closed and no MariaDB running (Task Manager), and after the copy of rule 5: give the folder you chose the name `data`. Rename; do not copy. Move the other folders into a folder of their own outside the MariaDB folder; do not delete them yet.
5. Move `xitrove-restore.journal` (from `backups`) and `xitrove-restore.guard.json` (from the MariaDB folder) to the same place.
6. Start the launcher. If the world is right, the set-aside folders can be deleted later.

If you chose a restored folder that was never verified (journal phase before `verified`), treat the world as suspect: check characters and XITrove with `python launcher_trove.py inspect <account>` before playing on.

## 7. A guard that is not of this launcher folder (`marked`)

`status` says a guard is present and not of this launcher folder; it names the launcher folder that wrote it.

1. Go to that launcher folder and run `status` there. If it shows a journal: finish or go back **there** (section 3). The guard goes with it.
2. If that launcher folder no longer exists, this is section 6: decide from the folders what state the database is in. The guard is moved away only as step 5 of that section.

Two launcher folders set up for one MariaDB folder is not a supported setup.

## 8. Going back to the database of before, after the restored world was played

Not done by the launcher. Until a restore is complete (as long as `status` shows a journal), the way back is automatic and exact: `python launcher_trove.py rollback`. Afterwards `data-before-restore-<id>` is a safety copy, and returning to it is a decision with consequences:

- Everything played since the restore is lost.
- **XITrove:** that database carries its old world epoch. Characters that were carried to another PC, or character backups made, after the restore belong to the restored world and no longer fit. Do not load such files into the database of before.
- The launcher's logs (`xitrove-restores.log`, `xitrove-epochs.log`) will still say a restore happened.

If you decide to do it: close the launcher; make sure no MariaDB runs; copy the MariaDB folder (rule 5); rename `data` to a name of your own outside the `data-…` names (for example `set-aside-restored`), and rename `data-before-restore-<id>` to `data`. Start the launcher. Keep XITrove switched off until `python launcher_trove.py status` shows the preflight passing, and note what you did.

## 9. Removing the database of before

When you are sure you will not need it:

```
python launcher_trove.py discard-previous
python launcher_trove.py discard-previous data-before-restore-<id>
```

The first lists it with its size. The second removes it; the exact name is the confirmation. It is refused while a restore is unfinished or running, while a database runs on that folder, and while a program holds a file in it. It cannot be undone.

**The restored database must be running when you give the command.** The folder of before may be the only other copy of your world, so the command first makes sure that the database in use is the restored world and is complete: the folder `data` is the one that restore built, MariaDB runs on it and answers, every table the restored world had is still there (XITrove's own tables included, if that world had them) and can be opened, and it is the world that restore made. The command does **not** start the database. So:

1. Start the launcher (it starts the database). Play once if you have not, and make sure the world is the one you want to keep.
2. With the launcher still open, give the command.

If it answers that the database is not running, did not answer, is not the folder that restore built, or is not complete: nothing was removed. Do not delete the folder by hand to get around it — if the database in use is missing or damaged, `data-before-restore-…` is your world (sections 6 and 8).

A new whole-world restore begins only after the folder of before is gone.

## 10. The database does not start

Signs: PLAY ends with "The database did not start", `status` says `database: does not answer` with no journal and no guard.

First, the ordinary causes: another MariaDB already on the port; a full disk; the newest `.err` file in `mariadb\data` usually names the reason. Do **not** act on a MariaDB message that tells you to remove a file from the data folder.

If it does not start and you have a backup made by the launcher (a `.sql` with its `.manifest.json`):

```
python launcher_trove.py restore-unstartable backups\<backup>.sql
```

This is a recovery path, not the usual restore. It:

- is refused unless nothing answers on the database's port, the database's own log shows a failed start, the data folder is this installation's game database with nothing else in it, and the backup is of the same world as the newest backup in `backups`;
- prints what it could **not** check — nothing in the old database could be read: accounts and rights beyond the game's own are not carried over; what was played since the backup is lost and could not be counted;
- then prints a code and stops. Run it again with `--confirm <code>` to go ahead.

It builds a new database folder from the backup, exchanges the folders, and keeps the database that did not start, unchanged, as `data-before-restore-<id>`. Keep that folder until you are sure nothing is needed from it; a specialist may still be able to read data out of it.

If it is refused, do not work around it. The refusal says what could not be established.

## 11. Other refusals at the start of a restore

Each leaves everything as it was.

| Message | What to do |
|---|---|
| The game servers are running | Close the game and the servers |
| A folder of an earlier whole-world restore is still there | Section 9 |
| This MariaDB also holds other databases / accounts the launcher did not make / rights the launcher did not give / roles | The restore would leave them behind, so it is not done. Move them elsewhere or remove them yourself if they are not needed, then restore |
| There is an administrator account MariaDB's installer does not make for this computer (root@…), or root@… is not set up the way the installer sets it up | The launcher does not remove or change it. If the computer was renamed after set-up, it is the account for the old name. Look first, as the database's administrator: `SELECT user, host FROM mysql.user;` and `SHOW GRANTS FOR 'root'@'<host>';`. Check that no program of yours logs in with it (anything that connects to this database with a host name rather than `localhost`). Only then remove it (`DROP USER 'root'@'<host>';`) and restore. If in doubt, leave it and do not restore |
| The game database carries a comment of its own | Note the comment, remove it (`ALTER DATABASE … COMMENT '';`), restore, set it again |
| XITrove's safety check could not be made (the database did not say where it keeps its data) | The operation was not done. Make sure the database runs and answers, then repeat it |
| XITrove's safety check could not be made: the database keeps its data in …, which this computer cannot look at | The database is not on this computer and uses XITrove. Backups, character loading and the unlock are then only done from the computer the database's folder is on |
| MariaDB also reads settings from … | An option file outside the data folder. Remove it or merge what is needed into `mariadb\data\my.ini` |
| The database folder is a link / not on a fixed disk / runs as a Windows service / on another computer | Not supported by the restore |
| Not enough free disk space | A restore needs room for a second database folder (about 150 MB plus the world) |
| That backup is not of this world / was made while the servers were running / is damaged | That backup cannot be restored. Use another |
| The backup could not be prepared | The new folder could not be built or did not pass its checks. Nothing was changed; the message says why |

## 12. Connection time-outs

If a statement's connection to the database cannot be opened in time, the launcher tries that connection up to two more times, only when nothing had been sent. A database that is not running, or a connection lost in the middle, is not retried.

## 13. "Start the world over", an open world's restore and an open world's update were refused

The kit has three ways of its own to replace the whole database in place: the launcher's "Start the world over", `launcher_world.py restore <copy>` (also used by itself when an open world's update is taken back), and the open world's update, whose way back is that restore. They drop the database and load it again without checking the result, without a new world epoch and without a folder of before.

For a world with XITrove history the restore and the update are refused before anything is changed, saved or dropped. History means: any trove account, stored stack, character token, transfer log row or audit record, or a world epoch. It counts when XITrove is switched off now and when the trove is empty. All three are also refused while a whole-world restore of XITrove's is unfinished or running, and when it cannot be established whether the world has history.

"Start the world over" works for a world with history (since 2026-12-07), the XITrove way:
- the trove and the squad mates' bags are erased with everything else;
- the copy of the world before is XITrove's own backup, `backups\db-before-erase-<time>.sql` with its `.manifest.json` (not the plain copy in `backups\world`);
- the new world gets an audit record `start-over` at once and, when it is complete, a new world epoch and a record `start-over-done` (the epoch is also in `backups\xitrove-epochs.log`).

To put the world before back: close the game, keep the launcher open (it keeps the database running), and run `python launcher_trove.py restore backups\db-before-erase-<time>.sql`. It reads the backup in beside the world, prints what would be lost and a code, and changes nothing; run it again with `--confirm <code>` to restore. It is the ordinary whole-world restore (sections 3 to 9 apply). That backup is accepted although the new world is not the world it was made of: the `start-over` record names its world and its SHA-256. If a start-over stops part way, the same command is the way back.

| What was refused | What to do |
|---|---|
| Putting the database back from a copy | Use XITrove's restore with a backup the launcher made (`backups\db-*.sql` with its manifest; CHARACTERS, Whole database makes one): `python launcher_trove.py restore backups\<file>.sql`. A copy from `backups\world` has no manifest and is not accepted by it |
| An update of an open world | Nothing was changed and that release is left alone. Update the world with the launcher's own window (UPDATE); it saves the database and never puts one back by itself |
| An update that was already in when this launcher arrived, and now cannot be taken back ("could not be taken back completely") | The world does not start by itself. The server and launcher files were put back, the database was not. Decide by hand: install the update again with the launcher's window, or restore a launcher backup with XITrove's restore. Then delete `backups\world\update\state.json` |
| Start the world over | Refused only for the reasons above other than history (an unfinished or running restore, a guard, folders of a restore, a history that cannot be established), or when its XITrove backup could not be made or the game servers run. Settle that first (`python launcher_trove.py status`), then start over again |

Do not empty XITrove's tables to get past the refusal.
