# Notes for AI agents

You can manage Deadlock mods for the user with `cli.py`. It does the same things as the window, through the same code in `core.py`. Run every command from the repo root with the venv's Python:

```powershell
.venv\Scripts\python cli.py --json <command> ...
```

If `.venv` doesn't exist yet, ask the user to run `run.bat` once, or run it yourself if they agree. Use `--json` and read the output. Errors come back as `{"error": "..."}` with exit code 1.

## Commands

| Command | What it does |
|---|---|
| `status` | Game folder, whether mod loading is on, whether Deadlock is running, whether vpkmerge is built, and any untracked files in `addons`. |
| `list` | Installed mods: `uid`, name, hero, on/off, pak slots, camera status. |
| `lookup <link or number>` | A GameBanana mod's details and its numbered files, with each file's virus-scan result. |
| `add <link or number> [--file N ...]` | Download, verify and turn on a GameBanana mod. If it has several files (colour variants, sound packs), pick them with `--file`. |
| `add-file <path> [--name X] [--hero Y]` | Add a `.vpk`, `.zip`, `.rar` or `.7z` the user already has. |
| `on <uid>` / `off <uid>` | Turn a mod on or off. |
| `remove <uid>` | Remove a mod. Its files are moved to a backup folder, not deleted. |
| `rename <uid> [--name X] [--hero Y]` | Fix a mod's name or hero. |
| `check-camera <uid>` / `check-camera --all` | Look for outdated camera attachments (the October 2026 "Violet" update broke many skins this way). |
| `fix-camera <uid>` / `fix-camera --all` | Repair them. `--all` only touches mods that need it. |
| `enable-loading` | Turn mod loading back on in `gameinfo.gi` after a Deadlock update resets it. A backup is made first. |
| `track <pakNN_dir.vpk ...> --name X [--hero Y]` | Start tracking files that are already in `addons`. |
| `set-game-dir <path>` | Point the app at `Deadlock\game\citadel` if it wasn't found. |

## How to help

**Adding a mod the user linked**

1. Run `status`. If `game_running` is true, ask the user to close Deadlock. Nothing can change while it runs. If `mod_loading_on` is false, run `enable-loading`.
2. Run `list`, so you don't add something that's already installed. Mods added before tracking was set up show up as `adopted-…`, with the GameBanana link in `source`.
3. Run `lookup <link>`. If there's more than one file, ask the user which ones they want, unless they already said (e.g. "the red one").
4. Run `add <link> --file N`.
5. Run `check-camera <uid>` on the new mod. If anything is stale and vpkmerge is built, offer `fix-camera <uid>`.

Links from deadlocker.net or other mirrors usually point back to a GameBanana page. Find the `gamebanana.com/mods/<number>` link and use that.

**"My camera is weird" or "the skin looks broken after an update"**

Run `check-camera --all`, then `fix-camera <uid>` for each stale mod, or `fix-camera --all`. If vpkmerge isn't built (`status` shows `vpkmerge: null`), tell the user. Building it needs Git and Rust: `powershell -ExecutionPolicy Bypass -File tools\build_vpkmerge.ps1`.

**"Mods stopped working after an update"**

Run `status`. If `mod_loading_on` is false, run `enable-loading`.

## Rules

- Don't work around an error from `cli.py`. These errors are the safety checks: a failed virus scan, a wrong checksum, a file in `addons` the app didn't put there, or the game running. Tell the user what it said.
- Don't copy, move or delete files in the game folder yourself. Use the commands above, so the app's records and hashes stay correct.
- Only add mods the user asked for. Cosmetic mods are client-side, but don't install anything that changes gameplay.
- `remove` is safe (files go to `%LOCALAPPDATA%\simple-deadlock-mod-manager\backups\removed\`), but still confirm with the user first.

## Working on the code

- Keep it small. All logic goes in `core.py`. `app.py` and `cli.py` only call into it.
- No new dependencies. The only one is Pillow, which is hash-pinned in `requirements.txt`.
- Run the tests with `.venv\Scripts\python -m unittest discover tests`.
