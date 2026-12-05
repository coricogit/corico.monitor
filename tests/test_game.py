import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True   # a .pyc in the plugin folder reloads the shell
spec = importlib.util.spec_from_file_location(
    "displayctl", Path(__file__).parent.parent / "displayctl.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)

T0 = 1_000_000.0


class Windows(unittest.TestCase):
    def test_only_visible_game_windows(self):
        clients = [
            {"class": "steam_proton", "tags": ["game*", "omarchy-titlebar*"], "hidden": False},
            {"class": "steam_app_42", "tags": ["game"], "hidden": True},
            {"class": "firefox", "tags": ["omarchy-titlebar*"]},
            {"class": "gamer", "tags": ["gamepad"]},
            {"class": "x", "tags": "game"},
            "junk",
        ]
        self.assertEqual(d.game_windows(clients), ["steam_proton"])
        self.assertEqual(d.game_windows("junk"), [])


class Timing(unittest.TestCase):
    def test_enters_after_a_game_stays_open(self):
        m = d.GameMode(False)
        self.assertIsNone(m.step(True, T0))
        self.assertIsNone(m.step(True, T0 + d.GAME_ENTER_SECONDS - 1))
        self.assertEqual(m.step(True, T0 + d.GAME_ENTER_SECONDS), "enter")
        self.assertIsNone(m.step(True, T0 + 100))

    def test_a_splash_that_closes_does_nothing(self):
        m = d.GameMode(False)
        m.step(True, T0)
        self.assertIsNone(m.step(False, T0 + 1))
        self.assertIsNone(m.step(True, T0 + 2))   # the count starts again
        self.assertIsNone(m.step(True, T0 + 2 + d.GAME_ENTER_SECONDS - 1))

    def test_leaves_after_the_game_is_gone_a_while(self):
        m = d.GameMode(True)
        self.assertIsNone(m.step(False, T0))
        self.assertIsNone(m.step(True, T0 + 5))     # it came back while loading
        self.assertIsNone(m.step(False, T0 + 6))
        self.assertIsNone(m.step(False, T0 + 6 + d.GAME_LEAVE_SECONDS - 1))
        self.assertEqual(m.step(False, T0 + 6 + d.GAME_LEAVE_SECONDS), "leave")

    def test_wakes_when_due(self):
        m = d.GameMode(False)
        self.assertEqual(m.timeout(T0), d.GAME_RECHECK_SECONDS)
        m.step(True, T0)
        self.assertAlmostEqual(m.timeout(T0 + 1), d.GAME_ENTER_SECONDS - 1)


class Settings(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"DISPLAYCTL_STATE_DIR": self.dir.name})
        self.env.start()
        d.write_private(d.scenes_path(), [{"name": "Games", "monitors": []}])

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_defaults_and_bad_values(self):
        self.assertEqual(d.load_game(), {"enabled": False, "scene": ""})
        self.assertEqual(d.clean_game({"enabled": "yes", "scene": "a\nb"}), d.GAME_DEFAULTS)

    def test_set(self):
        d.cmd_game_set("scene", "Games")
        d.cmd_game_set("enabled", "on")
        self.assertEqual(d.load_game(), {"enabled": True, "scene": "Games"})
        with self.assertRaises(ValueError):
            d.cmd_game_set("scene", "Nope")
        with self.assertRaises(ValueError):
            d.cmd_game_set("enabled", "maybe")

    def test_enter_keeps_the_first_setup_and_leave_brings_it_back(self):
        d.cmd_game_set("scene", "Games")
        applied = []
        with mock.patch.object(d, "capture_scene", side_effect=[{"name": "before game", "monitors": [1]},
                                                                {"name": "before game", "monitors": [2]}]), \
                mock.patch.object(d, "apply_scene", side_effect=lambda s: applied.append(s["monitors"])), \
                mock.patch("sys.stdout"):
            d.enter_game(d.load_game(), ["steam_proton"])
            d.enter_game(d.load_game(), ["steam_proton"])   # a restart mid-game
            self.assertEqual(json.loads(d.game_before_path().read_text())["monitors"], [1])
            self.assertTrue(d.leave_game())
        self.assertEqual(applied, [[], [], [1]])
        self.assertFalse(d.game_before_path().exists())
        self.assertFalse(d.leave_game())

    def test_deleting_its_scene_unpicks_it(self):
        d.cmd_game_set("scene", "Games")
        d.cmd_scene_delete("Games")
        self.assertEqual(d.load_game()["scene"], "")

    def test_no_scene_sets_nothing_up(self):
        with mock.patch.object(d, "capture_scene") as capture, mock.patch.object(d, "apply_scene") as apply:
            d.enter_game(d.load_game(), ["steam_proton"])
        capture.assert_not_called()
        apply.assert_not_called()

    def test_turning_it_off_mid_game_brings_the_setup_back(self):
        d.write_private(d.game_before_path(), {"name": "before game", "monitors": []})
        with mock.patch.object(d, "apply_scene") as apply:
            d.cmd_game_set("enabled", "off")
        apply.assert_called_once()
        self.assertFalse(d.game_before_path().exists())


if __name__ == "__main__":
    unittest.main()
