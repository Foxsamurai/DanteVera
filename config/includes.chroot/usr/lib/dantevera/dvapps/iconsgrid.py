"""The desktop icons' logic, without any drawing (so it can be tested anywhere):
the icon grid, where each icon goes, which folder each screen shows, the saved positions file,
reading pcmanfm-qt's old positions, and the keyboard focus rule.

Used by dvapps/icons.py (the program dantevera-icons)."""
import json
import os
import re
from pathlib import Path

HOME = Path.home()
CFG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
POSITIONS = CFG / "dantevera" / "desktop-icons.json"
PCMANFM = CFG / "pcmanfm-qt" / "dantevera"
PCMANFM_DEFAULTS = Path("/usr/share/dantevera/pcmanfm-qt-settings.conf")
COLUMN_CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "dantevera" / "desktop-column"

TRASH = "trash-can.desktop"          # the Trash's name: the same as pcmanfm-qt's, so its place carries over
MAIN_ONLY = {TRASH, "browser.desktop"}   # stay on the main screen (Trash, Firefox)
SCREEN_FOLDER = re.compile(r"^Screen ([2-9]|[1-9]\d)$")

SIDE = 12          # empty edge around the grid (the taskbar's space is already left out)
BASE_GAP = 4       # pcmanfm-qt's base side gap; DesktopCellMargins widens it


# ------------------------------------------------------------------ screens and folders
def screen_dir(desktop, n):
    """The folder screen n shows: the Desktop for the main screen, Desktop/Screen N for the others."""
    desktop = Path(desktop)
    return desktop if n <= 1 else desktop / f"Screen {n}"


def hidden_on_main(name, screens):
    """Names the main screen leaves out: the other screens' folders (while that screen is there) and
    pcmanfm-qt's own Trash file (the Trash is drawn by us)."""
    if name == TRASH:
        return True
    m = SCREEN_FOLDER.match(name)
    return bool(m) and int(m.group(1)) <= screens


def shape(width, height):
    return "landscape" if width >= height else "portrait"


def order_monitors(gdk_geoms, hypr_monitors=None, settings=None, screen_order=None):
    """Which GDK monitor is screen 1, 2, 3…: DanteVera's screen order (leftmost first, by the saved
    arrangement) when Hyprland tells us its monitors, else left to right by position.
    gdk_geoms: [(x, y, w, h)]. Returns the indices of gdk_geoms in screen order."""
    idx = list(range(len(gdk_geoms)))
    by_pos = sorted(idx, key=lambda i: (gdk_geoms[i][0], gdk_geoms[i][1]))
    if not hypr_monitors or not screen_order:
        return by_pos
    try:
        ordered = screen_order(settings, hypr_monitors)
    except Exception:
        return by_pos
    out = []
    for m in ordered:
        for i in idx:
            if i not in out and (gdk_geoms[i][0], gdk_geoms[i][1]) == (m.get("x"), m.get("y")):
                out.append(i)
                break
    return out + [i for i in by_pos if i not in out]


# ------------------------------------------------------------------ the grid
class Grid:
    """Cells fitted to the open area like Windows: as many columns as fit, widened so they fill the
    width edge to edge; rows likewise (a little taller at most, so tall screens don't get big gaps)."""

    def __init__(self, width, height, column=100, row=104):
        self.width, self.height = width, height
        avail_w = max(1, width - 2 * SIDE)
        avail_h = max(1, height - 2 * SIDE)
        self.cols = max(1, int(avail_w // column))
        self.rows = max(1, int(avail_h // row))
        self.pitch_x = avail_w / self.cols
        self.pitch_y = min(avail_h / self.rows, row * 1.25)
        self.left = SIDE + (avail_w - self.cols * self.pitch_x) / 2
        self.top = SIDE

    def rect(self, col, row):
        return (self.left + col * self.pitch_x, self.top + row * self.pitch_y, self.pitch_x, self.pitch_y)

    def cell_at(self, x, y, clamp=True):
        col = int((x - self.left) // self.pitch_x)
        row = int((y - self.top) // self.pitch_y)
        if clamp:
            col = max(0, min(self.cols - 1, col))
            row = max(0, min(self.rows - 1, row))
        return col, row

    def inside(self, col, row):
        return 0 <= col < self.cols and 0 <= row < self.rows

    def cells(self):
        """Every cell, down each column first (like Windows fills a new desktop)."""
        for c in range(self.cols):
            for r in range(self.rows):
                yield c, r


def place(names, saved, grid, pending=None):
    """Where each icon goes: its saved cell when that is on the grid and still free (first come first
    served), else the first free cell. Icons beyond a full grid go into extra columns off to the right.
    names: in the order new icons should fill in. Returns {name: (col, row)}."""
    pending = pending or {}
    out, taken = {}, set()
    for source in (pending, saved):
        for name in names:
            if name in out or name not in source:
                continue
            try:
                c, r = (int(v) for v in source[name])
            except (TypeError, ValueError):
                continue
            if grid.inside(c, r) and (c, r) not in taken:
                out[name] = (c, r)
                taken.add((c, r))
    free = (cell for cell in grid.cells() if cell not in taken)
    extra = grid.cols
    for name in names:
        if name in out:
            continue
        cell = next(free, None)
        if cell is None:  # the grid is full: keep counting cells past the right edge
            cell = (extra + len(out) // grid.rows, len(out) % grid.rows)
        out[name] = cell
        taken.add(cell)
    return out


def move_group(placement, moving, anchor, target, grid):
    """Drop the icons in `moving` so that `anchor` lands on `target`, keeping their arrangement.
    Icons that would leave the grid or land on another icon take the nearest free cell instead.
    Returns the new placement (a copy)."""
    out = dict(placement)
    ac, ar = placement[anchor]
    dc, dr = target[0] - ac, target[1] - ar
    for name in moving:
        out.pop(name, None)
    taken = set(out.values())
    # the anchor first, then the others in reading order
    order = [anchor] + sorted((n for n in moving if n != anchor), key=lambda n: (placement[n][0], placement[n][1]))
    for name in order:
        c, r = placement[name]
        want = (c + dc, r + dr)
        if not grid.inside(*want) or want in taken:
            want = nearest_free(want, taken, grid)
        out[name] = want
        taken.add(want)
    return out


def nearest_free(cell, taken, grid):
    c0 = max(0, min(grid.cols - 1, cell[0]))
    r0 = max(0, min(grid.rows - 1, cell[1]))
    best = None
    for c, r in grid.cells():
        if (c, r) in taken:
            continue
        d = (c - c0) ** 2 + (r - r0) ** 2
        if best is None or d < best[0]:
            best = (d, (c, r))
    return best[1] if best else (grid.cols + len(taken), 0)


def neighbour(placement, current, direction):
    """Arrow keys: the icon next to `current` in that direction (left, right, up, down), or None."""
    if current not in placement:
        return None
    c0, r0 = placement[current]
    best = None
    for name, (c, r) in placement.items():
        if name == current:
            continue
        dc, dr = c - c0, r - r0
        if direction == "left" and dc < 0:
            key = (-dc, abs(dr))
        elif direction == "right" and dc > 0:
            key = (dc, abs(dr))
        elif direction == "up" and dr < 0 and dc == 0:
            key = (-dr, 0)
        elif direction == "down" and dr > 0 and dc == 0:
            key = (dr, 0)
        else:
            continue
        if direction in ("left", "right") and dr != 0:
            key = (key[0], key[1] + 1000)  # prefer the same row
        if best is None or key < best[0]:
            best = (key, name)
    return best[1] if best else None


def find_prefix(names_in_order, prefix, after=None):
    """Type to find: the first icon (in reading order) whose label starts with what was typed;
    typing the same letter again goes to the next one."""
    p = prefix.lower()
    hits = [n for n, label in names_in_order if label.lower().startswith(p)]
    if not hits:
        return None
    if after in hits and len(set(p)) == 1 and len(hits) > 1:
        return hits[(hits.index(after) + 1) % len(hits)]
    return hits[0]


def sort_names(items, how="name", folders_first=True):
    """items: [(name, label, is_dir, kind, size, mtime)]. The Trash always comes first."""
    def key(it):
        name, label, is_dir, kind, size, mtime = it
        first = 0 if name == TRASH else 1 if name.endswith(".desktop") else 2 if (is_dir and folders_first) else 3
        if how == "type":
            k = (kind or "", label.lower())
        elif how == "size":
            k = (-(size or 0), label.lower())
        elif how == "date":
            k = (-(mtime or 0), label.lower())
        else:
            k = (label.lower(),)
        return (first,) + k
    return [it[0] for it in sorted(items, key=key)]


def unique_name(folder, name):
    """name, or "name (2).ext", "name (3).ext"… if that's taken in folder."""
    folder = Path(folder)
    if not (folder / name).exists() and not (folder / name).is_symlink():
        return name
    stem, dot, ext = name.partition(".") if not name.startswith(".") else (name, "", "")
    if not dot:
        stem, ext = name, ""
    n = 2
    while True:
        cand = f"{stem} ({n}){dot}{ext}"
        if not (folder / cand).exists():
            return cand
        n += 1


# ------------------------------------------------------------------ settings shared with pcmanfm-qt
def read_ini(text):
    """A tiny INI reader for pcmanfm-qt's (Qt) files: {section: {key: value}}, section names unescaped."""
    out, cur = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith((";", "#")):
            continue
        m = re.match(r"^\[(.*)\]$", line)
        if m:
            cur = out.setdefault(qt_unescape(m.group(1)), {})
        elif "=" in line and cur is not None:
            k, v = line.split("=", 1)
            cur[k.strip()] = v.strip()
    return out


def qt_unescape(key):
    """QSettings writes section names with %XX, %UXXXX and \\ for /."""
    key = key.replace("\\", "/")
    out, i = [], 0
    while i < len(key):
        if key[i] == "%" and key[i + 1:i + 2] == "U" and re.fullmatch(r"[0-9A-Fa-f]{4}", key[i + 2:i + 6]):
            out.append(chr(int(key[i + 2:i + 6], 16)))
            i += 6
        elif key[i] == "%" and re.fullmatch(r"[0-9A-Fa-f]{2}", key[i + 1:i + 3]):
            out.append(chr(int(key[i + 1:i + 3], 16)))
            i += 3
        else:
            out.append(key[i])
            i += 1
    s = "".join(out)
    try:  # %XX bytes of UTF-8
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def desktop_settings():
    """The desktop look settings, from pcmanfm-qt's settings (kept so going back to the classic
    desktop looks the same): wallpaper mode, colours, icon size, font, cell gaps."""
    s = {"WallpaperMode": "zoom", "BgColor": "#0e0f12", "FgColor": "#f4f5f7", "ShadowColor": "#000000",
         "DesktopIconSize": "48", "Font": "IBM Plex Sans,10", "DesktopCellMargins": "@Size(4 10)",
         "SortFolderFirst": "true", "Wallpaper": ""}
    for path in (PCMANFM_DEFAULTS, PCMANFM / "settings.conf"):
        try:
            s.update(read_ini(path.read_text(errors="replace")).get("Desktop", {}))
        except OSError:
            pass
    m = re.match(r"@Size\((\d+) (\d+)\)", s["DesktopCellMargins"])
    gap_x, gap_y = (int(m.group(1)), int(m.group(2))) if m else (BASE_GAP, 10)
    try:
        icon = max(16, min(256, int(s["DesktopIconSize"])))
    except ValueError:
        icon = 48
    font = s["Font"].strip('"').split(",")
    try:
        size = float(font[1]) if len(font) > 1 and float(font[1]) > 0 else 10
    except ValueError:
        size = 10
    return {"mode": s["WallpaperMode"] if s["WallpaperMode"] in ("color", "stretch", "fit", "center", "tile", "zoom") else "zoom",
            "bg": s["BgColor"], "fg": s["FgColor"], "shadow": s["ShadowColor"], "icon": icon,
            "font": f"{font[0] or 'IBM Plex Sans'} {size:g}", "gap_x": gap_x, "gap_y": gap_y,
            "folders_first": s["SortFolderFirst"].lower() == "true", "wallpaper": s["Wallpaper"]}


def cell_size(settings, line_height=16):
    """The size of one icon cell: pcmanfm-qt's column width (learned by dantevera-desktop) when known."""
    column = 0
    try:
        column = int(COLUMN_CACHE.read_text().strip())
    except (OSError, ValueError):
        pass
    if not 80 <= column <= 260:
        column = max(96, settings["icon"] + 48)
    column += 2 * (settings["gap_x"] - BASE_GAP) if settings["gap_x"] > BASE_GAP else 0
    row = settings["icon"] + 6 + 2 * line_height + 2 * settings["gap_y"]
    return column, row


# ------------------------------------------------------------------ positions file
def empty_positions():
    return {"version": 1, "screens": {}, "kept": {}, "sort": "name"}


def load_positions(path=POSITIONS):
    try:
        data = json.loads(Path(path).read_text())
        if isinstance(data, dict) and isinstance(data.get("screens"), dict):
            return {**empty_positions(), **data}
    except (OSError, ValueError):
        pass
    return None


def save_positions(data, path=POSITIONS):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def saved_for(data, screen, shp):
    return data["screens"].get(str(screen), {}).get(shp, {})


def set_saved(data, screen, shp, placement):
    data["screens"].setdefault(str(screen), {})[shp] = {n: [c, r] for n, (c, r) in placement.items()}


def keep(data, name):
    """dantevera-desktop keep NAME: a copy of every screen's layout for that screen shape."""
    data["kept"][name] = {scr: dict(shapes.get(name) or {}) for scr, shapes in data["screens"].items()}


def use(data, name):
    """dantevera-desktop use NAME: put a kept copy back."""
    for scr, pos in data["kept"].get(name, {}).items():
        if pos:
            data["screens"].setdefault(scr, {})[name] = dict(pos)


# ------------------------------------------------------------------ importing pcmanfm-qt's positions
def pcmanfm_positions(items_text, settings_text="", column_cache=0, row_hint=104):
    """Turn pcmanfm-qt's desktop-items-0.conf (pixel positions) into grid cells {name: (col, row)}.
    The old grid's left/top edge comes from WorkAreaMargins; the column pitch from the learned column
    width (with DesktopCellMargins), else from the smallest gap between icon columns."""
    items = read_ini(items_text)
    pts = {}
    for name, kv in items.items():
        m = re.match(r"@Point\((-?\d+) (-?\d+)\)", kv.get("pos", ""))
        if m:
            pts[name] = (int(m.group(1)), int(m.group(2)))
    if not pts:
        return {}
    desk = read_ini(settings_text).get("Desktop", {}) if settings_text else {}
    left0, top0 = SIDE, 32
    m = re.match(r"(\d+),\s*(\d+)", desk.get("WorkAreaMargins", ""))
    if m:
        left0, top0 = int(m.group(1)), int(m.group(2))
    m = re.match(r"@Size\((\d+) (\d+)\)", desk.get("DesktopCellMargins", ""))
    gap = int(m.group(1)) if m else BASE_GAP
    xs = sorted({x for x, _ in pts.values()})
    ys = sorted({y for _, y in pts.values()})
    left0, top0 = min(left0, xs[0]), min(top0, ys[0])
    steps_x = [b - a for a, b in zip(xs, xs[1:]) if b - a > 40]
    steps_y = [b - a for a, b in zip(ys, ys[1:]) if b - a > 40]
    if 80 <= column_cache <= 260:
        pitch_x = column_cache + 2 * (gap - BASE_GAP)
    else:
        pitch_x = min(steps_x) if steps_x else 100
    pitch_y = min(steps_y) if steps_y else row_hint
    out, taken = {}, set()
    for name, (x, y) in sorted(pts.items(), key=lambda kv: (kv[1][0], kv[1][1])):
        cell = (max(0, round((x - left0) / pitch_x)), max(0, round((y - top0) / pitch_y)))
        while cell in taken:  # two icons rounded onto one cell: the next one goes below
            cell = (cell[0], cell[1] + 1)
        out[name] = cell
        taken.add(cell)
    return out


def import_pcmanfm(base=PCMANFM, cache=COLUMN_CACHE, main_shape="landscape"):
    """First run: positions from the classic desktop, for the main screen. Its kept layouts for the
    other screen shape (from auto-rotate) come along too. Returns a positions dict."""
    data = empty_positions()
    base = Path(base)
    try:
        column = int(Path(cache).read_text().strip())
    except (OSError, ValueError):
        column = 0

    def read(p):
        try:
            return Path(p).read_text(errors="replace")
        except OSError:
            return ""
    settings = read(base / "settings.conf")
    shapes = {}
    for shp in ("landscape", "portrait"):
        kept = read(base / f"layout-{shp}.conf")
        if kept:
            grid = read(base / f"layout-{shp}.grid")
            shapes[shp] = pcmanfm_positions(kept, "[Desktop]\n" + grid if grid else settings, column)
    current = read(base / "desktop-items-0.conf")
    if current:
        shapes[main_shape] = pcmanfm_positions(current, settings, column)
    for shp, pos in shapes.items():
        if pos:
            set_saved(data, 1, shp, pos)
    return data


# ------------------------------------------------------------------ the keyboard focus rule
NONE, ON_DEMAND = "none", "on_demand"


class FocusPolicy:
    """Hyprland gives new windows no keyboard while a focused layer (like the desktop) asks for the
    keyboard. So the desktop asks for it (ON_DEMAND) only from a click on it, or while you're
    renaming, and lets go (NONE) the moment the pointer leaves, a window gets focus, a window opens,
    you start something from the desktop, or press Escape. Never for the pointer just passing over:
    Hyprland then hands the desktop the keyboard, and the window you type in goes quiet (Dec 2026).

    apply(mode) is called whenever the mode changes. focus_window(address) is called when a window
    opened while the desktop may have had the keyboard, so that window gets it. hand_back() is called
    just before letting go: it must give the keyboard to the active window. The order matters: when a
    layer that has the keyboard lets go, Hyprland 0.55 takes the keyboard away and then fails to give
    it to the window you were using, so nothing has it (Dec 2026, "clicks work but typing doesn't")."""

    def __init__(self, apply, focus_window=None, hand_back=None):
        self.apply, self.focus_window, self.hand_back = apply, focus_window, hand_back
        self.mode = NONE
        self.active = False      # clicked: the desktop is in use
        self.renaming = False

    def _set(self, mode):
        if mode != self.mode:
            self.mode = mode
            if mode == NONE and self.hand_back:
                self.hand_back()
            self.apply(mode)

    # the pointer and clicks
    def pointer_left(self):
        """The pointer went from the desktop onto a window, a bar or another screen: let go, unless
        a name is being typed. Keeping the keyboard after a click trapped it: clicking the window
        that was already active doesn't make Hyprland move the keyboard back (it only refocuses a
        *different* window), so that window took clicks but not typing until you switched windows.
        So the window gets the keyboard first (hand_back), then the desktop lets go."""
        if not self.renaming:
            self.release()

    def clicked(self):
        self.active = True
        self._set(ON_DEMAND)

    def rename_started(self):
        self.renaming = self.active = True
        self._set(ON_DEMAND)

    def rename_finished(self):
        self.renaming = False

    # letting go
    def release(self):
        self.active = self.renaming = False
        self._set(NONE)

    def escape(self):
        if self.renaming:        # Escape first cancels the rename; the next one lets go
            self.renaming = False
            return
        self.release()

    def launching(self):
        self.release()

    def window_focused(self, window_class):
        """Hyprland's activewindow event. An empty class means focus went to no window (e.g. to us)."""
        if window_class:
            self.release()

    def window_opened(self, address):
        """Hyprland's openwindow event: let go, and hand the new window the keyboard if we might have had it."""
        had = self.mode != NONE
        self.release()
        if had and self.focus_window and address:
            self.focus_window(address)
