<p align="center">
  <img src="docs/banner.png" alt="Simple Deadlock Mod Manager" width="820">
</p>

<p align="center">
  <img alt="Python 3.12 to 3.14" src="https://img.shields.io/badge/python-3.12%20%E2%80%93%203.14-3776AB?logo=python&logoColor=white">
  <img alt="Windows" src="https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white">
  <img alt="One dependency" src="https://img.shields.io/badge/dependencies-1%20(Pillow%2C%20hash--pinned)-e8a33d">
  <img alt="No telemetry" src="https://img.shields.io/badge/telemetry-none-6cc489">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-8c93a1">
</p>

<p align="center">
  A small desktop app for installing, switching and repairing <b>Deadlock</b> skin mods.<br>
  A few small Python files you can read in one sitting. No accounts, no tracking, no auto-updates.
</p>

---

## Philosophy

**This project exists to be simple and easy to audit.** Mod managers run on your machine, write into your game folder and download files from the internet, so you should be able to check exactly what one does. Every decision in this repo follows from that:

- **Small enough to read.** All the logic is in [`core.py`](core.py). The window ([`app.py`](app.py)) and the command line ([`cli.py`](cli.py)) only call into `core.py`.
- **One dependency.** Pillow, for showing preview images. It's pinned to one version and checked against exact wheel hashes. Everything else is Python's standard library.
- **One kind of network call.** HTTPS to GameBanana only, and only when you add a mod. Redirects to any other host are blocked. No analytics, no accounts, no update checks.
- **Nothing is deleted.** Removing a mod moves its files to a backup folder. The app only takes files out of your `addons` folder that it put there itself, which it checks with SHA-256.
- **No prebuilt binaries.** The optional camera fix uses [vpkmerge](https://github.com/Slush97/vpkmerge), which you build from source at a pinned commit with the included script.
- **Features have to earn their place.** If something would double the code, it doesn't go in.

## Screenshots

<p align="center">
  <img src="docs/screenshot-main.png" alt="Main window: installed mods with hero, pak slot and camera status, and a preview of the selected skin" width="880">
</p>
<p align="center"><sub>Your mods at a glance: what's on, which pak slot it uses, and whether its camera attachments are up to date.</sub></p>

<p align="center">
  <img src="docs/screenshot-gamebanana.png" alt="Add from GameBanana dialog: mod preview, author and a list of downloadable files with their virus-scan result" width="720">
</p>
<p align="center"><sub>Add from GameBanana: paste a link, pick the files or colour variants you want, install.</sub></p>

## Features

| | |
|---|---|
| **Add from GameBanana** | Paste a mod link, see its preview and files, tick what you want. Each file must pass GameBanana's virus scan, and is checked against its listed size and MD5 before anything is installed. |
| **Add your own files** | `.vpk`, `.zip`, `.rar` or `.7z`. Only `.vpk` files are unpacked; nothing else in an archive is extracted. |
| **Turn mods on and off** | One click. The original files are kept, so turning a mod back on is instant and offline. |
| **Pak slots handled for you** | Mods keep their intended `pakNN` number when it's free, and get the next free one when two mods clash. |
| **Camera fix** | Deadlock's Violet update (October 2026) changed how hero camera attachments work, which broke many skins. *Fix camera* rewrites only those attachments with the game's own values, using vpkmerge. |
| **Mod loading switch** | Shows a banner when a Deadlock update resets `gameinfo.gi`, and turns mod loading back on (with a backup) in one click. |
| **Command line for scripts and AI agents** | Everything the window does, as `cli.py` commands with `--json` output. See [Using it with AI agents](#using-it-with-ai-agents). |
| **Track existing files** | Already have mods in `addons`? The app can start tracking them without moving anything. |

## Getting started

**You need:** Windows 10/11 and [Python](https://www.python.org/downloads/) 3.12, 3.13 or 3.14 (64-bit).

```powershell
git clone https://github.com/Dri-water/simple-deadlock-mod-manager.git
cd simple-deadlock-mod-manager
.\run.bat
```

The first run creates a `.venv` folder and installs Pillow from [`requirements.txt`](requirements.txt) with `--require-hashes`, so pip refuses any file that doesn't match. After that, `run.bat` just opens the app.

The app finds Deadlock through your Steam libraries. If it can't, click **Change…** and pick `Deadlock\game\citadel`.

### Optional: camera fix

The camera fix needs `vpkmerge.exe`, which you build yourself. You need [Git](https://git-scm.com/) and [Rust](https://rustup.rs/), then:

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_vpkmerge.ps1
```

The script clones vpkmerge at tag `v0.22.1`, refuses to build unless the commit is exactly `34ae913…`, builds it with `cargo build --locked`, and copies the result into the app's data folder. Nothing prebuilt is downloaded.

## Using it with AI agents

Coding agents like Claude Code or Codex can add and repair mods for you through [`cli.py`](cli.py), which runs the same code as the window. [`AGENTS.md`](AGENTS.md) tells them how. Ask in plain words, for example *"install https://gamebanana.com/mods/578524, the red one"* or *"my Haze camera is broken since the update, fix it"*.

```powershell
.venv\Scripts\python cli.py list
.venv\Scripts\python cli.py lookup https://gamebanana.com/mods/587643
.venv\Scripts\python cli.py add https://gamebanana.com/mods/587643 --file 4
.venv\Scripts\python cli.py check-camera --all
.venv\Scripts\python cli.py fix-camera --all
```

An agent gets no extra power this way. The same checks apply: GameBanana only, clean virus scan, matching size and MD5, nothing changes while the game runs, and nothing is deleted. There's no MCP server on purpose, because it would need another dependency, and agents can already run commands.

## How it works

```
%LOCALAPPDATA%\simple-deadlock-mod-manager\
├── state.json      your mod list: names, sources, pak slots, SHA-256 of placed files
├── store\          the original .vpk files of every mod, one folder each
├── downloads\      archives exactly as downloaded from GameBanana
├── previews\       cached preview images
├── backups\        gameinfo.gi backups and removed mods
└── tools\          vpkmerge.exe, if you built it
```

Turning a mod **on** copies its `.vpk` files from `store` into `Deadlock\game\citadel\addons` as `pakNN_dir.vpk` and records each copy's SHA-256. Turning it **off** deletes those copies, but only if they still match that hash. The originals in `store` are never touched.

**Fix camera** asks vpkmerge to compare the mod's models with the game's `pak01_dir.vpk`. If attachments such as `standing_pivot` are outdated, it writes a fixed copy next to the original, checks the fixed copy again, and only then swaps it into `addons`.

## Auditing this repo

| File | Lines | What it does |
|---|---:|---|
| [`core.py`](core.py) | ~640 | Everything: GameBanana lookups and downloads, archive checks, installing, pak slots, `gameinfo.gi`, camera fix. The rules it keeps are listed at the top. |
| [`app.py`](app.py) | ~640 | The Tkinter window and dialogs. No file or network code of its own. |
| [`cli.py`](cli.py) | ~230 | The command line. Like `app.py`, it only calls into `core.py`. |
| [`tests/`](tests) | ~290 | Tests against a fake Deadlock folder: path traversal, fake VPKs, slot clashes, refusing to touch foreign files, and more. |
| [`tools/build_vpkmerge.ps1`](tools/build_vpkmerge.ps1) | ~60 | Builds vpkmerge from source at a pinned commit. |
| [`run.bat`](run.bat), [`requirements.txt`](requirements.txt) | ~25 | Launcher and the one hash-pinned dependency. |
| [`tools/make_assets.py`](tools/make_assets.py), [`tools/screenshots.py`](tools/screenshots.py) | ~140 | Draws the icon and banner, and captures the README screenshots. Not used by the app. |

Some quick checks you can run yourself:

```powershell
# Every place that can open a network connection (expect only _http_get in core.py)
Select-String -Path *.py -Pattern "urlopen|_opener|socket|http\.client"

# Every program the app can start: core.py's _run (tar.exe, tasklist.exe, vpkmerge.exe),
# plus app.py opening a mod page in your browser and the addons folder in Explorer

Select-String -Path *.py -Pattern "subprocess|os\.startfile|webbrowser"

# Run the tests (add $env:SDMM_NETWORK_TESTS='1' to include a real GameBanana lookup)
.\.venv\Scripts\python -m unittest discover tests
```

## FAQ

**Can other players see my skins?**
No. Skin mods only change what your own game shows.

**Can mods get me banned?**
Cosmetic mods are widely used and client-side, but this isn't an official Valve feature. Use them at your own risk, and never install mods that change gameplay.

**A Deadlock update turned my mods off.**
Big updates often replace `gameinfo.gi`. The app shows a banner when that happens; click **Turn on mod loading**.

**Why no GameBanana "1-Click Install" support?**
That needs a custom URL handler registered in Windows, which lets websites start the app. Pasting a link keeps the app from being started by anything but you.

**Why not use Deadlock Mod Manager?**
It's a capable, actively developed project with many more features (accounts, a plugin system, auto-updates, Discord integration). This project is for people who would rather have fewer features and be able to read every line.

## Credits

- [vpkmerge](https://github.com/Slush97/vpkmerge) by Slush97 (MIT) does the camera-attachment repair.
- [GameBanana](https://gamebanana.com/games/20948) hosts the mods. All mods belong to their authors.
- Not affiliated with or endorsed by Valve. Deadlock is a trademark of Valve Corporation.

## License

[MIT](LICENSE)
