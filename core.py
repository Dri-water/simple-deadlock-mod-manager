"""Everything the app does, with no GUI code.

If you want to audit this project, this is the file to read. app.py only
draws the window and calls the functions here.

Rules this file keeps:
  * Network: only _http_get() opens connections. It allows HTTPS only, and only
    to the GameBanana hosts in ALLOWED_HOSTS (redirects are checked too).
    It is called only when you add a mod from GameBanana.
  * Files: it writes only to the Deadlock "addons" folder, gameinfo.gi (after
    backing it up), and its own data folder (DATA_DIR).
  * It never deletes your files. "Remove" moves a mod's files to a backup
    folder, and it only takes files out of "addons" that it put there itself
    (checked by SHA-256).
  * Programs it runs: Windows' own tar.exe (to list/unpack archives),
    tasklist.exe (to see if Deadlock is running) and, for the camera fix,
    vpkmerge.exe that you build yourself from source (tools/build_vpkmerge.ps1).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

APP_NAME = "simple-deadlock-mod-manager"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
STATE_FILE = DATA_DIR / "state.json"
STORE_DIR = DATA_DIR / "store"          # one folder per installed mod: the original .vpk files
DOWNLOAD_DIR = DATA_DIR / "downloads"   # archives as downloaded from GameBanana
PREVIEW_DIR = DATA_DIR / "previews"     # cached preview images
BACKUP_DIR = DATA_DIR / "backups"       # gameinfo.gi backups and removed mods
VPKMERGE_DEFAULT = DATA_DIR / "tools" / "vpkmerge.exe"

ALLOWED_HOSTS = {"gamebanana.com", "files.gamebanana.com", "images.gamebanana.com"}
USER_AGENT = APP_NAME
GB_DEADLOCK_GAME_ID = 20948
MAX_JSON_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024

SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
TAR_EXE = SYSTEM32 / "tar.exe"
TASKLIST_EXE = SYSTEM32 / "tasklist.exe"
GAME_PROCESS = "project8.exe"  # Deadlock's executable name

VPK_MAGIC = b"\x34\x12\xaa\x55"
PAK_RE = re.compile(r"^pak(\d{2})_dir\.vpk$", re.IGNORECASE)
CHUNK_RE = re.compile(r"_\d{3}\.vpk$", re.IGNORECASE)


class ModError(Exception):
    """A problem worth showing to the user as-is."""


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _hash_file(path: Path, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(name: str) -> str:
    """A plain file name: no folders, only letters, digits, dot, dash, underscore."""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(name.replace("\\", "/")))
    if name in ("", ".", ".."):
        raise ModError(f"Bad file name: {name!r}")
    return name


def _stamp() -> str:
    return time.strftime("%Y-%m-%d_%H%M%S")


def _run(args: list, check: bool = True) -> str:
    """Run a program without a console window and return stdout + stderr."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run([str(a) for a in args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=flags)
    out = (p.stdout or "") + (p.stderr or "")
    if check and p.returncode != 0:
        raise ModError(f"{Path(str(args[0])).name} failed:\n{out.strip()[-800:]}")
    return out


def is_vpk(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(4) == VPK_MAGIC


def game_running() -> bool:
    out = _run([TASKLIST_EXE, "/FI", f"IMAGENAME eq {GAME_PROCESS}", "/NH"], check=False)
    return GAME_PROCESS in out.lower()


# --------------------------------------------------------------------------
# Network (GameBanana only)
# --------------------------------------------------------------------------

def _check_url(url: str) -> None:
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS:
        raise ModError(f"Blocked a connection to {url}\nOnly HTTPS GameBanana addresses are allowed.")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirects())


def _http_get(url: str, limit: int, dest: Path | None = None):
    """GET a GameBanana URL. Returns bytes, or writes to dest and returns the size."""
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _opener.open(req, timeout=60) as r:
        _check_url(r.geturl())
        if dest is None:
            data = r.read(limit + 1)
            if len(data) > limit:
                raise ModError(f"Response from {url} is too large.")
            return data
        total = 0
        try:
            with open(dest, "wb") as f:
                while chunk := r.read(1 << 20):
                    total += len(chunk)
                    if total > limit:
                        raise ModError("Download is larger than the 2 GB limit.")
                    f.write(chunk)
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return total


def parse_gamebanana_ref(text: str) -> int:
    """Accept '587643' or 'https://gamebanana.com/mods/587643'."""
    text = text.strip()
    if text.isdigit():
        return int(text)
    m = re.search(r"gamebanana\.com/mods/(\d+)", text)
    if not m:
        raise ModError("Paste a GameBanana mod link (gamebanana.com/mods/<number>) or just the number.")
    return int(m.group(1))


def gamebanana_mod(mod_id: int) -> dict:
    """Fetch a mod's public details: name, hero, author, files and preview images."""
    raw = _http_get(f"https://gamebanana.com/apiv11/Mod/{int(mod_id)}/ProfilePage", MAX_JSON_BYTES)
    data = json.loads(raw)
    if (data.get("_aGame") or {}).get("_idRow") != GB_DEADLOCK_GAME_ID:
        raise ModError("That GameBanana mod isn't a Deadlock mod.")
    if data.get("_bIsWithheld") or data.get("_bIsTrashed"):
        raise ModError("GameBanana has withheld or removed this mod.")
    files = []
    for f in data.get("_aFiles") or []:
        files.append({
            "id": f.get("_idRow"),
            "name": f.get("_sFile", ""),
            "size": f.get("_nFilesize", 0),
            "md5": (f.get("_sMd5Checksum") or "").lower(),
            "scan": f.get("_sAvResult", "unknown"),
            "version": f.get("_sVersion") or "",
            "description": f.get("_sDescription") or "",
            "url": f.get("_sDownloadUrl", ""),
        })
    images = []
    for im in (data.get("_aPreviewMedia") or {}).get("_aImages") or []:
        name = im.get("_sFile530") or im.get("_sFile")
        if im.get("_sBaseUrl") and name:
            images.append(f"{im['_sBaseUrl']}/{name}")
    return {
        "id": int(mod_id),
        "name": data.get("_sName", f"GameBanana mod {mod_id}"),
        "hero": (data.get("_aCategory") or {}).get("_sName", ""),
        "author": (data.get("_aSubmitter") or {}).get("_sName", ""),
        "page": f"https://gamebanana.com/mods/{int(mod_id)}",
        "updated": data.get("_tsDateUpdated") or data.get("_tsDateModified") or 0,
        "files": files,
        "images": images,
    }


def fetch_preview(url: str) -> Path:
    """Download a preview image once and keep it in PREVIEW_DIR."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    path = PREVIEW_DIR / _safe_name(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
    if not path.exists():
        part = path.with_name(path.name + ".part")
        _http_get(url, MAX_IMAGE_BYTES, part)
        os.replace(part, path)
    return path


def download_gamebanana_file(mod_id: int, f: dict) -> Path:
    """Download one file and check it against what GameBanana says it should be."""
    if f["scan"] != "clean":
        raise ModError(f"GameBanana's virus scan for {f['name']} says '{f['scan']}', not 'clean'. Not downloading it.")
    folder = DOWNLOAD_DIR / str(int(mod_id))
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / _safe_name(f["name"])
    part = dest.with_name(dest.name + ".part")
    size = _http_get(f["url"], MAX_DOWNLOAD_BYTES, part)
    try:
        if size != f["size"]:
            raise ModError(f"{f['name']}: got {size} bytes, GameBanana lists {f['size']}.")
        if f["md5"] and _hash_file(part, "md5") != f["md5"]:
            raise ModError(f"{f['name']}: checksum doesn't match GameBanana's. The file may be corrupt or tampered with.")
    except ModError:
        part.unlink(missing_ok=True)
        raise
    os.replace(part, dest)
    return dest


# --------------------------------------------------------------------------
# Archives
# --------------------------------------------------------------------------

def extract_vpks(archive: Path, out_dir: Path) -> list[Path]:
    """Take only the .vpk files out of a .zip/.rar/.7z (or accept a bare .vpk).

    Nothing else in the archive is unpacked. Paths that try to escape the
    folder, multi-part VPKs and files that aren't real VPKs are refused.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    if archive.suffix.lower() == ".vpk":
        if not is_vpk(archive):
            raise ModError(f"{archive.name} isn't a valid VPK file.")
        dst = out_dir / _safe_name(archive.name)
        shutil.copy2(archive, dst)
        return [dst]

    listing = _run([TAR_EXE, "-tf", archive])
    members = []
    for line in listing.splitlines():
        name = line.strip()
        if not name or name.endswith("/"):
            continue
        norm = name.replace("\\", "/")
        if norm.startswith("/") or ":" in norm or ".." in norm.split("/"):
            raise ModError(f"The archive contains an unsafe path, refusing it: {name}")
        if norm.lower().endswith(".vpk"):
            if CHUNK_RE.search(norm):
                raise ModError("This mod is a multi-part VPK (pakXX_000.vpk). That isn't supported.")
            members.append(name)
    if not members:
        raise ModError("No .vpk files found in the archive.")
    names = [Path(m.replace("\\", "/")).name.lower() for m in members]
    if len(set(names)) != len(names):
        raise ModError("The archive has several .vpk files with the same name (probably variants in "
                       "sub-folders). Unpack it yourself and add the one you want with 'Add file'.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    result = []
    with tempfile.TemporaryDirectory(dir=DATA_DIR) as tmp:
        _run([TAR_EXE, "-xf", archive, "-C", tmp, *members])
        for m in members:
            src = Path(tmp) / m.replace("\\", "/")
            if src.is_symlink() or not src.is_file():
                raise ModError(f"{m} didn't unpack as a normal file.")
            if not is_vpk(src):
                raise ModError(f"{m} isn't a valid VPK file.")
            dst = out_dir / _safe_name(src.name)
            shutil.move(str(src), dst)
            result.append(dst)
    return result


# --------------------------------------------------------------------------
# Finding Deadlock and enabling mod loading
# --------------------------------------------------------------------------

def detect_game_dir() -> Path | None:
    """Find Deadlock's game/citadel folder in your Steam libraries."""
    libraries = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            libraries.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        libraries.append(Path(r"C:\Program Files (x86)\Steam"))
    vdf = libraries[0] / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace")):
            libraries.append(Path(m.group(1).replace("\\\\", "\\")))
    for lib in libraries:
        citadel = lib / "steamapps" / "common" / "Deadlock" / "game" / "citadel"
        if (citadel / "gameinfo.gi").exists():
            return citadel
    return None


def gameinfo_ready(citadel: Path) -> bool:
    text = (citadel / "gameinfo.gi").read_text(encoding="utf-8", errors="replace")
    return re.search(r"^\s*Game\s+citadel/addons\s*$", text, re.MULTILINE) is not None


def patch_gameinfo(citadel: Path) -> Path | None:
    """Add the 'addons' search path to gameinfo.gi so Deadlock loads mods.

    Backs the file up first. Big Deadlock updates replace gameinfo.gi, so this
    may need doing again after one. Returns the backup path, or None if the
    file was already set up.
    """
    gi = citadel / "gameinfo.gi"
    with open(gi, encoding="utf-8", newline="") as f:
        text = f.read()
    if gameinfo_ready(citadel):
        return None
    m = re.search(r"^([ \t]*)Game[ \t]+citadel[ \t]*\r?\n[ \t]*Game[ \t]+core\b", text, re.MULTILINE)
    if not m:
        raise ModError("Couldn't find the 'Game citadel / Game core' lines in gameinfo.gi to patch.")
    indent, nl = m.group(1), ("\r\n" if "\r\n" in text else "\n")
    insert = (f"{indent}Mod\t\t\t\t\tcitadel{nl}"
              f"{indent}Write\t\t\t\tcitadel{nl}"
              f"{indent}Game\t\t\t\tcitadel/addons{nl}")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"gameinfo.gi.{_stamp()}"
    shutil.copy2(gi, backup)
    with open(gi, "w", encoding="utf-8", newline="") as f:
        f.write(text[:m.start()] + insert + text[m.start():])
    return backup


# --------------------------------------------------------------------------
# The mod list
# --------------------------------------------------------------------------
#
# state.json holds one record per mod:
#   {"uid", "name", "hero", "enabled", "preview" (local image path or ""),
#    "source": {"type": "gamebanana"|"file"|"adopted", "mod_id", "file", "page"},
#    "paks": [{"file": name in the mod's store folder, "slot": NN in addons,
#              "sha256": hash of the copy placed in addons,
#              "healed": bool, "camera": "unknown"|"ok"|"stale"|"fixed"}]}

class Manager:
    def __init__(self) -> None:
        self.state = {"version": 1, "game_dir": "", "vpkmerge": "", "mods": []}
        if STATE_FILE.exists():
            self.state.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))
        if not self.state["game_dir"]:
            found = detect_game_dir()
            if found:
                self.state["game_dir"] = str(found)
                self.save()

    # -- basics ------------------------------------------------------------

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_name(STATE_FILE.name + ".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_FILE)

    @property
    def mods(self) -> list[dict]:
        return self.state["mods"]

    @property
    def citadel(self) -> Path:
        if not self.state["game_dir"]:
            raise ModError("Deadlock's folder isn't set. Use 'Changeâ€¦' to pick game\\citadel.")
        return Path(self.state["game_dir"])

    @property
    def addons(self) -> Path:
        return self.citadel / "addons"

    @property
    def base_pak(self) -> Path:
        """The game's own main pak, which vpkmerge compares mods against."""
        return self.citadel / "pak01_dir.vpk"

    def set_game_dir(self, path: Path) -> None:
        path = Path(path)
        if path.name.lower() != "citadel" and (path / "game" / "citadel").exists():
            path = path / "game" / "citadel"
        if not (path / "gameinfo.gi").exists():
            raise ModError("That folder has no gameinfo.gi. Pick Deadlock\\game\\citadel.")
        self.state["game_dir"] = str(path)
        self.save()

    def vpkmerge(self) -> Path | None:
        p = Path(self.state.get("vpkmerge") or VPKMERGE_DEFAULT)
        return p if p.exists() else None

    def get(self, uid: str) -> dict:
        for mod in self.mods:
            if mod["uid"] == uid:
                return mod
        raise ModError(f"No mod with id {uid}.")

    def _store(self, mod: dict) -> Path:
        return STORE_DIR / mod["uid"]

    def _source_file(self, mod: dict, pak: dict) -> Path:
        """The file that goes into addons: the healed copy if there is one."""
        folder = self._store(mod)
        healed = folder / "healed" / pak["file"]
        return healed if pak.get("healed") and healed.exists() else folder / pak["file"]

    def _require_game_closed(self) -> None:
        if game_running():
            raise ModError("Deadlock is running. Close it first, because it locks the mod files.")

    def _used_slots(self) -> set[int]:
        used = set()
        if self.addons.exists():
            for f in self.addons.iterdir():
                m = PAK_RE.match(f.name)
                if m:
                    used.add(int(m.group(1)))
        return used

    # -- adding ------------------------------------------------------------

    def _add(self, uid: str, name: str, hero: str, source: dict,
             vpks: list[Path], preview: str = "", enable: bool = True) -> dict:
        if any(m["uid"] == uid for m in self.mods):
            raise ModError(f"'{name}' is already installed.")
        mod = {"uid": uid, "name": name, "hero": hero, "enabled": False, "preview": preview,
               "source": source, "added": _stamp(),
               "paks": [{"file": p.name, "slot": None, "sha256": None,
                         "healed": False, "camera": "unknown"} for p in vpks]}
        self.mods.append(mod)
        self.save()
        if enable:
            self.enable(uid)
        return mod

    def install_from_gamebanana(self, info: dict, f: dict, progress=lambda msg: None) -> dict:
        """Download one file of a GameBanana mod, unpack its .vpk files and enable it."""
        self._require_game_closed()
        uid = f"gb{info['id']}-{f['id']}"
        if any(m["uid"] == uid for m in self.mods):
            raise ModError(f"{f['name']} is already installed.")
        progress(f"Downloading {f['name']}â€¦")
        archive = download_gamebanana_file(info["id"], f)
        progress(f"Unpacking {f['name']}â€¦")
        store = STORE_DIR / uid
        vpks = extract_vpks(archive, store)
        preview = ""
        if info["images"]:
            try:
                preview = str(fetch_preview(info["images"][0]))
            except (OSError, ModError):
                preview = ""
        label = f["description"].strip() or Path(f["name"]).stem
        name = info["name"] if len(info["files"]) == 1 else f"{info['name']} ({label})"
        source = {"type": "gamebanana", "mod_id": info["id"], "file": f["name"],
                  "file_id": f["id"], "md5": f["md5"], "page": info["page"], "author": info["author"]}
        return self._add(uid, name, info["hero"], source, vpks, preview)

    def install_from_file(self, path: Path, name: str, hero: str = "") -> dict:
        """Add a .vpk or an archive you downloaded yourself."""
        self._require_game_closed()
        path = Path(path)
        uid = f"file-{_hash_file(path)[:12]}"
        if any(m["uid"] == uid for m in self.mods):
            raise ModError(f"{path.name} is already installed.")
        vpks = extract_vpks(path, STORE_DIR / uid)
        return self._add(uid, name, hero, {"type": "file", "file": path.name}, vpks)

    def untracked_addons(self) -> list[Path]:
        """pakNN_dir.vpk files in addons that this app didn't put there."""
        ours = {p["slot"] for m in self.mods if m["enabled"] for p in m["paks"]}
        if not self.addons.exists():
            return []
        return sorted(f for f in self.addons.iterdir()
                      if PAK_RE.match(f.name) and int(PAK_RE.match(f.name).group(1)) not in ours)

    def adopt(self, files: list[Path], name: str, hero: str = "", source: dict | None = None,
              preview: str = "") -> dict:
        """Start tracking mod files that are already in addons, leaving them where they are."""
        files = [Path(f) for f in files]
        uid = "adopted-" + hashlib.sha256("".join(_hash_file(f) for f in files).encode()).hexdigest()[:12]
        store = STORE_DIR / uid
        store.mkdir(parents=True, exist_ok=True)
        paks = []
        for f in files:
            if f.parent != self.addons or not PAK_RE.match(f.name):
                raise ModError(f"{f} isn't a pakNN_dir.vpk file in the addons folder.")
            if not is_vpk(f):
                raise ModError(f"{f.name} isn't a valid VPK file.")
            shutil.copy2(f, store / f.name)
            paks.append({"file": f.name, "slot": int(PAK_RE.match(f.name).group(1)),
                         "sha256": _hash_file(f), "healed": False, "camera": "unknown"})
        mod = {"uid": uid, "name": name, "hero": hero, "enabled": True, "preview": preview,
               "source": source or {"type": "adopted"}, "added": _stamp(), "paks": paks}
        self.mods.append(mod)
        self.save()
        return mod

    def rename(self, uid: str, name: str, hero: str) -> None:
        mod = self.get(uid)
        mod["name"], mod["hero"] = name.strip() or mod["name"], hero.strip()
        self.save()

    # -- on / off / remove ---------------------------------------------------

    def enable(self, uid: str) -> None:
        mod = self.get(uid)
        if mod["enabled"]:
            return
        self._require_game_closed()
        self.addons.mkdir(exist_ok=True)
        used = self._used_slots()
        placed = []
        try:
            for pak in mod["paks"]:
                m = PAK_RE.match(pak["file"])
                wanted = pak.get("slot") or (int(m.group(1)) if m else None)
                if not wanted or wanted in used:
                    wanted = next((n for n in range(1, 100) if n not in used), None)
                    if wanted is None:
                        raise ModError("All 99 pak slots in addons are taken.")
                dst = self.addons / f"pak{wanted:02d}_dir.vpk"
                shutil.copy2(self._source_file(mod, pak), dst)
                placed.append(dst)
                used.add(wanted)
                pak["slot"], pak["sha256"] = wanted, _hash_file(dst)
        except BaseException:
            for p in placed:
                p.unlink(missing_ok=True)
            raise
        mod["enabled"] = True
        self.save()

    def disable(self, uid: str) -> None:
        mod = self.get(uid)
        if not mod["enabled"]:
            return
        self._require_game_closed()
        for pak in mod["paks"]:
            dst = self.addons / f"pak{pak['slot']:02d}_dir.vpk"
            if dst.exists():
                if _hash_file(dst) != pak["sha256"]:
                    raise ModError(f"{dst.name} in addons isn't the file this app put there, so it won't touch it.")
                dst.unlink()
        mod["enabled"] = False
        self.save()

    def remove(self, uid: str) -> Path:
        """Turn the mod off and move its files to the backups folder. Returns that folder."""
        mod = self.get(uid)
        self.disable(uid)
        dest = BACKUP_DIR / "removed" / f"{_stamp()}_{uid}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if self._store(mod).exists():
            shutil.move(str(self._store(mod)), dest)
        self.mods.remove(mod)
        self.save()
        return dest

    # -- camera fix (vpkmerge) ------------------------------------------------

    def _vpkmerge_check(self, exe: Path, paths: list[Path]) -> dict[str, list[str]]:
        """Map each file to its list of stale model lines (empty = fine)."""
        out = _run([exe, "attachments", "check", "--base", self.base_pak, *paths], check=False)
        result: dict[str, list[str]] = {}
        current = None
        for line in out.splitlines():
            if not line.strip():
                continue
            if not line[0].isspace():
                current = line.strip()
                result.setdefault(current, [])
            elif current and "stale:" in line:
                result[current].append(line.strip())
            elif current and line.strip().startswith("error:"):
                raise ModError(f"vpkmerge couldn't read {Path(current).name}: {line.strip()}")
        return result

    def check_camera(self, uid: str) -> list[str]:
        """Ask vpkmerge whether this mod's models have outdated camera attachments."""
        exe = self.vpkmerge()
        if not exe:
            raise ModError("vpkmerge.exe isn't set up. Run tools\\build_vpkmerge.ps1 once (see README).")
        mod = self.get(uid)
        paths = [self._source_file(mod, p) for p in mod["paks"]]
        report = self._vpkmerge_check(exe, paths)
        stale_lines = []
        for pak, path in zip(mod["paks"], paths):
            stale = report.get(str(path), [])
            stale_lines += stale
            pak["camera"] = "stale" if stale else ("fixed" if pak.get("healed") else "ok")
        self.save()
        return stale_lines

    def fix_camera(self, uid: str) -> int:
        """Rewrite outdated camera attachments with the game's own values. Returns models fixed."""
        exe = self.vpkmerge()
        if not exe:
            raise ModError("vpkmerge.exe isn't set up. Run tools\\build_vpkmerge.ps1 once (see README).")
        self._require_game_closed()
        mod = self.get(uid)
        self.check_camera(uid)
        fixed = 0
        for pak in mod["paks"]:
            if pak["camera"] != "stale":
                continue
            original = self._store(mod) / pak["file"]
            healed = self._store(mod) / "healed" / pak["file"]
            healed.parent.mkdir(exist_ok=True)
            healed.unlink(missing_ok=True)
            _run([exe, "attachments", "heal", "--base", self.base_pak,
                  original, "--output", healed])
            if not healed.exists() or not is_vpk(healed) or self._vpkmerge_check(exe, [healed]).get(str(healed)):
                healed.unlink(missing_ok=True)
                raise ModError(f"The fixed copy of {pak['file']} still didn't check out, so nothing was changed.")
            if mod["enabled"]:
                dst = self.addons / f"pak{pak['slot']:02d}_dir.vpk"
                if dst.exists() and _hash_file(dst) != pak["sha256"]:
                    raise ModError(f"{dst.name} in addons isn't the file this app put there, so it won't replace it.")
                shutil.copy2(healed, dst)
                pak["sha256"] = _hash_file(dst)
            pak["healed"], pak["camera"] = True, "fixed"
            fixed += 1
        self.save()
        return fixed
