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

BENQ = {"name": "DP-1", "description": "BenQ EX240N 1234", "model": "BenQ EX240N"}
HP = {"name": "DP-3", "description": "HP Z24i 5678", "model": "HP Z24i", "disabled": True}
BOTH = ["BenQ EX240N 1234", "HP Z24i 5678"]
ONE = ["BenQ EX240N 1234"]


class Plugged(unittest.TestCase):
    def test_named_by_description_even_when_off(self):
        self.assertEqual(d.plugged_set([HP, BENQ]), BOTH)

    def test_twins_fall_back_to_connectors(self):
        twin = {**BENQ, "name": "DP-2"}
        self.assertEqual(d.plugged_set([BENQ, twin]), ["DP-1", "DP-2"])

    def test_bad_rules_are_dropped(self):
        h = d.clean_hotplug({"enabled": True, "rules": [
            {"monitors": BOTH[::-1], "scene": "Desk"},
            {"monitors": BOTH, "scene": "Again"},        # same set twice
            {"monitors": [], "scene": "Empty"},
            {"monitors": ['a"b'], "scene": "Quote"},
            {"monitors": ONE, "scene": "x\ny"},
            "junk"]})
        self.assertEqual(h, {"enabled": True, "rules": [{"monitors": BOTH, "scene": "Desk"}]})
        self.assertEqual(d.clean_hotplug("junk"), d.HOTPLUG_DEFAULTS)


class Plugging(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"DISPLAYCTL_STATE_DIR": self.dir.name})
        self.env.start()
        d.write_private(d.scenes_path(), [{"name": "Desk", "monitors": [1]},
                                          {"name": "Laptop", "monitors": [2]}])
        self.live = [BENQ, HP]
        self.patches = [mock.patch.object(d, "live_monitors", lambda: self.live),
                        mock.patch("sys.stdout")]
        for p in self.patches:
            p.start()
        d.cmd_hotplug_set("enabled", "on")
        d.cmd_hotplug_set("scene", "Desk")
        self.live = [BENQ]
        d.cmd_hotplug_set("scene", "Laptop")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.env.stop()
        self.dir.cleanup()

    def plug(self, live):
        applied = []
        with mock.patch.object(d, "apply_scene", side_effect=lambda s: applied.append(s["name"])):
            d.on_plugged(d.plugged_set(live))
        return applied

    def test_each_set_gets_its_scene(self):
        self.assertEqual(d.load_hotplug()["rules"], [{"monitors": BOTH, "scene": "Desk"},
                                                    {"monitors": ONE, "scene": "Laptop"}])
        self.assertEqual(self.plug([BENQ]), ["Laptop"])     # enabled with both: unplugged since
        self.assertEqual(self.plug([BENQ, HP]), ["Desk"])
        self.assertEqual(self.plug([BENQ, HP]), [])         # nothing changed

    def test_a_set_without_a_scene_does_nothing(self):
        self.assertEqual(self.plug([HP]), [])

    def test_the_first_look_only_remembers(self):
        d.hotplug_last_path().unlink()
        self.assertEqual(self.plug([BENQ]), [])
        self.assertEqual(self.plug([BENQ, HP]), ["Desk"])

    def test_mid_game_it_waits_for_the_game_to_end(self):
        d.write_private(d.game_before_path(), {"name": "before game", "monitors": [9]})
        self.assertEqual(self.plug([BENQ]), [])
        self.assertEqual(d.read_private(d.game_before_path(), None)["monitors"], [2])

    def test_untie_and_delete(self):
        d.cmd_hotplug_set("scene", "")                      # ONE is plugged in now
        self.assertEqual([r["scene"] for r in d.load_hotplug()["rules"]], ["Desk"])
        d.cmd_scene_delete("Desk")
        self.assertEqual(d.load_hotplug()["rules"], [])
        with self.assertRaises(ValueError):
            d.cmd_hotplug_set("scene", "Nope")

    def test_extras(self):
        self.live = [BENQ, HP]
        self.assertEqual(d.hotplug_extras(), {"enabled": True, "scene": "Desk",
                                              "monitors": ["BenQ EX240N", "HP Z24i"], "others": 1})


if __name__ == "__main__":
    unittest.main()
