"""How careful Vera must be with a command or file.

Levels:
  "safe"   - only looks at things; Vera may run it without asking
  "ask"    - changes something; Vera asks first (unless you chose Trusted mode)
  "danger" - could break the system or delete data; Vera ALWAYS asks, with a red warning
"""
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
    "git": {"push", "commit", "reset", "checkout", "clean", "rebase", "merge", "pull", "rm", "mv", "stash", "restore", "switch", "init", "clone", "add", "tag", "branch"},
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
SENSITIVE_PATHS = [r"/\.ssh(/|$)", r"\.pem$", r"id_(rsa|ed25519|ecdsa)", r"/\.gnupg(/|$)", r"/etc/shadow", r"/\.config/dantevera/vera\.json$",
                   r"\.mozilla/.*(key4|logins)", r"/\.password-store(/|$)", r"\.kdbx$", r"/\.netrc$"]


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
    if re.search(r"(^|[^2&])>|>>|\$\(|`", cmd):  # writes to files, or runs nested commands
        level = "ask"
    for part in _parts(re.sub(r"[$]?\(|\)|`", " ", cmd)):
        try:
            words = shlex.split(part)
        except ValueError:
            return "ask"
        # skip leading VAR=value assignments
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            continue
        prog = os.path.basename(words[0])
        if prog in DANGER_COMMANDS:
            return "danger"
        if prog == "chmod":
            targets = [w for w in words[1:] if not w.startswith("-") and not re.match(r"^[ugoa]*[-+=][rwxXst]*$|^[0-7]{3,4}$", w)]
            if workspace:  # Vera's commands run inside her workspace
                targets = [t if os.path.isabs(os.path.expanduser(t)) else os.path.join(workspace, t) for t in targets]
            if any(w in ("-R", "--recursive") for w in words) or not targets:
                return "danger"
            if workspace and all(_inside(t, workspace) for t in targets):
                continue  # Vera's own files, e.g. making her script runnable
            if all(_inside(t, "~") for t in targets):
                level = "ask"
                continue
            return "danger"
        if prog in ("apt", "apt-get", "dpkg") and not any(tuple(words[:len(p)]) == p for p in SAFE_PREFIXES):
            return "danger"
        if prog == "systemctl" and any(w in words for w in ("stop", "disable", "mask", "isolate", "poweroff", "reboot")):
            return "danger"
        if any(tuple([prog] + words[1:len(p)]) == p for p in SAFE_PREFIXES):
            continue
        if prog in SAFE_COMMANDS:
            bad = UNSAFE_SUBCOMMANDS.get(prog, set())
            if any(w in bad for w in words[1:]):
                level = "ask"
            if prog == "python3" and len(words) > 1 and words[1] not in ("--version", "-V"):
                level = "ask"  # running a script can do anything
            if prog == "find" and any(w in ("-delete", "-exec", "-execdir", "-ok") for w in words):
                level = "ask"
            continue
        if prog == "find":
            if any(w in ("-delete", "-exec", "-execdir", "-ok") for w in words):
                level = "ask"
            continue
        level = "ask"
    return level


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
