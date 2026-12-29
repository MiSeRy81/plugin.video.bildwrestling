"""Verify the Kodi menus and their actions without contacting BILD."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1] / "plugin.video.bildwrestling"
BASE = "plugin://plugin.video.bildwrestling/"
sys.path.insert(0, str(ROOT))


class MenuTests(unittest.TestCase):
    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        mods = {name: MagicMock() for name in
                ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs", "xbmcplugin")}
        mods["xbmcaddon"].Addon.return_value.getAddonInfo.side_effect = {
            "path": str(ROOT), "name": "BILD Wrestling", "profile": profile.name
        }.__getitem__
        mods["xbmcvfs"].translatePath.side_effect = lambda p: p
        mods["xbmcgui"].ListItem.side_effect = lambda **kwargs: MagicMock(**kwargs)
        spec = importlib.util.spec_from_file_location("frontend", ROOT / "addon.py")
        self.ui = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, mods), patch.object(sys, "argv", [BASE, "1", ""]):
            spec.loader.exec_module(self.ui)

    def open(self, query=""):
        plugin = self.ui.xbmcplugin
        plugin.reset_mock()
        with patch.object(sys, "argv", [BASE, "1", "?" + query]):
            self.ui.dispatch()
        plugin.endOfDirectory.assert_called_once()
        return [(call.args[2].label, urlsplit(call.args[1]).query, call.args[2])
                for call in plugin.addDirectoryItem.call_args_list]

    def test_main_menu(self):
        items = self.open()
        self.assertEqual([label for label, _, _ in items], [
            "WWE RAW", "WWE SmackDown", "WWE NXT", "AAA",
            "Alle aktuellen Folgen", "Konto & Einstellungen"])
        self.assertEqual(parse_qs(items[3][1]), {"mode": ["show"], "show": ["aaa"]})
        thumb = Path(items[3][2].setArt.call_args.args[0]["thumb"])
        self.assertEqual(thumb.name, "aaa.png")
        self.assertTrue(thumb.is_file())

    def test_aaa_folder_keeps_existing_episodes(self):
        self.assertEqual(self.ui.cat.show_id("AAA Wrestling – Folge 1"), "aaa")
        self.assertEqual(self.ui.cat.show_id("AAA – Folge 2"), "aaa")
        sample = [{"show": show, "title": show.upper(), "metadata_checked": True,
                   "url": "https://www.bild.de/sport/" + show + ".html"}
                  for show in ["raw", "aaa"]]
        with patch.object(self.ui, "get_catalogue", return_value=(sample, False)):
            rows = self.open("mode=show&show=aaa")
        self.assertEqual([row[0] for row in rows], ["AAA", "Ältere Folgen suchen", "Aktualisieren"])
        rows[0][2].getVideoInfoTag().setTvShowTitle.assert_called_once_with("AAA")

    def test_four_account_entries_and_actions(self):
        rows = self.open("mode=account_menu")
        self.assertEqual([(a,b) for a,b,_ in rows], [
            ("BILDplus anmelden", "mode=login"),
            ("Anmeldestatus prüfen", "mode=account_status"),
            ("Abmelden", "mode=logout"),
            ("Videoqualität", "mode=quality")])
        for (_,query,_), action in zip(rows, ("login_local","account_status","local_logout","choose_quality")):
            with patch.object(self.ui, action) as target, patch.object(sys, "argv", [BASE,"1","?"+query]):
                self.ui.dispatch()
                target.assert_called_once()

    def test_quality_preference(self):
        self.ui.DIALOG.select.return_value = 1
        self.open("mode=quality")
        self.assertEqual(self.ui.video_quality(), 720)
        self.open("mode=account_menu")
        self.assertEqual(self.ui.video_quality(), 720)

    def test_old_shortcuts_do_not_run_removed_tools(self):
        for name in ("help", "diagnostics", "last_status", "login_status", "instructions"):
            with patch.object(self.ui.cat,"fetch") as request:
                self.assertEqual(self.open("mode="+name)[3][0],"AAA")
                request.assert_not_called()
        self.ui.DIALOG.textviewer.assert_not_called()

    def test_catalogue_error_has_working_retry_action(self):
        with patch.object(self.ui,"get_catalogue",side_effect=OSError()):
            rows = self.open("mode=show&show=aaa")
        self.assertEqual(rows[0][:2],("Erneut versuchen","mode=refresh&show=aaa"))
        self.assertNotRegex(self.ui.DIALOG.ok.call_args.args[1],"Diagnose|Netzwerktest")


if __name__ == "__main__":
    unittest.main()
