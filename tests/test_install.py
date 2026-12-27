"""The install helper: it only says the installer is open when it is, and the image really gets
DanteVera's installer settings (Debian ships no partition.conf, so ours must be a whole file)."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import install  # noqa: E402

HOOKS = ROOT / "config/hooks/live"


class InstallTest(unittest.TestCase):
    def test_a_crash_at_the_start_is_noticed(self):
        self.assertTrue(install.closed_early(subprocess.Popen([sys.executable, "-c", "raise SystemExit(1)"]), 10))

    def test_a_running_installer_is_open(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.assertFalse(install.closed_early(p, 0.5))
        finally:
            p.kill()
            p.wait()

    def test_nothing_is_picked_beforehand_with_two_drives(self):
        empty = dict(install.FAKE[0], path="/dev/sda", model="EMPTY", parts=0, windows=False, bitlocker=False, free=128 * 10**9)
        alone = install.recommend([empty])[0]
        self.assertIn("already selected", alone["steps"][0])
        for o in install.recommend([install.FAKE[0], empty]):
            self.assertNotIn("already selected", " ".join(o["steps"]))
        beside = install.recommend([install.FAKE[0], empty])[0]
        self.assertIn("pick “EMPTY”", beside["steps"][0])

    def test_partition_conf_is_written_whole(self):
        s = (HOOKS / "0060-dantevera-snapshots.hook.chroot").read_text(encoding="utf-8")
        conf = re.search(r'cat > "\$P" <<\'YAML\'\n(.*?)\nYAML\n', s, re.S).group(1)
        self.assertIn('defaultFileSystemType: "btrfs"', conf)
        self.assertRegex(conf, r'(?m)^efi:\n +mountPoint: "/boot/efi"')

    def test_our_slides_and_no_debian_installer(self):
        s = (HOOKS / "0100-dantevera-branding.hook.chroot").read_text(encoding="utf-8")
        self.assertIn('cp /usr/share/dantevera/calamares/show.qml "$b/show.qml"', s)
        self.assertIn("calamares-install-debian.desktop", s)
        self.assertIn('cp /usr/share/dantevera/calamares/stylesheet.qss "$b/stylesheet.qss"', s)

    def test_window_scrolls_instead_of_growing(self):
        """Hyprland doesn't let it grow: the last page's Install button was cut off."""
        art = HOOKS.parent.parent / "includes.chroot/usr/share/dantevera/calamares"
        self.assertRegex((art / "branding.desc").read_text(encoding="utf-8"), r"(?m)^windowExpanding: noexpand")


if __name__ == "__main__":
    unittest.main()
