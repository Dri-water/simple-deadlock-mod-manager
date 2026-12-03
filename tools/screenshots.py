"""Capture the README screenshots from the running app. Run from the repo root:

    .venv\\Scripts\\python tools\\screenshots.py [gamebanana-mod-id]

Writes docs/screenshot-main.png and docs/screenshot-gamebanana.png. Keep the
window uncovered while it runs. The second shot looks a mod up on GameBanana.
"""

import sys
from pathlib import Path

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app  # noqa: E402


def grab(win, path: Path) -> None:
    win.update()
    x, y = win.winfo_rootx(), win.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + win.winfo_width(), y + win.winfo_height()), all_screens=True).save(path)
    print("wrote", path.relative_to(ROOT))


def main() -> None:
    mod_id = sys.argv[1] if len(sys.argv) > 1 else "578524"
    app._enable_dpi_awareness()
    a = app.App()
    a.attributes("-topmost", True)
    rows = a.tree.get_children()
    if rows:
        a.tree.selection_set(rows[min(4, len(rows) - 1)])

    def shot_main():
        grab(a, ROOT / "docs" / "screenshot-main.png")
        dlg = app.GameBananaDialog(a)
        dlg.attributes("-topmost", True)
        dlg.entry.insert(0, f"https://gamebanana.com/mods/{mod_id}")
        dlg.lookup()
        a.after(6000, lambda: shot_dialog(dlg))

    def shot_dialog(dlg):
        if dlg.info and dlg.tree.get_children():
            dlg._toggle(0)
        grab(dlg, ROOT / "docs" / "screenshot-gamebanana.png")
        a.destroy()

    a.after(2000, shot_main)
    a.mainloop()


if __name__ == "__main__":
    main()
