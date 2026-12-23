"""Every DanteVera command that the system starts (Hyprland keys and start-up, taskbar buttons, Start menu
entries, desktop icons, the menu scripts, Python backends) must exist in the package. A typo or a removed
command would otherwise only show up as a key or button that silently does nothing. Run anywhere."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
C = ROOT / "config" / "includes.chroot"
BIN = C / "usr" / "bin"

# A DanteVera command at the start of something that gets run.
CMD = r"(dantevera-[a-z0-9]+(?:-[a-z0-9]+)*)"
PATTERNS = {
    "hypr": re.compile(r"^\s*(?:exec(?:-once|-shutdown)?\s*=|bind[a-z]*\s*=[^#\n]*?,\s*exec\s*,)\s*(?:[A-Z_]+=\S+\s+)*" + CMD, re.M),
    "desktop": re.compile(r"^(?:Exec|TryExec)=(?:env\s+(?:[A-Z_]+=\S+\s+)*)?" + CMD, re.M),
    "json": re.compile(r'"(?:on-click[a-z-]*|on-scroll-[a-z]+|exec|exec-if|exec-on-event|command)"\s*:\s*"' + CMD),
    # Python: a list argument to subprocess / Popen / os.exec*, e.g. ["dantevera-settings", page]
    "py": re.compile(r'(?:\[|\(\s*)"' + CMD + r'"\s*[,\]]'),
    # shell: a command word at a line start, after ; && || | & $( or a case label's )
    "sh": re.compile(r'(?:^|[;&|(]\s*|\)\s+|\bexec\s+|\bthen\s+|\bdo\s+|\belse\s+)' + CMD + r'\b(?![.\-/])', re.M),
}
# Names that look like commands but are other things (packages, files, services).
NOT_COMMANDS = {"dantevera-check-updates", "dantevera-archive-keyring", "dantevera-hyprbars", "dantevera-taskbar",
                "dantevera-dxvk", "dantevera-mousevera"}


def kind(p: Path):
    if p.suffix == ".desktop":
        return "desktop"
    if p.suffix in (".json", ".jsonc"):
        return "json"
    if p.suffix == ".conf" and "hypr" in p.parts:
        return "hypr"
    if p.suffix == ".py":
        return "py"
    try:
        with p.open("rb") as f:
            first = f.readline()
    except OSError:
        return None
    if first.startswith(b"#!") and b"python" in first:
        return "py"
    if first.startswith(b"#!") and re.search(rb"\b(ba|da)?sh\b", first):
        return "sh"
    if p.suffix == ".sh":
        return "sh"
    return None


class CommandsExistTest(unittest.TestCase):
    def test_every_started_command_exists(self):
        have = {f.name for f in BIN.iterdir()}
        missing, checked = [], 0
        for p in sorted(C.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            k = kind(p)
            if not k:
                continue
            text = p.read_text(errors="replace")
            for m in PATTERNS[k].finditer(text):
                name = m.group(1)
                checked += 1
                if name not in have and name not in NOT_COMMANDS:
                    line = text.count("\n", 0, m.start()) + 1
                    missing.append(f"{p.relative_to(ROOT)}:{line}: {name}")
        self.assertGreater(checked, 50, "the check found almost nothing: are the patterns still right?")
        self.assertEqual(missing, [], "commands that don't exist in usr/bin:\n" + "\n".join(missing))

    def test_catches_a_typo(self):
        self.assertEqual(PATTERNS["hypr"].findall("bind = $mod, E, exec, dantevera-filez --x\n"), ["dantevera-filez"])
        self.assertEqual(PATTERNS["desktop"].findall("Exec=dantevera-setingz %U\n"), ["dantevera-setingz"])
        self.assertEqual(PATTERNS["json"].findall('"on-click": "dantevera-strat"'), ["dantevera-strat"])
        self.assertEqual(PATTERNS["py"].findall('subprocess.Popen(["dantevera-x", a])'), ["dantevera-x"])
        self.assertEqual(PATTERNS["sh"].findall('a && dantevera-y --q\n'), ["dantevera-y"])
        self.assertEqual(PATTERNS["sh"].findall('f=/etc/dantevera-y.conf\n'), [])

    def test_commands_are_runnable_scripts(self):
        """Each command starts with #! (build-debs makes them executable; without #! they still fail)."""
        bad = [f.name for f in BIN.iterdir() if f.is_file() and not f.read_bytes().startswith(b"#!")]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
