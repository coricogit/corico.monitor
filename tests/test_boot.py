"""Tests for the boot splash rotation (boot/): the scripts run for real, with a
stand-in swaymsg and plain folders in place of the ESP."""
import os
import shutil
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True   # a .pyc in the plugin folder reloads the shell

BOOT = Path(__file__).parent.parent / "boot"
# The initramfs runs splash-rotate under busybox ash; bash stands in without it.
BUSYBOX = "/usr/lib/initcpio/busybox"
SHELL = [BUSYBOX, "ash"] if os.access(BUSYBOX, os.X_OK) else ["bash"]

OUTPUTS = """Output DP-1 'BenQ Corporation BenQ EX240N ETT3R00580SL0' (focused)
  Current mode: 1920x1080 @ 165.003 Hz
Output DP-3 'HP Inc. HP Z24i CNK4490MRG'
  Current mode: 1920x1200 @ 59.950 Hz
Output HDMI-A-1 'Unknown Unknown Unknown'
"""


class SplashRotate(unittest.TestCase):
    def run_rotate(self, cred):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            calls = tmp / "calls"
            fake = tmp / "bin"
            fake.mkdir()
            (tmp / "outputs").write_text(OUTPUTS)
            swaymsg = fake / "swaymsg"
            swaymsg.write_text(
                "#!/bin/sh\n"
                f'case " $* " in *" get_outputs "*) cat {tmp / "outputs"} ;; *) echo "$*" >>{calls} ;; esac\n')
            swaymsg.chmod(0o755)
            for tool in ("sed", "awk", "head"):
                if not shutil.which(tool):
                    self.skipTest(f"{tool} missing")
            if cred is not None:
                (tmp / "cred").write_bytes(cred.encode() if isinstance(cred, str) else cred)
            env = {"PATH": f"{fake}:/usr/bin:/bin", "CORICO_MONITOR_CRED": str(tmp / "cred")}
            done = tmp / "launched"
            subprocess.run([*SHELL, str(BOOT / "splash-rotate"), "touch", str(done)],
                           env=env, check=True, capture_output=True, timeout=10)
            self.assertTrue(done.exists(), "the splash UI must always start")
            return calls.read_text().splitlines() if calls.exists() else []

    def test_finds_monitors_by_serial_wherever_they_are_plugged(self):
        # The layout says DP-3, but that serial is on DP-1 this boot.
        self.assertEqual(self.run_rotate("DP-3 1 ETT3R00580SL0\n"),
                         ["output DP-1 transform 90"])

    def test_connector_for_monitors_without_a_serial(self):
        self.assertEqual(self.run_rotate("DP-3 3 -\nDP-1 2 -\n"),
                         ["output DP-3 transform 270", "output DP-1 transform 180"])

    def test_flipped_transforms(self):
        self.assertEqual(self.run_rotate("DP-1 5 -\n"), ["output DP-1 transform flipped-90"])

    def test_upright_unknown_and_bad_lines_are_skipped(self):
        cred = ("DP-1 0 -\n"                         # upright: nothing to do
                "DP-9 1 -\n"                         # not connected
                "DP-1 1 NOSUCHSERIAL\n"              # serial not found
                "DP-1 8 -\n"                         # not a transform
                "DP-1;reboot 1 -\n"                  # not a connector name
                "DP-1 1 - extra\n"                   # too many fields
                "DP-1 1 $(reboot)\n")                # not a serial
        self.assertEqual(self.run_rotate(cred), [])

    def test_missing_or_binary_credential_still_starts_the_splash(self):
        self.assertEqual(self.run_rotate(None), [])
        self.assertEqual(self.run_rotate(b"\x00\xff\xfe garbage\n"), [])


class BootSync(unittest.TestCase):
    def sync(self, layout, esps=2, existing=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            dirs = [tmp / f"esp{i}" for i in range(esps)]
            for d in dirs:
                d.mkdir()
                if existing is not None:
                    cred = d / "loader/credentials/corico-monitor.cred"
                    cred.parent.mkdir(parents=True)
                    cred.write_text(existing)
            src = tmp / "boot-monitors"
            if layout is not None:
                src.write_text(layout)
            env = {"PATH": "/usr/bin:/bin", "CORICO_MONITOR_BOOT_LAYOUT": str(src),
                   "CORICO_MONITOR_TEST_ESPS": "\n".join(map(str, dirs))}
            subprocess.run(["bash", str(BOOT / "boot-sync")], env=env, check=True,
                           capture_output=True, timeout=10)
            out = []
            for d in dirs:
                cred = d / "loader/credentials/corico-monitor.cred"
                out.append(cred.read_text() if cred.exists() else None)
            return out

    def test_copies_turned_monitors_to_every_esp(self):
        self.assertEqual(self.sync("DP-1 0 ETT3R00580SL0\nDP-3 1 CNK4490MRG\n"),
                         ["DP-3 1 CNK4490MRG\n"] * 2)

    def test_drops_lines_that_are_not_data(self):
        layout = ("DP-3 1 CNK4490MRG\n"
                  "root:x:0:0:root:/root:/bin/bash\n"
                  "DP-1 1 a b\n"
                  "DP-1 9 -\n"
                  "DP-2 3 -\n")
        self.assertEqual(self.sync(layout, esps=1), ["DP-3 1 CNK4490MRG\nDP-2 3 -\n"])

    def test_all_upright_or_no_layout_removes_the_credential(self):
        self.assertEqual(self.sync("DP-1 0 -\n", esps=1, existing="DP-1 1 -\n"), [None])
        self.assertEqual(self.sync(None, esps=1, existing="DP-1 1 -\n"), [None])

    def test_symlinked_layout_is_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "secret"
            target.write_text("DP-1 1 -\n")
            link = Path(tmp) / "boot-monitors"
            link.symlink_to(target)
            esp = Path(tmp) / "esp"
            esp.mkdir()
            env = {"PATH": "/usr/bin:/bin", "CORICO_MONITOR_BOOT_LAYOUT": str(link),
                   "CORICO_MONITOR_TEST_ESPS": str(esp)}
            subprocess.run(["bash", str(BOOT / "boot-sync")], env=env, check=True,
                           capture_output=True, timeout=10)
            self.assertFalse((esp / "loader/credentials/corico-monitor.cred").exists())


class SplashData(unittest.TestCase):
    def data(self, mode, colors=None, layout=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            env = {"PATH": "/usr/bin:/bin",
                   "CORICO_MONITOR_SPLASH_COLORS": str(tmp / "colors"),
                   "CORICO_MONITOR_BOOT_LAYOUT": str(tmp / "layout")}
            if colors is not None:
                (tmp / "colors").write_text(colors)
            if layout is not None:
                (tmp / "layout").write_text(layout)
            return subprocess.run(["bash", str(BOOT / "splash-data"), mode], env=env,
                                  check=True, capture_output=True, text=True,
                                  timeout=10).stdout

    def test_colors_keep_only_known_keys_with_hex_values(self):
        colors = ("background=#000000\nforeground=#ffffff\naccent=#8d8d8d\n"
                  "error=red\nbogus=#123456\n# a comment\n")
        self.assertEqual(self.data("colors", colors=colors),
                         "background=#000000\nforeground=#ffffff\naccent=#8d8d8d\n")

    def test_layout_keeps_turned_monitors(self):
        self.assertEqual(self.data("layout", layout="DP-1 2 ETT3R00580SL0\nDP-3 0 CNK\nx y\n"),
                         "DP-1 2 ETT3R00580SL0\n")

    def test_missing_files_give_nothing(self):
        self.assertEqual(self.data("colors"), "")
        self.assertEqual(self.data("layout"), "")

    def test_stamp_follows_colors_and_layout(self):
        a = self.data("stamp", colors="accent=#111111\n", layout="DP-1 2 -\n")
        self.assertEqual(a, self.data("stamp", colors="accent=#111111\n", layout="DP-1 2 -\n"))
        self.assertNotEqual(a, self.data("stamp", colors="accent=#222222\n", layout="DP-1 2 -\n"))
        self.assertNotEqual(a, self.data("stamp", colors="accent=#111111\n", layout="DP-1 1 -\n"))


class MkinitcpioDropIn(unittest.TestCase):
    def hooks_after(self, hooks):
        script = f'HOOKS=({hooks}); source "{BOOT / "mkinitcpio.conf"}"; echo "${{HOOKS[*]}}"'
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                              check=True).stdout.strip()

    def test_goes_right_after_omarchy_splash(self):
        self.assertEqual(self.hooks_after("base udev omarchy-splash microcode kms"),
                         "base udev omarchy-splash corico-monitor-splash microcode kms")

    def test_added_once(self):
        self.assertEqual(self.hooks_after("base omarchy-splash corico-monitor-splash kms"),
                         "base omarchy-splash corico-monitor-splash kms")

    def test_nothing_without_omarchy_splash(self):
        self.assertEqual(self.hooks_after("base systemd plymouth kms"), "base systemd plymouth kms")


class InstallHook(unittest.TestCase):
    """The build() of boot/corico-monitor-splash on a fake image."""

    def build(self, sway_conf):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            conf = root / "usr/lib/omarchy-splash/sway.conf"
            if sway_conf is not None:
                conf.parent.mkdir(parents=True)
                conf.write_text(sway_conf)
            log = Path(tmp) / "log"
            script = (f'BUILDROOT={root}; '
                      f'add_binary() {{ echo "binary $*" >>{log}; }}; '
                      f'add_file() {{ echo "file $*" >>{log}; }}; '
                      f'warning() {{ echo "warning $*" >>{log}; }}; '
                      f'source "{BOOT / "corico-monitor-splash"}"; build; build')
            subprocess.run(["bash", "-c", script], check=True, timeout=10)
            return (conf.read_text() if conf.exists() else None,
                    log.read_text() if log.exists() else "")

    def test_starts_the_ui_through_splash_rotate(self):
        conf, log = self.build("xwayland disable\nexec /usr/lib/omarchy-splash/ui-launch\n")
        self.assertEqual(conf, "xwayland disable\nexec /usr/lib/corico-monitor/splash-rotate "
                               "/usr/lib/omarchy-splash/ui-launch\n")
        self.assertIn("binary swaymsg", log)
        self.assertEqual(log.count("binary swaymsg"), 1)  # a second build changes nothing

    def test_leaves_an_unknown_sway_conf_alone(self):
        conf, log = self.build("exec /usr/lib/omarchy-splash/something-else\n")
        self.assertEqual(conf, "exec /usr/lib/omarchy-splash/something-else\n")
        self.assertIn("warning", log)
        self.assertNotIn("binary", log)

    def test_no_omarchy_splash_no_change(self):
        conf, log = self.build(None)
        self.assertIsNone(conf)
        self.assertIn("warning", log)


if __name__ == "__main__":
    unittest.main()
