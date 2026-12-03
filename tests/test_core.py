"""Tests for core.py. They never touch your real Deadlock folder.

    .venv\\Scripts\\python -m unittest discover tests

Optional extras:
  SDMM_NETWORK_TESTS=1  also look up a real mod on GameBanana.
  The camera test runs only if vpkmerge.exe is built and Deadlock is installed
  (it reads the game's pak01_dir.vpk, never writes to it).
"""

import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import core  # noqa: E402

FAKE_VPK = core.VPK_MAGIC + b"\x02\x00\x00\x00" + b"\x00" * 64


class SandboxTest(unittest.TestCase):
    """Points DATA_DIR and the game folder at a temporary sandbox."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data = root / "data"
        self.citadel = root / "Deadlock" / "game" / "citadel"
        (self.citadel / "addons").mkdir(parents=True)
        (self.citadel / "gameinfo.gi").write_text(
            '"GameInfo"\n{\n\tFileSystem\n\t{\n\t\tSearchPaths\n\t\t{\n'
            "\t\t\tGame\t\t\t\tcitadel\n\t\t\tGame\t\t\t\tcore\n\t\t}\n\t}\n}\n", encoding="utf-8")
        patches = {name: self.data / sub for name, sub in (
            ("DATA_DIR", ""), ("STATE_FILE", "state.json"), ("STORE_DIR", "store"),
            ("DOWNLOAD_DIR", "downloads"), ("PREVIEW_DIR", "previews"), ("BACKUP_DIR", "backups"),
            ("VPKMERGE_DEFAULT", "tools/vpkmerge.exe"))}
        self._patches = [mock.patch.object(core, k, v) for k, v in patches.items()]
        self._patches.append(mock.patch.object(core, "game_running", return_value=False))
        self._patches.append(mock.patch.object(core, "detect_game_dir", return_value=self.citadel))
        for p in self._patches:
            p.start()
        self.mgr = core.Manager()
        self.root = root

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self.tmp.cleanup()

    def make_zip(self, name, members):
        path = self.root / name
        with zipfile.ZipFile(path, "w") as z:
            for member, data in members.items():
                z.writestr(member, data)
        return path


class NetworkRules(unittest.TestCase):
    def test_only_https_gamebanana(self):
        for url in ("http://gamebanana.com/x", "https://evil.example/x",
                    "https://gamebanana.com.evil.example/x", "ftp://files.gamebanana.com/x"):
            with self.assertRaises(core.ModError):
                core._check_url(url)
        core._check_url("https://files.gamebanana.com/mods/x.zip")

    def test_parse_reference(self):
        self.assertEqual(core.parse_gamebanana_ref("587643"), 587643)
        self.assertEqual(core.parse_gamebanana_ref("https://gamebanana.com/mods/587643 "), 587643)
        with self.assertRaises(core.ModError):
            core.parse_gamebanana_ref("https://example.com/mods/1")

    def test_bad_scan_is_refused_before_download(self):
        with mock.patch.object(core, "_http_get") as get:
            with self.assertRaises(core.ModError):
                core.download_gamebanana_file(1, {"scan": "infected", "name": "x.zip"})
            get.assert_not_called()


class Archives(SandboxTest):
    def test_only_vpks_are_unpacked(self):
        z = self.make_zip("mod.zip", {"sub/pak05_dir.vpk": FAKE_VPK, "readme.txt": "hi", "evil.exe": "MZ"})
        out = core.extract_vpks(z, self.root / "out")
        self.assertEqual([p.name for p in out], ["pak05_dir.vpk"])
        self.assertEqual(sorted(p.name for p in (self.root / "out").iterdir()), ["pak05_dir.vpk"])

    def test_path_traversal_refused(self):
        z = self.make_zip("evil.zip", {"../../pak01_dir.vpk": FAKE_VPK})
        with self.assertRaises(core.ModError):
            core.extract_vpks(z, self.root / "out")

    def test_fake_vpk_refused(self):
        z = self.make_zip("fake.zip", {"pak01_dir.vpk": b"not a vpk"})
        with self.assertRaises(core.ModError):
            core.extract_vpks(z, self.root / "out")

    def test_multipart_refused(self):
        z = self.make_zip("multi.zip", {"pak01_dir.vpk": FAKE_VPK, "pak01_000.vpk": FAKE_VPK})
        with self.assertRaises(core.ModError):
            core.extract_vpks(z, self.root / "out")


class Gameinfo(SandboxTest):
    def test_patch_adds_addons_once_and_backs_up(self):
        self.assertFalse(core.gameinfo_ready(self.citadel))
        backup = core.patch_gameinfo(self.citadel)
        self.assertTrue(backup.exists())
        self.assertTrue(core.gameinfo_ready(self.citadel))
        text = (self.citadel / "gameinfo.gi").read_text()
        self.assertLess(text.index("citadel/addons"), text.index("Game\t\t\t\tcore"))
        self.assertIsNone(core.patch_gameinfo(self.citadel))
        self.assertEqual(text.count("citadel/addons"), 1)


class ModLifecycle(SandboxTest):
    def test_install_toggle_remove(self):
        z = self.make_zip("skin.zip", {"pak05_dir.vpk": FAKE_VPK})
        mod = self.mgr.install_from_file(z, "Skin", "Haze")
        placed = self.citadel / "addons" / "pak05_dir.vpk"
        self.assertTrue(mod["enabled"] and placed.exists())

        self.mgr.disable(mod["uid"])
        self.assertFalse(placed.exists())
        self.mgr.enable(mod["uid"])
        self.assertTrue(placed.exists())

        backup = self.mgr.remove(mod["uid"])
        self.assertFalse(placed.exists())
        self.assertTrue((backup / "pak05_dir.vpk").exists())  # moved, not deleted
        self.assertEqual(self.mgr.mods, [])

    def test_slot_clash_gets_next_free_number(self):
        a = self.mgr.install_from_file(self.make_zip("a.zip", {"pak22_dir.vpk": FAKE_VPK}), "A")
        b = self.mgr.install_from_file(self.make_zip("b.zip", {"pak22_dir.vpk": FAKE_VPK + b"b"}), "B")
        self.assertEqual(a["paks"][0]["slot"], 22)
        self.assertNotEqual(b["paks"][0]["slot"], 22)

    def test_wont_touch_files_it_did_not_place(self):
        mod = self.mgr.install_from_file(self.make_zip("a.zip", {"pak05_dir.vpk": FAKE_VPK}), "A")
        (self.citadel / "addons" / "pak05_dir.vpk").write_bytes(FAKE_VPK + b"someone else's")
        with self.assertRaises(core.ModError):
            self.mgr.disable(mod["uid"])
        self.assertTrue((self.citadel / "addons" / "pak05_dir.vpk").exists())

    def test_adopt_existing(self):
        (self.citadel / "addons" / "pak09_dir.vpk").write_bytes(FAKE_VPK)
        self.assertEqual([f.name for f in self.mgr.untracked_addons()], ["pak09_dir.vpk"])
        mod = self.mgr.adopt(self.mgr.untracked_addons(), "Old mod")
        self.assertTrue(mod["enabled"])
        self.assertEqual(self.mgr.untracked_addons(), [])
        self.mgr.disable(mod["uid"])
        self.mgr.enable(mod["uid"])
        self.assertTrue((self.citadel / "addons" / "pak09_dir.vpk").exists())

    def test_refuses_while_game_running(self):
        with mock.patch.object(core, "game_running", return_value=True):
            with self.assertRaises(core.ModError):
                self.mgr.install_from_file(self.make_zip("a.zip", {"pak05_dir.vpk": FAKE_VPK}), "A")


REAL_CITADEL = core.detect_game_dir()
REAL_VPKMERGE = core.VPKMERGE_DEFAULT  # read before SandboxTest redirects it


@unittest.skipUnless(REAL_VPKMERGE.exists() and REAL_CITADEL, "needs vpkmerge.exe and Deadlock")
class CameraFix(SandboxTest):
    def test_fake_vpk_without_models_is_fine(self):
        exe = REAL_VPKMERGE
        with mock.patch.object(core.Manager, "vpkmerge", return_value=exe), \
             mock.patch.object(core.Manager, "base_pak", REAL_CITADEL / "pak01_dir.vpk"):
            z = self.make_zip("a.zip", {"pak05_dir.vpk": FAKE_VPK})
            mod = self.mgr.install_from_file(z, "A")
            try:
                self.assertEqual(self.mgr.check_camera(mod["uid"]), [])
            except core.ModError as e:  # a header-only VPK may be unreadable; that must be reported, not crash
                self.assertIn("vpkmerge", str(e))


@unittest.skipUnless(os.environ.get("SDMM_NETWORK_TESTS") == "1", "set SDMM_NETWORK_TESTS=1")
class GameBananaLookup(unittest.TestCase):
    def test_lookup(self):
        info = core.gamebanana_mod(633091)
        self.assertEqual(info["hero"], "Dynamo")
        self.assertTrue(info["files"] and info["files"][0]["md5"])
        self.assertTrue(all(u.startswith("https://images.gamebanana.com/") for u in info["images"]))


if __name__ == "__main__":
    unittest.main()
