import importlib.util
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
ON = {"enabled": True, "minutes": 10, "level": 25}


class Dimming(unittest.TestCase):
    def test_dims_after_the_idle_time_and_brings_back_on_focus(self):
        m = d.Dimmer(T0)
        names = ["DP-1", "DP-2"]
        self.assertEqual(m.step(names, "DP-1", {}, ON, T0, False), ([], []))
        self.assertEqual(m.step(names, "DP-1", {}, ON, T0 + 599, False), ([], []))
        self.assertEqual(m.step(names, "DP-1", {}, ON, T0 + 600, False), (["DP-2"], []))
        self.assertEqual(m.step(names, "DP-2", {"DP-2": 70}, ON, T0 + 700, False), ([], ["DP-2"]))

    def test_focus_keeps_it_lit(self):
        m = d.Dimmer(T0)
        names = ["DP-1", "DP-2"]
        m.step(names, "DP-2", {}, ON, T0 + 300, False)
        self.assertEqual(m.step(names, "DP-1", {}, ON, T0 + 600, False), ([], []))
        self.assertEqual(m.step(names, "DP-1", {}, ON, T0 + 900, False), (["DP-2"], []))

    def test_nothing_with_one_monitor_off_or_while_playing(self):
        m = d.Dimmer(T0)
        m.step(["DP-1", "DP-2"], "DP-1", {}, ON, T0, False)
        self.assertEqual(m.step(["DP-1"], "DP-1", {}, ON, T0 + 900, False), ([], []))
        self.assertEqual(m.step(["DP-1", "DP-2"], "DP-1", {"DP-2": 70}, ON, T0 + 900, True), ([], ["DP-2"]))
        off = dict(ON, enabled=False)
        self.assertEqual(m.step(["DP-1", "DP-2"], "DP-1", {"DP-2": 70}, off, T0 + 900, False), ([], ["DP-2"]))
        self.assertEqual(m.step(["DP-1"], "DP-1", {"DP-2": 70}, ON, T0 + 900, False), ([], ["DP-2"]))   # unplugged

    def test_timeout_until_the_next_dim(self):
        m = d.Dimmer(T0)
        m.step(["DP-1", "DP-2"], "DP-1", {}, ON, T0, False)
        self.assertEqual(m.timeout(["DP-1", "DP-2"], "DP-1", {}, ON, T0 + 590), 10)
        self.assertEqual(m.timeout(["DP-1", "DP-2"], "DP-1", {}, ON, T0), d.DIM_RECHECK_SECONDS)

    def test_settings_and_saved_levels(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"DISPLAYCTL_STATE_DIR": tmp}):
            self.assertEqual(d.load_dim(), d.DIM_DEFAULTS)
            d.cmd_dim_set("enabled", "on")
            d.cmd_dim_set("minutes", "5")
            self.assertEqual(d.load_dim(), {"enabled": True, "minutes": 5, "level": 25})
            for key, value in (("level", "0"), ("level", "95"), ("minutes", "999"), ("enabled", "yes"), ("x", "1")):
                with self.assertRaises(ValueError):
                    d.cmd_dim_set(key, value)
            d.save_dimmed({"DP-1": 70, "bad name": 50, "DP-2": 400})
            self.assertEqual(d.load_dimmed(), {"DP-1": 70})
            d.save_dimmed({})
            self.assertFalse(d.dimmed_path().exists())

    def test_brought_back_unless_moved_by_hand(self):
        calls = []
        with mock.patch.object(d, "set_brightness", lambda n, v: calls.append((n, v))):
            for now_level, expected in ((25, [("DP-2", 70)]), (60, [])):
                calls.clear()
                dimmed = {"DP-2": 70}
                with mock.patch.object(d, "read_brightness", lambda n: now_level):
                    d.bring_back("DP-2", dimmed, 25)
                self.assertEqual((calls, dimmed), (expected, {}))
