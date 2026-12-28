"""The snapshot before apt changes anything, with a pretend Timeshift as strict as the real one (24.06).
Run: python3 -m unittest discover tests"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "config/includes.chroot/usr/lib/dantevera"
TIMESHIFT = r"""#!/bin/bash
echo "$*" >> "$T/calls"
args=("$@")
for i in "${!args[@]}"; do
    if [ "${args[i]}" = --tags ] && [[ ! "${args[i+1]}" =~ ^[BHDWM]$ ]]; then
        echo "E: Unknown value specified for option --tags (${args[i+1]})."; exit 1
    fi
done
case "$1" in
    --create) [ ! -e "$T/broken" ] || { echo "E: Device not mounted"; exit 1; }
              n=$(( $(cat "$T/n" 2>/dev/null || echo 0) + 1 )); echo $n > "$T/n"
              echo "$n    >  2026-12-0${n}_10-00-00  O     Before software changes" >> "$T/list" ;;
    --list) cat "$T/list" 2>/dev/null ;;
    --delete) sed -i "/$3/d" "$T/list" ;;
esac
"""


@unittest.skipUnless(os.name == "posix", "needs a shell")
class BeforeApt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        for d in ("bin", "etc/timeshift"):
            (self.t / d).mkdir(parents=True)
        for name, body in (("timeshift", TIMESHIFT), ("df", "#!/bin/bash\necho x\necho 'd 100000000 1 90000000 1% /'\n")):
            (self.t / "bin" / name).write_text(body)
            (self.t / "bin" / name).chmod(0o755)
        self.conf = self.t / "etc/timeshift/timeshift.json"
        self.conf.write_text('{\n  "btrfs_mode" : "true"\n}\n')
        self.stamp = self.t / "var/lib/dantevera/last-apt-snapshot"

    def run_it(self):
        env = dict(os.environ, T=str(self.t), DV_ROOT=str(self.t), PATH=f"{self.t}/bin:{os.environ['PATH']}")
        r = subprocess.run(["sh", str(LIB / "snapshot-before-apt")], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)        # never stops apt
        return r.stdout

    def snapshots(self):
        p = self.t / "list"
        return p.read_text().splitlines() if p.exists() else []

    def test_takes_one_and_not_again_at_once(self):
        self.assertNotIn("didn't work", self.run_it())
        self.assertEqual(len(self.snapshots()), 1)
        self.run_it()
        self.assertEqual(len(self.snapshots()), 1)

    def test_keeps_the_newest_three(self):
        for _ in range(5):
            self.run_it()
            self.stamp.unlink()
        self.assertEqual([s.split()[0] for s in self.snapshots()], ["3", "4", "5"])

    def test_says_so_when_it_fails_and_tries_again_next_time(self):
        (self.t / "broken").touch()
        out = self.run_it()
        self.assertIn("didn't work", out)
        self.assertIn("Device not mounted", out)
        (self.t / "broken").unlink()
        self.run_it()
        self.assertEqual(len(self.snapshots()), 1)

    def test_nothing_without_btrfs(self):
        self.conf.write_text('{\n  "btrfs_mode" : "false"\n}\n')
        self.assertEqual(self.run_it(), "")
        self.conf.unlink()
        self.assertEqual(self.run_it(), "")
        self.assertFalse((self.t / "calls").exists())

    def test_setup_asks_in_a_way_timeshift_accepts(self):
        for f in ("snapshots-setup", "snapshot-before-apt"):
            code = re.sub(r"#.*", "", (LIB / f).read_text())
            self.assertEqual([t for t in re.findall(r"--tags (\S+)", code) if t not in ("B", "H", "D", "W", "M")], [], f)


if __name__ == "__main__":
    unittest.main()
