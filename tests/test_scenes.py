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


if __name__ == "__main__":
    unittest.main()
