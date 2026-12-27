"""How careful Vera must be with a command or file.

Levels:
  "safe"   - only looks at things; Vera may run it without asking
  "ask"    - changes something; Vera asks first (unless you chose Trusted mode)
  "danger" - could break the system or delete data; Vera ALWAYS asks, with a red warning
"""
import glob
import os
import re
import shlex

SAFE_COMMANDS = {
    "ls", "cat", "head", "tail", "grep", "rg", "wc", "stat", "file", "pwd", "echo", "date", "cal",
    "df", "du", "free", "uptime", "uname", "whoami", "id", "hostname", "lsusb", "lsblk", "lscpu",
    "lspci", "lsmod", "sensors", "which", "type", "env", "printenv", "ps", "pgrep", "fastfetch",
    "journalctl", "dmesg", "ping", "ip", "ss", "tree", "less", "md5sum", "sha256sum", "diff",
    "python3", "pio", "esptool", "esptool.py", "git", "nproc", "locale", "timedatectl", "realpath",
}
# Sub-commands that make an otherwise-safe tool change something.
UNSAFE_SUBCOMMANDS = {
    # config/-c can set an alias or pager that runs any command
    "git": {"push", "commit", "reset", "checkout", "clean", "rebase", "merge", "pull", "rm", "mv", "stash", "restore", "switch", "init", "clone", "add", "tag", "branch",
            "config", "-c", "apply", "am", "cherry-pick", "revert", "worktree", "submodule", "update-ref", "filter-branch", "gc", "prune"},
    "journalctl": {"--rotate", "--flush", "--sync", "--relinquish-var"},
    "ip": {"add", "del", "set", "flush", "change", "replace"},
    "timedatectl": {"set-time", "set-timezone", "set-ntp", "set-local-rtc"},
    "pio": {"run", "upgrade", "update", "pkg", "project", "remote"},
    "esptool": {"write_flash", "write-flash", "erase_flash", "erase-flash", "erase_region", "burn_efuse", "merge_bin"},
    "esptool.py": {"write_flash", "write-flash", "erase_flash", "erase-flash", "erase_region", "burn_efuse", "merge_bin"},
}
# Read-only forms of common tools.
SAFE_PREFIXES = [
    ("systemctl", "status"), ("systemctl", "is-active"), ("systemctl", "list-units"), ("systemctl", "--user", "status"),
    ("hyprctl", "clients"), ("hyprctl", "monitors"), ("hyprctl", "version"), ("hyprctl", "activewindow"), ("hyprctl", "workspaces"),
    ("playerctl", "status"), ("playerctl", "metadata"), ("wpctl", "status"), ("nmcli", "device", "status"),
    ("nmcli", "connection", "show"), ("bluetoothctl", "devices"), ("bluetoothctl", "info"), ("apt", "list"),
    ("apt", "show"), ("apt", "search"), ("apt-cache",), ("dpkg", "-l"), ("dpkg", "-L"), ("pip", "list"), ("pipx", "list"),
    ("dantevera-glove", "--list"), ("dantevera-glove", "--status"), ("python3", "--version"), ("python3", "-V"),
]
DANGER_COMMANDS = {
    "sudo", "su", "doas", "pkexec", "rm", "rmdir", "shred", "dd", "mkfs", "fdisk", "parted", "sfdisk", "wipefs",
    "chown", "chgrp", "shutdown", "reboot", "poweroff", "halt", "kill", "killall", "pkill", "mount",
    "umount", "crontab", "useradd", "userdel", "usermod", "passwd", "visudo", "iptables", "nft", "ufw",
}
DANGER_PATTERNS = [
    r"\|\s*(ba|z|da)?sh\b", r"curl[^|]*\|", r"wget[^|]*\|", r">\s*/(etc|usr|boot|bin|sbin|lib|dev|sys|proc)/",
    r":\(\)\s*\{", r"--no-preserve-root", r"\bmkfs\.", r"/dev/sd[a-z]", r"/dev/nvme", r"\bformat\b",
]
SENSITIVE_PATHS = [r"/\.ssh(/|$)", r"\.pem$", r"id_(rsa|ed25519|ecdsa|dsa)", r"/\.gnupg(/|$)", r"/etc/g?shadow",
                   r"/\.config/dantevera/vera\.json$", r"/\.config/dantevera/remote-help\.json$",
                   r"/\.local/share/dantevera/remote-help(/|$)", r"/etc/dantevera/pin(/|$)",
                   r"/\.?mozilla/.*(key4|logins|cookies\.sqlite)", r"/\.password-store(/|$)", r"\.kdbx$", r"/\.netrc$",
                   r"/(google-chrome|chromium|BraveSoftware/[^/]+|microsoft-edge)/.*/(Cookies|Login Data|Web Data)$",
                   r"/\.local/share/keyrings(/|$)", r"/\.git-credentials$", r"/\.config/gh(/|$)",
                   r"/\.docker/config\.json$", r"/\.aws(/|$)", r"/\.kube/config$"]
# Folders that hold secrets: searching or copying a folder above or inside them reads them too.
SECRET_PLACES = ["~/.ssh", "~/.gnupg", "~/.config/dantevera/vera.json", "~/.config/dantevera/remote-help.json",
                 "~/.local/share/dantevera/remote-help", "~/.local/share/keyrings", "~/.password-store",
                 "~/.git-credentials", "~/.netrc", "~/.config/gh", "~/.docker", "~/.aws", "~/.kube", "~/.mozilla",
                 "~/.config/mozilla", "~/.var/app",
                 "~/.config/google-chrome", "~/.config/chromium", "~/.config/BraveSoftware", "~/.config/microsoft-edge"]
# Tools that read every file under a folder (with their "recursive" switch where they need one).
RECURSIVE_READERS = {"grep": True, "egrep": True, "fgrep": True, "zgrep": True, "cp": True, "rg": False, "ag": False,
                     "ack": False, "tar": False, "zip": False, "7z": False, "rsync": False, "scp": False, "rclone": False}
INTERPRETERS = {"python3", "python", "bash", "sh", "dash", "zsh", "perl", "node", "ruby", "php", "lua"}


# Commands that run another command given after them ("env rm -rf ~", "nohup sudo …"): the command
# they run is judged instead, and the wrapper itself counts as a change.
WRAPPERS = {"env", "command", "builtin", "exec", "nice", "nohup", "time", "timeout", "xargs", "stdbuf", "ionice",
            "setsid", "busybox", "watch", "chrt", "taskset", "flock", "unbuffer", "script", "systemd-run", "firejail",
            "parallel", "sg", "runuser", "chroot", "unshare", "nsenter", "faketime", "caffeinate", "strace", "ltrace"}
SHELLS = {"sh", "bash", "dash", "zsh", "fish", "ksh"}
# Words that must never run without asking, wherever they appear in a command that already needs asking
# ("env -u X rm …", "timeout -s KILL 5 rm …", "script -c 'rm …'", "awk 'BEGIN{system(\"rm …\")}'").
DANGER_WORDS = DANGER_COMMANDS | {"apt", "apt-get", "aptitude", "dpkg"}


def _unwrap(words):
    """Drop wrapper commands and their options/values. Returns (words left, was wrapped)."""
    wrapped = False
    while words and os.path.basename(words[0]) in WRAPPERS:
        wrapped = True
        words = words[1:]
        while words and (words[0].startswith("-") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0])
                         or re.match(r"^\d+(\.\d+)?[smhd]?$", words[0])):
            words = words[1:]
    return words, wrapped


def _tokens(text):
    """Every word-like piece of a command, inside quotes and after = too (for the safety scans)."""
    return [t for t in re.split(r"[\s'\"(){}\[\];|&=`,<>]+|\$(?=\()", text) if t]


def _resolve(word, cwd):
    w = os.path.expandvars(os.path.expanduser(word.lstrip("$") if word.startswith("$'") else word))
    return os.path.normpath(w if os.path.isabs(w) else os.path.join(cwd, w))


def _sensitive(path):
    for q in {path, os.path.realpath(path)}:
        if any(re.search(pat, q) for pat in SENSITIVE_PATHS):
            return True
    return False


def _paths(word, cwd):
    """The path a word names, and what it matches if it is a pattern like ~/.ss*/*."""
    p = _resolve(word, cwd)
    out = [p]
    if any(c in word for c in "*?["):
        out += glob.glob(p)[:200]
    return out


def _touches_secret(tokens, cwd):
    return any(_sensitive(p) for t in tokens if t and not t.startswith("-") for p in _paths(t, cwd))


def _above_secret(path):
    for place in SECRET_PLACES:
        s = os.path.normpath(os.path.expanduser(place))
        if s == path or s.startswith(path.rstrip(os.sep) + os.sep) or path.startswith(s + os.sep):
            return True
    return False


def _script_touches_secret(path):
    """A script Vera wrote (or any small script) that would read secrets when run."""
    try:
        if os.path.isfile(path) and os.path.getsize(path) < 1_000_000:
            with open(path, errors="replace") as f:
                text = f.read()
            return _touches_secret(_tokens(text), os.path.dirname(path))
    except OSError:
        pass
    return False


def _parts(command):
    # Split on ; && || | and newlines into simple commands.
    return [p.strip() for p in re.split(r"\|\||&&|;|\||\n", command) if p.strip()]


def command_level(command, workspace=None):
    cmd = command.strip()
    if not cmd:
        return "safe"
    # Throwing output away (2>/dev/null, &>/dev/null, >/dev/null 2>&1) changes nothing.
    cmd = re.sub(r"(\d|&)?>>?\s*/dev/(null|stdout|stderr)\b|\d>&\d", " ", cmd).strip()
    for pat in DANGER_PATTERNS:
        if re.search(pat, cmd):
            return "danger"
    # Commands nested in $(...) or `...` are judged on their own too.
    for inner in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", cmd):
        if command_level(inner[0] or inner[1], workspace) == "danger":
            return "danger"
    level = "safe"
    if re.search(r"(^|[^2&])>|>>|\$\(|`|\$'|\\x[0-9a-fA-F]{2}|\\[0-7]{3}", cmd):
        level = "ask"   # writes to files, runs nested commands, or spells words in code (\x2e = ".")
    cwd = workspace or os.getcwd()
    for part in _parts(re.sub(r"[$]?\(|\)|`", " ", cmd)):
        try:
            words = shlex.split(part)
        except ValueError:
            # A quote cut in two by ; or | inside it ("a;b"): still look at the other parts and
            # the words here, so a dangerous command after it is never missed.
            level = "ask"
            words = re.sub(r"[\"']", " ", part).split()
        # Secrets (SSH keys, Vera's own key, Remote Help's keys, browser logins) are never read without
        # asking, whatever the program: its output would go to the AI service.
        if _touches_secret(words + _tokens(part), cwd):
            return "danger"
        # skip leading VAR=value assignments
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            continue
        if os.path.basename(words[0]) in ("cd", "pushd"):   # later parts run in that folder
            cwd = _resolve(words[1] if len(words) > 1 else "~", cwd)
            level = "ask" if level == "safe" else level
            continue
        part_level = _part_level(words, workspace, cwd)
        if part_level == "danger":
            return "danger"
        if part_level == "ask":
            # Anything that needs asking anyway and mentions rm, sudo, dd… anywhere (behind a wrapper's
            # options, inside quotes, in a script it runs) always asks, with the red warning.
            if any(os.path.basename(t) in DANGER_WORDS for t in _tokens(part)):
                return "danger"
            level = "ask"
    return level


def _part_level(words, workspace, cwd):
    """How careful to be with one simple command (no ; | &&)."""
    if os.path.basename(words[0]) == "env" and all(re.match(r"^-|^[A-Za-z_][A-Za-z0-9_]*=", w) for w in words[1:]):
        return "safe"  # plain "env": just lists the settings
    words, wrapped = _unwrap(words)
    if not words:
        return "ask" if wrapped else "safe"
    level = "ask" if wrapped else "safe"
    prog = os.path.basename(words[0])
    if prog in DANGER_COMMANDS:
        return "danger"
    if prog in RECURSIVE_READERS:
        needs_switch = RECURSIVE_READERS[prog]
        recursive = not needs_switch or any(w in ("-r", "-R", "-a", "--recursive", "--archive", "--dereference-recursive")
                                            or re.match(r"^-[A-Za-z]*[rRa][A-Za-z]*$", w) for w in words[1:])
        if recursive and any(_above_secret(_resolve(w, cwd)) for w in words[1:] if not w.startswith("-")):
            return "danger"
        if prog in ("rg", "ag", "ack") and not [w for w in words[1:] if not w.startswith("-")][1:] \
                and _above_secret(cwd):
            return "danger"   # searching the folder it's in
    if prog in INTERPRETERS or (words[0].startswith(("./", "/")) or os.sep in words[0]):
        if any(_script_touches_secret(_resolve(w, cwd)) for w in words if not w.startswith("-")):
            return "danger"
    if prog == "find":
        if any(w in ("-delete", "-fdelete") for w in words):
            return "danger"   # find … -delete removes files, like rm
        if any(w in ("-exec", "-execdir", "-ok", "-okdir") for w in words):
            return "ask"
        return level
    if prog in SHELLS:   # sh -c "…": judge what it runs
        if "-c" in words[1:]:
            i = words.index("-c", 1)
            if i + 1 < len(words) and command_level(words[i + 1], workspace) == "danger":
                return "danger"
        return "ask"
    if prog == "journalctl" and any(w.startswith("--vacuum") for w in words):
        return "ask"
    if prog == "chmod":
        targets = [w for w in words[1:] if not w.startswith("-") and not re.match(r"^[ugoa]*[-+=][rwxXst]*$|^[0-7]{3,4}$", w)]
        if workspace:  # Vera's commands run inside her workspace
            targets = [t if os.path.isabs(os.path.expanduser(t)) else os.path.join(workspace, t) for t in targets]
        if any(w in ("-R", "--recursive") for w in words) or not targets:
            return "danger"
        if workspace and all(_inside(t, workspace) for t in targets):
            return level  # Vera's own files, e.g. making her script runnable
        if all(_inside(t, "~") for t in targets):
            return "ask"
        return "danger"
    if prog in ("apt", "apt-get", "dpkg") and not any(tuple(words[:len(p)]) == p for p in SAFE_PREFIXES):
        return "danger"
    if prog == "systemctl" and any(w in words for w in ("stop", "disable", "mask", "isolate", "poweroff", "reboot")):
        return "danger"
    if any(tuple([prog] + words[1:len(p)]) == p for p in SAFE_PREFIXES):
        return level
    if prog in SAFE_COMMANDS:
        bad = UNSAFE_SUBCOMMANDS.get(prog, set())
        if any(w in bad for w in words[1:]):
            return "ask"
        if prog == "python3" and len(words) > 1 and words[1] not in ("--version", "-V"):
            return "ask"  # running a script can do anything
        return level
    return "ask"


SECRET_WORDS = re.compile(r"pass(word|wd|phrase|code)|api[_ -]?key|\btokens?\b|secret|private key|"
                          r"wi-?fi key|\bpsk\b|recovery (code|key)|seed phrase|credit card|\bcvv\b|"
                          r"\bpin (code|number|is)\b", re.I)
SECRET_SHAPES = re.compile(r"\bPIN\b|\b(sk-[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|"
                           r"xox[abpr]-[A-Za-z0-9-]{10,}|(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{32,})\b")


def looks_secret(text):
    """True if a note Vera was asked to remember looks like (or talks about) a password or key.
    Those are never stored, so it errs on the careful side."""
    return bool(SECRET_WORDS.search(text) or SECRET_SHAPES.search(text))


def write_private(path, text, append=False):
    """Write a file only you can read (mode 600) from the first byte: chats, memory, the API key."""
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC)
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)   # an older file may have been made readable by others
        with os.fdopen(fd, "a" if append else "w") as f:
            fd = None
            f.write(text)
    finally:
        if fd is not None:
            os.close(fd)


def _inside(path, folder):
    p = os.path.realpath(os.path.expanduser(path))
    f = os.path.realpath(os.path.expanduser(folder))
    return p == f or p.startswith(f + os.sep)


def path_level(path, writing, workspace):
    p = os.path.realpath(os.path.expanduser(path))
    for pat in SENSITIVE_PATHS:
        if re.search(pat, p):
            return "danger"
    if writing:
        ws = os.path.realpath(workspace)
        if p == ws or p.startswith(ws + os.sep):
            return "safe"
        home = os.path.realpath(os.path.expanduser("~"))
        if p.startswith(home + os.sep):
            return "ask"
        return "danger"
    return "safe"
