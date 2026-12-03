"""The window. Only drawing and button handling lives here; every file and
network operation is a call into core.py.

Run:  python app.py   (or run.bat, which sets up the pinned Pillow first)
"""

from __future__ import annotations

import ctypes
import os
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import core

ASSETS = Path(__file__).resolve().parent / "assets"

C = {
    "bg": "#121419", "panel": "#1a1d24", "raised": "#232731", "line": "#2c313c",
    "text": "#e7e9ee", "dim": "#8c93a1", "accent": "#e8a33d", "accent_dim": "#3b2f1c",
    "ok": "#6cc489", "warn": "#e8a33d", "bad": "#e06c6c", "select": "#2b3546",
}
FONT = ("Segoe UI", 10)
PREVIEW_SIZE = (420, 236)
CAMERA_LABEL = {"ok": "OK", "fixed": "Fixed", "stale": "Needs fix", "unknown": "–"}


def _enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Simple Deadlock Mod Manager")
        self.geometry("1180x680")
        self.minsize(960, 560)
        self.configure(bg=C["bg"])
        if (ASSETS / "icon.png").exists():
            self._icon = tk.PhotoImage(file=str(ASSETS / "icon.png"))
            self.iconphoto(True, self._icon)
        self._logo = None
        if (ASSETS / "icon-32.png").exists():
            self._logo = tk.PhotoImage(file=str(ASSETS / "icon-32.png"))

        self.mgr = core.Manager()
        self._results: queue.Queue = queue.Queue()
        self._busy = False
        self._preview_img = None

        self._setup_style()
        self._build()
        self.refresh()
        self.after(100, self._poll_results)

    # -- look --------------------------------------------------------------

    def _setup_style(self) -> None:
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=C["bg"], foreground=C["text"], font=FONT,
                    bordercolor=C["line"], lightcolor=C["line"], darkcolor=C["line"],
                    troughcolor=C["panel"], fieldbackground=C["panel"], focuscolor=C["accent"])
        s.configure("TFrame", background=C["bg"])
        s.configure("Panel.TFrame", background=C["panel"])
        s.configure("TLabel", background=C["bg"], foreground=C["text"])
        s.configure("Panel.TLabel", background=C["panel"])
        s.configure("Dim.TLabel", foreground=C["dim"])
        s.configure("PanelDim.TLabel", background=C["panel"], foreground=C["dim"])
        s.configure("Title.TLabel", font=("Segoe UI Semibold", 15))
        s.configure("ModTitle.TLabel", background=C["panel"], font=("Segoe UI Semibold", 13))
        s.configure("Ok.TLabel", foreground=C["ok"])
        s.configure("Banner.TFrame", background=C["accent_dim"])
        s.configure("Banner.TLabel", background=C["accent_dim"], foreground=C["accent"])
        s.configure("TButton", background=C["raised"], foreground=C["text"], borderwidth=0,
                    padding=(12, 6), relief="flat")
        s.map("TButton", background=[("disabled", C["panel"]), ("active", "#2e3340")],
              foreground=[("disabled", C["dim"])])
        s.configure("Accent.TButton", background=C["accent"], foreground="#16130d",
                    font=("Segoe UI Semibold", 10))
        s.map("Accent.TButton", background=[("disabled", C["accent_dim"]), ("active", "#f0b457")])
        s.configure("Treeview", background=C["panel"], fieldbackground=C["panel"],
                    foreground=C["text"], rowheight=30, borderwidth=0)
        s.map("Treeview", background=[("selected", C["select"])], foreground=[("selected", C["text"])])
        s.configure("Treeview.Heading", background=C["bg"], foreground=C["dim"], relief="flat",
                    padding=(8, 6), font=("Segoe UI Semibold", 9))
        s.map("Treeview.Heading", background=[("active", C["bg"])])
        s.configure("TEntry", fieldbackground=C["raised"], foreground=C["text"],
                    insertcolor=C["text"], padding=6)
        s.configure("Vertical.TScrollbar", background=C["raised"], arrowcolor=C["dim"], borderwidth=0)

    # -- layout ------------------------------------------------------------

    def _build(self) -> None:
        header = ttk.Frame(self, padding=(18, 14, 18, 8))
        header.pack(fill="x")
        if self._logo:
            ttk.Label(header, image=self._logo).pack(side="left", padx=(0, 10))
        ttk.Label(header, text="Simple Deadlock Mod Manager", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text="Change…", command=self.choose_game_dir).pack(side="right")
        self.game_label = ttk.Label(header, style="Dim.TLabel")
        self.game_label.pack(side="right", padx=10)

        self.banner = ttk.Frame(self, style="Banner.TFrame", padding=(18, 8))
        self.banner_text = ttk.Label(self.banner, style="Banner.TLabel",
                                     text="Mod loading is off: gameinfo.gi doesn't include the addons folder "
                                          "(Deadlock updates often reset it).")
        self.banner_text.pack(side="left")
        ttk.Button(self.banner, text="Turn on mod loading", style="Accent.TButton",
                   command=self.patch_gameinfo).pack(side="right")

        body = ttk.Frame(self, padding=(18, 4, 18, 0))
        body.pack(fill="both", expand=True)
        self.body = body

        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        cols = ("on", "name", "hero", "pak", "camera", "source")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        for col, title, width, stretch, anchor in (
                ("on", "ON", 46, False, "center"), ("name", "MOD", 300, True, "w"),
                ("hero", "HERO", 110, False, "w"), ("pak", "PAK", 80, False, "w"),
                ("camera", "CAMERA", 90, False, "w"), ("source", "SOURCE", 100, False, "w")):
            self.tree.heading(col, text=title, anchor=anchor)
            self.tree.column(col, width=width, stretch=stretch, anchor=anchor)
        self.tree.tag_configure("off", foreground=C["dim"])
        self.tree.tag_configure("stale", foreground=C["warn"])
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_details())
        self.tree.bind("<Double-1>", lambda e: self.toggle())

        right = ttk.Frame(body, style="Panel.TFrame", padding=16, width=PREVIEW_SIZE[0] + 32)
        right.pack(side="left", fill="y", padx=(14, 0))
        right.pack_propagate(False)
        self.preview = tk.Label(right, bg=C["raised"], fg=C["dim"], text="No preview",
                                width=PREVIEW_SIZE[0], height=PREVIEW_SIZE[1], bd=0)
        self.preview.pack(anchor="n")
        self._blank = tk.PhotoImage(width=PREVIEW_SIZE[0], height=PREVIEW_SIZE[1])
        self.preview.configure(image=self._blank, compound="center")
        self.d_name = ttk.Label(right, style="ModTitle.TLabel", wraplength=PREVIEW_SIZE[0])
        self.d_name.pack(anchor="w", pady=(14, 2))
        self.d_meta = ttk.Label(right, style="PanelDim.TLabel", wraplength=PREVIEW_SIZE[0], justify="left")
        self.d_meta.pack(anchor="w")
        self.d_info = ttk.Label(right, style="Panel.TLabel", wraplength=PREVIEW_SIZE[0], justify="left")
        self.d_info.pack(anchor="w", pady=(10, 0))
        row = ttk.Frame(right, style="Panel.TFrame")
        row.pack(anchor="w", pady=(14, 0))
        self.b_page = ttk.Button(row, text="Open mod page", command=self.open_page)
        self.b_page.pack(side="left")
        self.b_edit = ttk.Button(row, text="Rename…", command=self.edit)
        self.b_edit.pack(side="left", padx=8)

        bar = ttk.Frame(self, padding=(18, 12, 18, 6))
        bar.pack(fill="x")
        self.buttons = {}
        for key, text, cmd, style in (
                ("gb", "Add from GameBanana…", self.add_from_gamebanana, "Accent.TButton"),
                ("file", "Add file…", self.add_file, "TButton"),
                ("toggle", "Turn on / off", self.toggle, "TButton"),
                ("fix", "Fix camera", self.fix_camera, "TButton"),
                ("checkall", "Check all cameras", self.check_all, "TButton"),
                ("remove", "Remove", self.remove, "TButton")):
            b = ttk.Button(bar, text=text, command=cmd, style=style)
            b.pack(side="left", padx=(0, 8))
            self.buttons[key] = b
        ttk.Button(bar, text="Open addons folder", command=self.open_addons).pack(side="right")
        self.buttons["adopt"] = ttk.Button(bar, text="Track existing files", command=self.adopt_existing)
        self.buttons["adopt"].pack(side="right", padx=8)

        self.status = ttk.Label(self, style="Dim.TLabel", padding=(18, 4, 18, 10))
        self.status.pack(fill="x")

    # -- background jobs -----------------------------------------------------

    def run(self, message: str, work, done=None) -> None:
        """Run work() off the UI thread; call done(result) back on it."""
        if self._busy:
            return
        self._busy = True
        self.set_status(message)
        for b in self.buttons.values():
            b.state(["disabled"])

        def worker():
            try:
                self._results.put((done, work(), None))
            except Exception as exc:  # shown to the user below
                self._results.put((done, None, exc))
        threading.Thread(target=worker, daemon=True).start()

    def _poll_results(self) -> None:
        try:
            while True:
                item = self._results.get_nowait()
                if item[0] == "status":
                    self.set_status(item[1])
                    continue
                done, result, exc = item
                self._busy = False
                for b in self.buttons.values():
                    b.state(["!disabled"])
                self.refresh()
                if exc is not None:
                    self.set_status("Something went wrong.")
                    messagebox.showerror("Simple Deadlock Mod Manager", str(exc), parent=self)
                elif done:
                    done(result)
        except queue.Empty:
            pass
        self.after(100, self._poll_results)

    def progress(self, message: str) -> None:
        """Safe to call from a worker thread."""
        self._results.put(("status", message, None))

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    # -- display -------------------------------------------------------------

    def refresh(self) -> None:
        try:
            citadel = self.mgr.citadel
            self.game_label.configure(text=str(citadel))
            ready = core.gameinfo_ready(citadel)
        except (core.ModError, OSError):
            self.game_label.configure(text="Deadlock not found")
            ready = True
        if ready:
            self.banner.pack_forget()
        else:
            self.banner.pack(fill="x", before=self.body)

        selected = self.selected_uid()
        self.tree.delete(*self.tree.get_children())
        for mod in sorted(self.mgr.mods, key=lambda m: (m["hero"].lower(), m["name"].lower())):
            slots = ", ".join(f"{p['slot']:02d}" for p in mod["paks"] if p.get("slot"))
            cams = {p["camera"] for p in mod["paks"]}
            camera = next((c for c in ("stale", "fixed", "ok") if c in cams), "unknown")
            src = mod["source"]["type"]
            tags = (() if mod["enabled"] else ("off",)) + (("stale",) if camera == "stale" else ())
            self.tree.insert("", "end", iid=mod["uid"], tags=tags, values=(
                "●" if mod["enabled"] else "○", mod["name"], mod["hero"] or "–", slots or "–",
                CAMERA_LABEL[camera], {"gamebanana": "GameBanana", "file": "File",
                                       "adopted": "Existing"}.get(src, src)))
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
        elif self.tree.get_children():
            self.tree.selection_set(self.tree.get_children()[0])
        self.show_details()
        if not self._busy:
            on = sum(m["enabled"] for m in self.mgr.mods)
            self.set_status(f"{len(self.mgr.mods)} mods, {on} on. "
                            f"Network is only used when you add a mod from GameBanana.")

    def selected_uid(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def show_details(self) -> None:
        uid = self.selected_uid()
        if not uid:
            self.d_name.configure(text="No mods yet")
            self.d_meta.configure(text="Add one from GameBanana, add a file, or track the files "
                                       "already in your addons folder.")
            self.d_info.configure(text="")
            self._set_preview(None)
            return
        mod = self.mgr.get(uid)
        src = mod["source"]
        meta = [mod["hero"] or "Unknown hero"]
        if src.get("author"):
            meta.append(f"by {src['author']}")
        meta.append("On" if mod["enabled"] else "Off")
        self.d_name.configure(text=mod["name"])
        self.d_meta.configure(text="  ·  ".join(meta))
        lines = []
        for p in mod["paks"]:
            slot = f"pak{p['slot']:02d}" if p.get("slot") else "not placed"
            extra = " (camera-fixed copy)" if p.get("healed") else ""
            lines.append(f"{p['file']}  →  {slot}{extra}")
        if src.get("file") and src["type"] != "adopted":
            lines.append(f"From: {src['file']}")
        self.d_info.configure(text="\n".join(lines))
        self.b_page.state(["!disabled"] if src.get("page") else ["disabled"])
        self._set_preview(mod.get("preview"))

    def _set_preview(self, path: str | None) -> None:
        if path and Path(path).exists():
            try:
                with Image.open(path) as im:
                    im = im.convert("RGB")
                    im.thumbnail(PREVIEW_SIZE)
                    canvas = Image.new("RGB", PREVIEW_SIZE, C["raised"])
                    canvas.paste(im, ((PREVIEW_SIZE[0] - im.width) // 2, (PREVIEW_SIZE[1] - im.height) // 2))
                self._preview_img = ImageTk.PhotoImage(canvas)
                self.preview.configure(image=self._preview_img, text="")
                return
            except OSError:
                pass
        self.preview.configure(image=self._blank, text="No preview")

    # -- actions -------------------------------------------------------------

    def choose_game_dir(self) -> None:
        path = filedialog.askdirectory(title="Pick Deadlock\\game\\citadel", parent=self)
        if path:
            try:
                self.mgr.set_game_dir(Path(path))
            except core.ModError as e:
                messagebox.showerror("Simple Deadlock Mod Manager", str(e), parent=self)
            self.refresh()

    def patch_gameinfo(self) -> None:
        def done(backup):
            self.set_status(f"Mod loading turned on. Backup of the old gameinfo.gi: {backup}")
        self.run("Updating gameinfo.gi…", lambda: core.patch_gameinfo(self.mgr.citadel), done)

    def add_from_gamebanana(self) -> None:
        GameBananaDialog(self)

    def add_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Pick a mod file", parent=self,
            filetypes=[("Mod files", "*.vpk *.zip *.rar *.7z"), ("All files", "*.*")])
        if not path:
            return
        name = Path(path).stem
        dlg = DetailsDialog(self, "Add file", name, "")
        if dlg.result:
            name, hero = dlg.result
            self.run(f"Adding {Path(path).name}…", lambda: self.mgr.install_from_file(Path(path), name, hero),
                     lambda mod: self.set_status(f"Added and turned on: {mod['name']}"))

    def toggle(self) -> None:
        uid = self.selected_uid()
        if not uid:
            return
        mod = self.mgr.get(uid)
        if mod["enabled"]:
            self.run(f"Turning off {mod['name']}…", lambda: self.mgr.disable(uid),
                     lambda _: self.set_status(f"Turned off: {mod['name']}"))
        else:
            self.run(f"Turning on {mod['name']}…", lambda: self.mgr.enable(uid),
                     lambda _: self.set_status(f"Turned on: {mod['name']}"))

    def fix_camera(self) -> None:
        uid = self.selected_uid()
        if not uid:
            return
        name = self.mgr.get(uid)["name"]

        def done(n):
            self.set_status(f"{name}: fixed {n} model(s)." if n else f"{name}: camera is already fine.")
        self.run(f"Checking and fixing {name}…", lambda: self.mgr.fix_camera(uid), done)

    def check_all(self) -> None:
        def work():
            stale = []
            for mod in list(self.mgr.mods):
                self.progress(f"Checking {mod['name']}…")
                if self.mgr.check_camera(mod["uid"]):
                    stale.append(mod["name"])
            return stale

        def done(stale):
            if stale:
                self.set_status("Needs a camera fix: " + ", ".join(stale))
            else:
                self.set_status("All mods have up-to-date camera attachments.")
        self.run("Checking cameras…", work, done)

    def remove(self) -> None:
        uid = self.selected_uid()
        if not uid:
            return
        mod = self.mgr.get(uid)
        if not messagebox.askyesno("Remove mod", f"Remove '{mod['name']}'?\n\nIts files are moved to the "
                                                 "backups folder, not deleted.", parent=self):
            return
        self.run(f"Removing {mod['name']}…", lambda: self.mgr.remove(uid),
                 lambda dest: self.set_status(f"Removed. Files kept in {dest}"))

    def adopt_existing(self) -> None:
        try:
            files = self.mgr.untracked_addons()
        except core.ModError as e:
            messagebox.showerror("Simple Deadlock Mod Manager", str(e), parent=self)
            return
        if not files:
            messagebox.showinfo("Track existing files", "Every mod file in addons is already tracked.", parent=self)
            return
        names = "\n".join(f.name for f in files)
        if not messagebox.askyesno("Track existing files",
                                   f"Start tracking these files already in addons?\n\n{names}\n\n"
                                   "They stay where they are; a copy is kept so you can turn them off and on.",
                                   parent=self):
            return

        def work():
            for f in files:
                self.mgr.adopt([f], f.name)
            return len(files)
        self.run("Tracking existing files…", work,
                 lambda n: self.set_status(f"Now tracking {n} file(s). Use Rename… to give them names."))

    def edit(self) -> None:
        uid = self.selected_uid()
        if not uid:
            return
        mod = self.mgr.get(uid)
        dlg = DetailsDialog(self, "Rename", mod["name"], mod["hero"])
        if dlg.result:
            self.mgr.rename(uid, *dlg.result)
            self.refresh()

    def open_page(self) -> None:
        uid = self.selected_uid()
        page = uid and self.mgr.get(uid)["source"].get("page")
        if page and page.startswith("https://gamebanana.com/"):
            webbrowser.open(page)

    def open_addons(self) -> None:
        try:
            self.mgr.addons.mkdir(exist_ok=True)
            os.startfile(self.mgr.addons)
        except (core.ModError, OSError) as e:
            messagebox.showerror("Simple Deadlock Mod Manager", str(e), parent=self)


class DetailsDialog(tk.Toplevel):
    """Ask for a mod name and hero."""

    def __init__(self, app: App, title: str, name: str, hero: str) -> None:
        super().__init__(app)
        self.result = None
        self.title(title)
        self.configure(bg=C["bg"])
        self.transient(app)
        self.resizable(False, False)
        frame = ttk.Frame(self, padding=18)
        frame.pack(fill="both")
        ttk.Label(frame, text="Name").grid(row=0, column=0, sticky="w")
        self.name = ttk.Entry(frame, width=46)
        self.name.insert(0, name)
        self.name.grid(row=1, column=0, sticky="we", pady=(2, 10))
        ttk.Label(frame, text="Hero (optional)").grid(row=2, column=0, sticky="w")
        self.hero = ttk.Entry(frame, width=46)
        self.hero.insert(0, hero)
        self.hero.grid(row=3, column=0, sticky="we", pady=(2, 14))
        row = ttk.Frame(frame)
        row.grid(row=4, column=0, sticky="e")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(row, text="OK", style="Accent.TButton", command=self._ok).pack(side="right", padx=8)
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.name.focus_set()
        self.grab_set()
        self.wait_window()

    def _ok(self) -> None:
        self.result = (self.name.get().strip(), self.hero.get().strip())
        self.destroy()


class GameBananaDialog(tk.Toplevel):
    """Look up a GameBanana mod, show its files, install the ones you tick."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.app = app
        self.info = None
        self.chosen: set[int] = set()
        self._img = None
        self.title("Add from GameBanana")
        self.configure(bg=C["bg"])
        self.transient(app)
        self.geometry("900x560")
        self.minsize(760, 480)

        top = ttk.Frame(self, padding=(18, 16, 18, 8))
        top.pack(fill="x")
        ttk.Label(top, text="GameBanana link or mod number").pack(anchor="w")
        row = ttk.Frame(top)
        row.pack(fill="x", pady=(4, 0))
        self.entry = ttk.Entry(row)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.lookup())
        self.b_lookup = ttk.Button(row, text="Look up", style="Accent.TButton", command=self.lookup)
        self.b_lookup.pack(side="left", padx=(8, 0))

        mid = ttk.Frame(self, padding=(18, 8))
        mid.pack(fill="both", expand=True)
        side = ttk.Frame(mid, style="Panel.TFrame", padding=12)
        side.pack(side="left", fill="y")
        self.preview = tk.Label(side, bg=C["raised"], bd=0)
        self._blank = tk.PhotoImage(width=300, height=169)
        self.preview.configure(image=self._blank)
        self.preview.pack()
        self.t_name = ttk.Label(side, style="ModTitle.TLabel", wraplength=300)
        self.t_name.pack(anchor="w", pady=(10, 2))
        self.t_meta = ttk.Label(side, style="PanelDim.TLabel", wraplength=300, justify="left")
        self.t_meta.pack(anchor="w")

        files = ttk.Frame(mid)
        files.pack(side="left", fill="both", expand=True, padx=(14, 0))
        ttk.Label(files, text="Tick the files to install (click a row). Only files GameBanana scanned "
                              "as clean can be picked.", style="Dim.TLabel", wraplength=480).pack(anchor="w")
        cols = ("pick", "file", "size", "scan", "about")
        self.tree = ttk.Treeview(files, columns=cols, show="headings", selectmode="none")
        for col, title, width, stretch in (("pick", "", 40, False), ("file", "FILE", 190, True),
                                           ("size", "SIZE", 80, False), ("scan", "SCAN", 70, False),
                                           ("about", "DESCRIPTION", 170, True)):
            self.tree.heading(col, text=title, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="center" if col == "pick" else "w")
        self.tree.tag_configure("blocked", foreground=C["bad"])
        self.tree.pack(fill="both", expand=True, pady=(6, 0))
        self.tree.bind("<Button-1>", self._click)

        bottom = ttk.Frame(self, padding=(18, 8, 18, 16))
        bottom.pack(fill="x")
        self.note = ttk.Label(bottom, style="Dim.TLabel",
                              text="Each file is checked against GameBanana's size and MD5 before anything is installed.")
        self.note.pack(side="left")
        ttk.Button(bottom, text="Close", command=self.destroy).pack(side="right")
        self.b_install = ttk.Button(bottom, text="Install selected", style="Accent.TButton", command=self.install)
        self.b_install.pack(side="right", padx=8)
        self.b_install.state(["disabled"])
        self.entry.focus_set()

    def _bg(self, work, done) -> None:
        """Small thread helper for the lookup."""
        self.b_lookup.state(["disabled"])

        def worker():
            try:
                result, exc = work(), None
            except Exception as e:
                result, exc = None, e
            self.after(0, lambda: self._finish(done, result, exc))
        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, done, result, exc) -> None:
        if not self.winfo_exists():
            return
        self.b_lookup.state(["!disabled"])
        if exc:
            messagebox.showerror("Add from GameBanana", str(exc), parent=self)
        else:
            done(result)

    def lookup(self) -> None:
        try:
            mod_id = core.parse_gamebanana_ref(self.entry.get())
        except core.ModError as e:
            messagebox.showerror("Add from GameBanana", str(e), parent=self)
            return
        self.note.configure(text="Looking up…")

        def work():
            info = core.gamebanana_mod(mod_id)
            preview = None
            if info["images"]:
                try:
                    preview = core.fetch_preview(info["images"][0])
                except (OSError, core.ModError):
                    preview = None
            return info, preview
        self._bg(work, self._show)

    def _show(self, result) -> None:
        self.info, preview = result
        info = self.info
        self.t_name.configure(text=info["name"])
        self.t_meta.configure(text=f"{info['hero'] or 'Unknown hero'}  ·  by {info['author'] or 'unknown'}")
        if preview:
            with Image.open(preview) as im:
                im = im.convert("RGB")
                im.thumbnail((300, 169))
            self._img = ImageTk.PhotoImage(im)
            self.preview.configure(image=self._img)
        self.chosen.clear()
        self.tree.delete(*self.tree.get_children())
        for i, f in enumerate(info["files"]):
            clean = f["scan"] == "clean"
            self.tree.insert("", "end", iid=str(i), tags=() if clean else ("blocked",), values=(
                "☐" if clean else "✕", f["name"], f"{f['size'] / 1_048_576:.1f} MB",
                f["scan"], f["description"] or f["version"]))
        if len(info["files"]) == 1 and info["files"][0]["scan"] == "clean":
            self._toggle(0)
        self.note.configure(text="Each file is checked against GameBanana's size and MD5 before anything is installed.")

    def _click(self, event) -> None:
        row = self.tree.identify_row(event.y)
        if row:
            self._toggle(int(row))

    def _toggle(self, i: int) -> None:
        if not self.info or self.info["files"][i]["scan"] != "clean":
            return
        self.chosen.symmetric_difference_update({i})
        self.tree.set(str(i), "pick", "☑" if i in self.chosen else "☐")
        self.b_install.state(["!disabled"] if self.chosen else ["disabled"])

    def install(self) -> None:
        info, picks = self.info, [self.info["files"][i] for i in sorted(self.chosen)]
        app = self.app
        self.destroy()

        def work():
            names = []
            for f in picks:
                names.append(app.mgr.install_from_gamebanana(info, f, app.progress)["name"])
            return names
        app.run("Installing…", work, lambda names: app.set_status("Installed and turned on: " + ", ".join(names)))


def main() -> None:
    _enable_dpi_awareness()
    App().mainloop()


if __name__ == "__main__":
    main()
