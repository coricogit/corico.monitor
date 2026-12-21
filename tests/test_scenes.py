import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True   # a .pyc in the plugin folder reloads the shell
spec = importlib.util.spec_from_file_location(
    "displayctl", Path(__file__).parent.parent / "displayctl.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def curve(**kw):
    return d.clean_schedule({"enabled": True, **kw})


class Curve(unittest.TestCase):
    def test_levels_through_the_day(self):
        s = curve()   # 80 from 07:00, 30 from 20:00, 60-minute ramps
        self.assertEqual(d.schedule_level(s, 3 * 60), (30, "night"))
        self.assertEqual(d.schedule_level(s, 7 * 60), (30, "rise"))
        self.assertEqual(d.schedule_level(s, 7 * 60 + 30), (55, "rise"))
        self.assertEqual(d.schedule_level(s, 12 * 60), (80, "day"))
        self.assertEqual(d.schedule_level(s, 20 * 60 + 30), (55, "set"))
        self.assertEqual(d.schedule_level(s, 23 * 60), (30, "night"))

    def test_day_across_midnight_and_no_ramp(self):
        s = curve(sunrise="22:00", sunset="02:00", ramp=0)
        self.assertEqual(d.schedule_level(s, 23 * 60)[1], "day")
        self.assertEqual(d.schedule_level(s, 12 * 60)[1], "night")

    def test_bad_values_fall_back(self):
        s = d.clean_schedule({"day": 0, "night": 101, "sunrise": "7:00", "ramp": -1, "enabled": "yes"})
        self.assertEqual({k: s[k] for k in d.SCHEDULE_DEFAULTS}, d.SCHEDULE_DEFAULTS)

    def test_hold_lasts_until_the_next_phase(self):
        s = curve()
        noon = time.mktime((2026, 12, 4, 12, 0, 0, 0, 0, -1))
        self.assertEqual(d.phase_key(s, noon), d.phase_key(s, noon + 3 * 3600))
        self.assertNotEqual(d.phase_key(s, noon), d.phase_key(s, noon + 9 * 3600))
        # The night after midnight is the same night as before it.
        self.assertEqual(d.phase_key(s, noon + 11 * 3600), d.phase_key(s, noon + 14 * 3600))


class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DISPLAYCTL_STATE_DIR"] = self.tmp.name

    def tearDown(self):
        del os.environ["DISPLAYCTL_STATE_DIR"]
        self.tmp.cleanup()

    def test_schedule_set(self):
        d.cmd_schedule_set("enabled", "on")
        d.cmd_schedule_set("night", "20")
        d.cmd_schedule_set("sunset", "21:30")
        s = d.load_schedule()
        self.assertEqual((s["enabled"], s["night"], s["sunset"]), (True, 20, "21:30"))
        for key, value in (("night", "0"), ("sunset", "9pm"), ("enabled", "yes"), ("nope", "1")):
            with self.assertRaises(ValueError):
                d.cmd_schedule_set(key, value)

    def test_scenes_file_is_checked(self):
        d.write_private(d.scenes_path(), [{"name": "ok", "monitors": []}, {"name": "\x01"}, "junk"])
        self.assertEqual([s["name"] for s in d.load_scenes()], ["ok"])
        d.cmd_scene_delete("ok")
        self.assertEqual(d.load_scenes(), [])
        self.assertEqual(oct(d.scenes_path().stat().st_mode & 0o777), "0o600")


class Match(unittest.TestCase):
    LIVE = [{"name": "DP-1", "description": "BenQ EX240N A"}, {"name": "DP-3", "description": "HP Z24i B"}]

    def test_description_wins_over_connector(self):
        self.assertEqual(d.match_monitor({"name": "DP-1", "description": "HP Z24i B"}, self.LIVE)["name"], "DP-3")

    def test_falls_back_to_connector(self):
        self.assertEqual(d.match_monitor({"name": "DP-1", "description": ""}, self.LIVE)["name"], "DP-1")
        self.assertIsNone(d.match_monitor({"name": "HDMI-A-1", "description": "Gone"}, self.LIVE))


class SceneVrr(unittest.TestCase):
    LIVE = [{"name": "DP-1", "description": "BNQ BenQ EX240N X1", "model": "BenQ EX240N",
             "width": 1920, "height": 1080, "refreshRate": 165.0, "x": 0, "y": 0, "scale": 1,
             "transform": 0, "availableModes": ["1920x1080@165.00Hz"]}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["DISPLAYCTL_STATE_DIR"] = self.tmp.name
        self.orig = {k: getattr(d, k) for k in ("live_monitors", "read_brightness", "rules_text",
                                               "global_vrr", "keyboard_snapshot", "mini_screen",
                                               "hyprctl", "persist", "sync_greeter", "sync_boot")}
        self.sent, self.rules = [], {}
        d.live_monitors = lambda: [dict(m) for m in self.LIVE]
        d.read_brightness = lambda name: None
        # monitors.lua as the rules say: {output: vrr} becomes one rule each.
        d.rules_text = lambda: "\n".join(
            f'hl.monitor({{ output = "{o}", mode = "preferred", vrr = {v} }})' for o, v in self.rules.items())
        d.global_vrr = lambda: 0
        d.keyboard_snapshot = lambda: None
        d.mini_screen = lambda: None
        d.hyprctl = lambda *a: self.sent.append(a) or "ok"
        d.persist = d.sync_greeter = d.sync_boot = lambda *a, **k: None

    def tearDown(self):
        for k, v in self.orig.items():
            setattr(d, k, v)
        del os.environ["DISPLAYCTL_STATE_DIR"]
        self.tmp.cleanup()

    def test_scene_saves_vrr(self):
        self.rules = {"desc:BNQ BenQ EX240N X1": 3}
        self.assertEqual(d.capture_scene("Games")["monitors"][0]["vrr"], 3)

    def test_scene_puts_vrr_back_even_with_nothing_else_changed(self):
        scene = d.capture_scene("Games")   # vrr 0 now
        scene["monitors"][0]["vrr"] = 3
        d.apply_scene(scene)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("vrr = 3", self.sent[0][1])

    def test_same_vrr_touches_nothing(self):
        self.rules = {"desc:BNQ BenQ EX240N X1": 3}
        d.apply_scene(d.capture_scene("Games"))
        self.assertEqual(self.sent, [])

    def test_older_scene_without_vrr_leaves_it_alone(self):
        self.rules = {"desc:BNQ BenQ EX240N X1": 3}
        scene = d.capture_scene("Old")
        del scene["monitors"][0]["vrr"]
        scene["monitors"][0]["transform"] = 2
        d.apply_scene(scene)
        self.assertIn("vrr = 3", self.sent[0][1])   # carried along, not dropped

    def test_bad_vrr_in_the_file_is_ignored(self):
        scene = d.capture_scene("Odd")
        scene["monitors"][0]["vrr"] = True
        d.apply_scene(scene)
        self.assertEqual(self.sent, [])

    def test_extras_lists_monitors_with_vrr(self):
        self.rules = {"desc:BNQ BenQ EX240N X1": 3}
        d.write_private(d.scenes_path(), [d.capture_scene("Games")])
        import io, json, contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            d.cmd_extras()
        data = json.loads(out.getvalue())
        self.assertEqual(data["scenes"][0]["vrr"], ["BenQ EX240N"])
        self.assertEqual(data["activeScene"], "Games")

    def test_scene_matches_detects_mismatch(self):
        scene = d.capture_scene("Work")
        live = d.live_monitors()
        self.assertTrue(d.scene_matches(scene, live, self.rules, 0))
        scene["monitors"][0]["transform"] = 1
        self.assertFalse(d.scene_matches(scene, live, self.rules, 0))


if __name__ == "__main__":
    unittest.main()
