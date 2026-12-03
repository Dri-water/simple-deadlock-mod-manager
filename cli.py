"""Command-line front end, for scripts and AI agents. See AGENTS.md.

    .venv\\Scripts\\python cli.py --help

Like app.py, this only calls into core.py. It has no file or network code of
its own, so every rule listed at the top of core.py applies here too.
Add --json before the command to get machine-readable output.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import core


def mod_summary(mod: dict) -> dict:
    return {
        "uid": mod["uid"],
        "name": mod["name"],
        "hero": mod["hero"],
        "enabled": mod["enabled"],
        "slots": [p["slot"] for p in mod["paks"]],
        "camera": [p.get("camera", "unknown") for p in mod["paks"]],
        "source": mod["source"].get("page") or mod["source"].get("file", ""),
    }


def paks(mod: dict) -> str:
    return ",".join(f"pak{s:02d}" for s in mod["slots"] if s is not None) or "-"


def file_summary(i: int, f: dict) -> dict:
    return {"index": i, "name": f["name"], "size": f["size"], "scan": f["scan"],
            "description": f["description"] or f["version"]}


# -- commands --------------------------------------------------------------
# Each returns (data for --json, text for people).

def cmd_status(mgr: core.Manager, a) -> tuple:
    game = mgr.state["game_dir"] or None
    data = {
        "game_dir": game,
        "mod_loading_on": bool(game) and core.gameinfo_ready(mgr.citadel),
        "game_running": core.game_running(),
        "vpkmerge": str(mgr.vpkmerge() or "") or None,
        "mods": len(mgr.mods),
        "enabled": sum(m["enabled"] for m in mgr.mods),
        "untracked_addons": [f.name for f in mgr.untracked_addons()] if game else [],
        "data_dir": str(core.DATA_DIR),
    }
    text = "\n".join(f"{k:18} {v}" for k, v in data.items())
    return data, text


def cmd_list(mgr: core.Manager, a) -> tuple:
    rows = [mod_summary(m) for m in mgr.mods]
    lines = [f"{'ON' if r['enabled'] else '  '}  {r['uid']:24} {r['hero']:12} "
             f"{paks(r):12} "
             f"{'/'.join(r['camera']):10} {r['name']}" for r in rows]
    return rows, "\n".join(lines) or "No mods installed."


def cmd_lookup(mgr: core.Manager, a) -> tuple:
    info = core.gamebanana_mod(core.parse_gamebanana_ref(a.ref))
    files = [file_summary(i, f) for i, f in enumerate(info["files"])]
    data = {k: info[k] for k in ("id", "name", "hero", "author", "page")} | {"files": files}
    lines = [f"{info['name']}  ({info['hero']}, by {info['author']})", info["page"], ""]
    lines += [f"  [{f['index']}] {f['name']:40} {f['size'] / 1e6:7.1f} MB  scan={f['scan']:8} {f['description']}"
              for f in files]
    return data, "\n".join(lines)


def cmd_add(mgr: core.Manager, a) -> tuple:
    info = core.gamebanana_mod(core.parse_gamebanana_ref(a.ref))
    files = info["files"]
    if a.file is None:
        if len(files) != 1:
            listing = "\n".join(f"  [{i}] {f['name']} ({f['description'] or f['version'] or 'no description'})"
                                for i, f in enumerate(files))
            raise core.ModError(f"This mod has {len(files)} files. Pick one or more with --file:\n{listing}")
        picks = [0]
    else:
        picks = a.file
    for i in picks:
        if not 0 <= i < len(files):
            raise core.ModError(f"There is no file [{i}]. Run 'lookup' to see the list.")
    added = [mod_summary(mgr.install_from_gamebanana(info, files[i], progress=lambda m: print(m, file=sys.stderr)))
             for i in picks]
    return added, "\n".join(f"Added and turned on: {m['name']} [{m['uid']}] {paks(m)}" for m in added)


def cmd_add_file(mgr: core.Manager, a) -> tuple:
    path = Path(a.path)
    mod = mod_summary(mgr.install_from_file(path, a.name or path.stem, a.hero))
    return mod, f"Added and turned on: {mod['name']} [{mod['uid']}] {paks(mod)}"


def cmd_on(mgr: core.Manager, a) -> tuple:
    mgr.enable(a.uid)
    mod = mod_summary(mgr.get(a.uid))
    return mod, f"On: {mod['name']} {paks(mod)}"


def cmd_off(mgr: core.Manager, a) -> tuple:
    mgr.disable(a.uid)
    mod = mod_summary(mgr.get(a.uid))
    return mod, f"Off: {mod['name']}"


def cmd_remove(mgr: core.Manager, a) -> tuple:
    name = mgr.get(a.uid)["name"]
    backup = mgr.remove(a.uid)
    return {"uid": a.uid, "backup": str(backup)}, f"Removed {name}. Its files were moved to {backup}"


def cmd_rename(mgr: core.Manager, a) -> tuple:
    mod = mgr.get(a.uid)
    mgr.rename(a.uid, a.name if a.name is not None else mod["name"], a.hero if a.hero is not None else mod["hero"])
    mod = mod_summary(mgr.get(a.uid))
    return mod, f"Now: {mod['name']} ({mod['hero']})"


def _targets(mgr: core.Manager, a) -> list[str]:
    if a.all:
        return [m["uid"] for m in mgr.mods]
    if not a.uid:
        raise core.ModError("Give a mod id, or --all.")
    mgr.get(a.uid)
    return [a.uid]


def cmd_check_camera(mgr: core.Manager, a) -> tuple:
    results = []
    for uid in _targets(mgr, a):
        stale = mgr.check_camera(uid)
        results.append({"uid": uid, "name": mgr.get(uid)["name"], "stale": len(stale), "details": stale})
    text = "\n".join(f"{'STALE' if r['stale'] else 'ok':6} {r['uid']:24} {r['name']}" for r in results)
    return results, text or "No mods installed."


def cmd_fix_camera(mgr: core.Manager, a) -> tuple:
    results = []
    for uid in _targets(mgr, a):
        if a.all and not mgr.check_camera(uid):
            continue
        results.append({"uid": uid, "name": mgr.get(uid)["name"], "fixed": mgr.fix_camera(uid)})
    text = "\n".join(f"Fixed {r['fixed']} file(s) in {r['name']}" for r in results)
    return results, text or "Nothing needed fixing."


def cmd_enable_loading(mgr: core.Manager, a) -> tuple:
    backup = core.patch_gameinfo(mgr.citadel)
    text = f"Mod loading turned on. Backup: {backup}" if backup else "Mod loading was already on."
    return {"changed": bool(backup), "backup": str(backup) if backup else None}, text


def cmd_track(mgr: core.Manager, a) -> tuple:
    untracked = {f.name.lower(): f for f in mgr.untracked_addons()}
    files = []
    for name in a.files:
        f = untracked.get(Path(name).name.lower())
        if not f:
            raise core.ModError(f"{name} isn't an untracked file in addons. Run 'status' to see them.")
        files.append(f)
    mod = mod_summary(mgr.adopt(files, a.name, a.hero))
    return mod, f"Now tracking {mod['name']} [{mod['uid']}] {paks(mod)}"


def cmd_set_game_dir(mgr: core.Manager, a) -> tuple:
    mgr.set_game_dir(Path(a.path))
    return {"game_dir": mgr.state["game_dir"]}, f"Game folder: {mgr.state['game_dir']}"


# -- argument parsing ------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cli.py", description="Simple Deadlock Mod Manager, from the command line.")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, func, help_text):
        sp = sub.add_parser(name, help=help_text, description=help_text)
        sp.set_defaults(func=func)
        return sp

    add("status", cmd_status, "game folder, mod loading, vpkmerge and untracked files")
    add("list", cmd_list, "installed mods")
    add("lookup", cmd_lookup, "show a GameBanana mod and its numbered files").add_argument("ref", help="link or mod number")
    sp = add("add", cmd_add, "download a GameBanana mod, check it and turn it on")
    sp.add_argument("ref", help="link or mod number")
    sp.add_argument("--file", type=int, nargs="+", metavar="N", help="file number(s) from 'lookup'")
    sp = add("add-file", cmd_add_file, "add a .vpk/.zip/.rar/.7z you already have")
    sp.add_argument("path")
    sp.add_argument("--name", default="")
    sp.add_argument("--hero", default="")
    for name, func, text in (("on", cmd_on, "turn a mod on"), ("off", cmd_off, "turn a mod off"),
                             ("remove", cmd_remove, "remove a mod (its files are moved to backups)")):
        add(name, func, text).add_argument("uid", help="mod id from 'list'")
    sp = add("rename", cmd_rename, "change a mod's name or hero")
    sp.add_argument("uid")
    sp.add_argument("--name")
    sp.add_argument("--hero")
    for name, func, text in (("check-camera", cmd_check_camera, "check for outdated camera attachments"),
                             ("fix-camera", cmd_fix_camera, "fix outdated camera attachments (needs vpkmerge)")):
        sp = add(name, func, text)
        sp.add_argument("uid", nargs="?")
        sp.add_argument("--all", action="store_true", help="every installed mod")
    add("enable-loading", cmd_enable_loading, "turn on mod loading in gameinfo.gi (backs it up first)")
    sp = add("track", cmd_track, "start tracking .vpk files already in addons")
    sp.add_argument("files", nargs="+", help="e.g. pak09_dir.vpk")
    sp.add_argument("--name", required=True)
    sp.add_argument("--hero", default="")
    add("set-game-dir", cmd_set_game_dir, "point the app at Deadlock\\game\\citadel").add_argument("path")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # mod names can hold any character
        stream.reconfigure(encoding="utf-8", errors="replace")
    a = build_parser().parse_args(argv)
    try:
        data, text = a.func(core.Manager(), a)
    except (core.ModError, OSError) as e:
        print(json.dumps({"error": str(e)}) if a.json else f"Error: {e}", file=sys.stdout if a.json else sys.stderr)
        return 1
    print(json.dumps(data, indent=2) if a.json else text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
