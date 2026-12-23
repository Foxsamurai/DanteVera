"""What's new: reading the update notes and saying it once. Run: python3 -m unittest discover tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import whatsnew as wn  # noqa: E402

NOTES = """# DanteVera changes

## Update 3 · files & <friends>
- New: send files
  to a friend
- Safer Vera: asks first
- Something else: with a colon

## Update 2 · older
- Fixed: a thing
"""


class WhatsNewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.notes = Path(tmp.name) / "CHANGES.md"
        self.notes.write_text(NOTES, encoding="utf-8")
        p = mock.patch.dict(os.environ, {"DV_CHANGES": str(self.notes), "XDG_STATE_HOME": tmp.name})
        p.start()
        self.addCleanup(p.stop)

    def check(self, answer=""):
        with mock.patch.object(wn.subprocess, "run", return_value=mock.Mock(stdout=answer)) as run, \
                mock.patch.object(wn.os, "execvp") as start:
            wn.check()
        return run, start

    def test_parse(self):
        u = wn.load()
        self.assertEqual([(x["n"], x["title"]) for x in u], [(3, "files & <friends>"), (2, "older")])
        self.assertEqual(u[0]["items"], [{"kind": "New", "text": "Send files to a friend"}, {"kind": "Safer", "text": "Vera: asks first"},
                                         {"kind": "", "text": "Something else: with a colon"}])

    def test_new_pc_says_nothing(self):
        self.assertFalse(self.check()[0].called)
        self.assertEqual(wn.seen(), 3)

    def test_says_it_once_and_opens(self):
        wn.mark(2)
        run, start = self.check("show\n")
        self.assertEqual(run.call_args[0][0][-1], "Files &amp; &lt;friends>")
        start.assert_called_once_with("dantevera-whatsnew", ["dantevera-whatsnew"])
        self.assertEqual(os.environ["DV_APP_QUERY"], "since=2")
        self.assertFalse(self.check()[0].called)

    def test_real_notes(self):
        """The notes that ship: every update has a title and points, numbered once each, newest first."""
        u = wn.parse((ROOT / "packaging/CHANGES.md").read_text(encoding="utf-8"))
        nums = [x["n"] for x in u]
        self.assertEqual(nums, sorted(set(nums), reverse=True))
        self.assertTrue(all(x["title"] and x["items"] for x in u), [x["n"] for x in u if not (x["title"] and x["items"])])

    def test_no_notes(self):
        self.notes.unlink()
        self.assertEqual(wn.load(), [])
        self.assertFalse(self.check()[0].called)


if __name__ == "__main__":
    unittest.main()
