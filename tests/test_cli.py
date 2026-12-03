"""Tests for cli.py, in the same sandbox as test_core.py (never your real game folder)."""

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cli  # noqa: E402
import core  # noqa: E402
from test_core import FAKE_VPK, SandboxTest  # noqa: E402


class Cli(SandboxTest):
    def cli(self, *args):
        """Run cli.py with --json. Returns (exit code, parsed output)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(sys.stdout, "reconfigure", create=True), \
                mock.patch.object(sys.stderr, "reconfigure", create=True):
            code = cli.main(["--json", *args])
        return code, json.loads(out.getvalue())

    def test_add_file_toggle_remove(self):
        z = self.make_zip("skin.zip", {"pak05_dir.vpk": FAKE_VPK})
        code, mod = self.cli("add-file", str(z), "--name", "Skin", "--hero", "Haze")
        self.assertEqual(code, 0)
        self.assertEqual((mod["name"], mod["hero"], mod["slots"], mod["enabled"]), ("Skin", "Haze", [5], True))
        placed = self.citadel / "addons" / "pak05_dir.vpk"

        self.assertFalse(self.cli("off", mod["uid"])[1]["enabled"])
        self.assertFalse(placed.exists())
        self.assertTrue(self.cli("on", mod["uid"])[1]["enabled"])
        self.assertTrue(placed.exists())
        self.assertEqual(self.cli("rename", mod["uid"], "--name", "New")[1]["name"], "New")

        code, listed = self.cli("list")
        self.assertEqual([m["uid"] for m in listed], [mod["uid"]])
        code, removed = self.cli("remove", mod["uid"])
        self.assertTrue(Path(removed["backup"], "pak05_dir.vpk").exists())  # moved, not deleted
        self.assertEqual(self.cli("list")[1], [])

    def test_errors_are_json_with_exit_code_1(self):
        code, out = self.cli("on", "no-such-mod")
        self.assertEqual(code, 1)
        self.assertIn("No mod", out["error"])

    def test_status_and_track(self):
        (self.citadel / "addons" / "pak09_dir.vpk").write_bytes(FAKE_VPK)
        status = self.cli("status")[1]
        self.assertEqual(status["untracked_addons"], ["pak09_dir.vpk"])
        self.assertFalse(status["mod_loading_on"])
        code, mod = self.cli("track", "pak09_dir.vpk", "--name", "Old")
        self.assertEqual((code, mod["slots"]), (0, [9]))
        self.assertEqual(self.cli("track", "pak10_dir.vpk", "--name", "X")[0], 1)

    def test_enable_loading(self):
        self.assertTrue(self.cli("enable-loading")[1]["changed"])
        self.assertFalse(self.cli("enable-loading")[1]["changed"])
        self.assertTrue(self.cli("status")[1]["mod_loading_on"])

    def test_add_needs_file_choice_when_several(self):
        info = {"id": 1, "name": "M", "hero": "Haze", "author": "a", "page": "p", "images": [],
                "files": [{"id": i, "name": f"{i}.zip", "size": 1, "md5": "", "scan": "clean",
                           "version": "", "description": "", "url": ""} for i in range(2)]}
        with mock.patch.object(core, "gamebanana_mod", return_value=info), \
             mock.patch.object(core.Manager, "install_from_gamebanana") as install:
            code, out = self.cli("add", "1")
            self.assertEqual(code, 1)
            self.assertIn("--file", out["error"])
            self.assertEqual(self.cli("add", "1", "--file", "5")[0], 1)
            install.assert_not_called()

    def test_camera_needs_target_and_vpkmerge(self):
        self.assertIn("--all", self.cli("check-camera")[1]["error"])
        self.cli("add-file", str(self.make_zip("a.zip", {"pak05_dir.vpk": FAKE_VPK})))
        self.assertIn("vpkmerge", self.cli("fix-camera", "--all")[1]["error"])


if __name__ == "__main__":
    unittest.main()
