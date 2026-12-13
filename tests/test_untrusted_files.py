"""Root and the login screen read files the user controls; none of them may
follow a symlink, hang on a FIFO, or take more than 4 KiB and 16 lines."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True   # a .pyc in the plugin folder reloads the shell

ROOT = Path(__file__).parent.parent
READ_SAFE = ROOT / "boot" / "read-safe"
GREETER_LINE = "DP-1 1920x1080@165.00 0 1200 1 2 BNQ BenQ EX240N ETT3R00580SL0"

spec = importlib.util.spec_from_file_location("displayctl", ROOT / "displayctl.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def read_safe(path, pattern=".*"):
    return subprocess.run([sys.executable, "-I", str(READ_SAFE), str(path), pattern],
                          capture_output=True, text=True, timeout=5, check=True).stdout


class ReadSafe(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_keeps_only_matching_lines(self):
        f = self.tmp / "f"
        f.write_text("DP-1 2 X\nroot:x:0:0\nDP-3 1 Y\n")
        self.assertEqual(read_safe(f, r"DP-\d [0-7] \w+"), "DP-1 2 X\nDP-3 1 Y\n")

    def test_a_fifo_does_not_hang(self):
        fifo = self.tmp / "fifo"
        os.mkfifo(fifo)
        self.assertEqual(read_safe(fifo), "")   # timeout=5 would raise if it blocked

    def test_a_symlink_is_not_followed(self):
        target = self.tmp / "secret"
        target.write_text("DP-1 2 X\n")
        (self.tmp / "link").symlink_to(target)
        self.assertEqual(read_safe(self.tmp / "link"), "")

    def test_a_device_or_folder_gives_nothing(self):
        self.assertEqual(read_safe("/dev/zero"), "")
        self.assertEqual(read_safe(self.tmp), "")

    def test_reads_at_most_4_kib_and_16_lines(self):
        f = self.tmp / "f"
        f.write_text("a\n" * 100)
        self.assertEqual(read_safe(f, "a").count("\n"), 16)
        f.write_text("b" * 100000 + "\n")
        self.assertEqual(read_safe(f, "b+"), "")   # cut at 4 KiB, never a whole line
        self.assertEqual(read_safe(self.tmp / "missing"), "")


class SplashDataFifo(unittest.TestCase):
    def test_layout_fifo_does_not_hang_the_root_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkfifo(Path(tmp) / "layout")
            env = {"PATH": "/usr/bin:/bin", "CORICO_MONITOR_BOOT_LAYOUT": str(Path(tmp) / "layout"),
                   "CORICO_MONITOR_SPLASH_COLORS": str(Path(tmp) / "colors")}
            out = subprocess.run(["bash", str(ROOT / "boot" / "splash-data"), "layout"], env=env,
                                 capture_output=True, text=True, timeout=5, check=True).stdout
            self.assertEqual(out, "")


class BootSyncStamp(unittest.TestCase):
    def test_stamp_is_kept_out_of_the_users_folder(self):
        text = (ROOT / "boot" / "boot-sync").read_text()
        self.assertIn("BAKED=${CORICO_MONITOR_BAKED:-/var/lib/corico-monitor-system/baked}", text)
        install = (ROOT / "boot" / "install.sh").read_text()
        self.assertNotIn('tee "$STATE/baked"', install)


class GreeterSync(unittest.TestCase):
    def sync(self, make_source):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            lib = tmp / "lib"
            lib.mkdir()
            for script, folder in (("greeter-sync", "greeter"), ("read-safe", "boot")):
                shutil.copy(ROOT / folder / script, lib / script)
            src, dest = tmp / "user" / "greeter-monitors", tmp / "system" / "greeter-monitors"
            src.parent.mkdir()
            make_source(src, tmp)
            env = {"PATH": "/usr/bin:/bin", "CORICO_MONITOR_GREETER_LAYOUT": str(src),
                   "CORICO_MONITOR_GREETER_COPY": str(dest)}
            subprocess.run(["bash", str(lib / "greeter-sync")], env=env, check=True,
                           capture_output=True, timeout=5)
            return dest.read_text() if dest.exists() else None

    def test_copies_only_valid_lines(self):
        def source(src, _):
            src.write_text(f"{GREETER_LINE}\nDP-3 1920x1200@59.95 0 0 1.33333 0\n"
                           'DP-2 bad\nDP-4 1x1@60.00 0 0 1 0 "quote\n')
        self.assertEqual(self.sync(source),
                         f"{GREETER_LINE}\nDP-3 1920x1200@59.95 0 0 1.33333 0\n")

    def test_fifo_or_symlink_gives_no_copy(self):
        self.assertIsNone(self.sync(lambda src, _: os.mkfifo(src)))

        def link(src, tmp):
            (tmp / "secret").write_text(GREETER_LINE + "\n")
            src.symlink_to(tmp / "secret")
        self.assertIsNone(self.sync(link))

    def test_matches_what_displayctl_writes(self):
        live = {"name": "DP-1", "width": 1920, "height": 1080, "refreshRate": 165.00301,
                "x": 0, "y": 1200, "scale": 1.6, "transform": 2}
        line = d.greeter_line(live, "BNQ BenQ EX240N ETT3R00580SL0")
        self.assertEqual(self.sync(lambda src, _: src.write_text(line + "\n")), line + "\n")


@unittest.skipUnless(shutil.which("lua"), "lua missing")
class GreeterLua(unittest.TestCase):
    def rules(self, layout):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            copy = tmp / "copy"
            if layout is not None:
                copy.write_text(layout)
            lua = (ROOT / "greeter" / "hyprland.lua").read_text()
            lua = lua.replace('"/var/lib/corico-monitor-system/greeter-monitors"', json.dumps(str(copy)))
            lua = lua.replace('dofile("/usr/share/sddm/hyprland.lua")', "")
            (tmp / "greeter.lua").write_text(lua)
            harness = (
                'hl = { monitor = function(t) print(t.output .. "|" .. t.mode .. "|" .. t.position'
                ' .. "|" .. t.scale .. "|" .. t.transform) end }\n'
                f'dofile({json.dumps(str(tmp / "greeter.lua"))})\n')
            return subprocess.run(["lua", "-e", harness], capture_output=True, text=True,
                                  timeout=5, check=True).stdout.splitlines()

    def test_reads_roots_copy(self):
        self.assertEqual(self.rules(GREETER_LINE + "\n"),
                         ["desc:BNQ BenQ EX240N ETT3R00580SL0|1920x1080@165.00|0x1200|1|2"])

    def test_missing_copy_leaves_the_stock_greeter(self):
        self.assertEqual(self.rules(None), [])

    def test_never_reads_the_users_folder(self):
        self.assertNotIn("/var/lib/corico-monitor/", (ROOT / "greeter" / "hyprland.lua").read_text())

    def test_caps_lines_and_bytes(self):
        self.assertEqual(len(self.rules((GREETER_LINE + "\n") * 40)), 16)
        self.assertEqual(self.rules("x" * 10000 + "\n" + GREETER_LINE + "\n"), [])


class TrialFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = d.trial_path
        d.trial_path = lambda: Path(self.tmp.name) / "trial.json"

    def tearDown(self):
        d.trial_path = self.orig
        self.tmp.cleanup()

    def test_reads_its_own_trial(self):
        d.trial_path().write_text(json.dumps({"token": "t", "deadline": 1}))
        self.assertEqual(d.load_trial()["token"], "t")

    def test_ignores_symlink_fifo_and_non_objects(self):
        other = Path(self.tmp.name) / "other.json"
        other.write_text(json.dumps({"token": "x"}))
        d.trial_path().symlink_to(other)
        self.assertIsNone(d.load_trial())
        d.trial_path().unlink()
        os.mkfifo(d.trial_path())
        self.assertIsNone(d.load_trial())
        d.trial_path().unlink()
        d.trial_path().write_text("[1, 2]")
        self.assertIsNone(d.load_trial())

    def test_ignores_a_file_another_account_owns(self):
        d.trial_path().write_text(json.dumps({"token": "t"}))
        real = os.getuid
        d.os.getuid = lambda: real() + 1
        try:
            self.assertIsNone(d.load_trial())
        finally:
            d.os.getuid = real


if __name__ == "__main__":
    unittest.main()
