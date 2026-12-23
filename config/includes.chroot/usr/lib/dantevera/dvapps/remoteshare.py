"""Remote Help's extras during a session: messages and files both ways, and "only let them watch".

Everything here runs inside the session's own loop (remotehelp.py), over the same encrypted connection as
the screen. A file goes in small pieces and never more than WINDOW bytes ahead of what the other side has
confirmed, so the screen keeps moving and neither side can get stuck waiting for the other to read.

  {"t":"msg","text"}                          a message
  {"t":"file","id","name","size"}             a file is coming; then frames of type 2 with its bytes
  {"t":"got","id","n"}                        the receiver has n bytes
  {"t":"filedone","id"} / {"t":"saved","id"}  all sent / safely saved
  {"t":"filestop","id","why"}                 either side gives up on this file

Received files go into Downloads/Remote Help under a cleaned-up name. They never replace a file, are never
opened by themselves and aren't runnable."""
import collections
import os
import re
import shutil
import struct
import threading
from pathlib import Path

FILE = 2                      # frame type (remotehelp.py has 0 = screen, 1 = control)
CHUNK = 32 * 1024
WINDOW = 64 * 1024
MAX_FILE = 4 * 1024 ** 3
MAX_TEXT = 2000
MAX_QUEUE = 50
WINDOWS = os.name == "nt"


def clean_text(text):
    """A message as plain text: no control characters, not endless."""
    text = "".join(c for c in str(text) if c == "\n" or (c.isprintable() and c not in "\u202a\u202b\u202d\u202e\u2066\u2067\u2068"))
    return text.strip()[:MAX_TEXT]


def safe_name(name):
    """The other side chose this name: keep only a plain file name that is fine on Linux and Windows."""
    name = re.split(r"[/\\]", clean_text(name).replace("\n", " "))[-1]
    name = re.sub(r'[<>:"|?*]', "_", name).strip(" .")
    if not name:
        return "file"
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem.split(".")[0].strip()):
        stem = "_" + stem
    ext = ext[:20]
    stem = stem[:100]
    while len(f"{stem}.{ext}".encode()) > 200:      # file systems count bytes, not letters
        stem = stem[:-1]
    return f"{stem}.{ext}" if ext else stem


class Feed:
    """A file the app's page hands over piece by piece. put() waits while enough is on its way."""
    def __init__(self, nudge, room=1 << 20):
        self.buf, self.have, self.room, self.nudge = collections.deque(), 0, room, nudge
        self.cond = threading.Condition()
        self.closed = False

    def put(self, data, timeout=60):
        with self.cond:
            if not self.cond.wait_for(lambda: self.closed or self.have < self.room, timeout) or self.closed:
                return False
            if data:
                self.buf.append(data)
                self.have += len(data)
        self.nudge()
        return True

    def read(self, n):
        """Up to n bytes, or None when the next piece isn't here yet."""
        with self.cond:
            if not self.buf:
                return None
            data = self.buf.popleft()
            if len(data) > n:
                self.buf.appendleft(data[n:])
                data = data[:n]
            self.have -= len(data)
            self.cond.notify_all()
            return data

    def close(self):
        with self.cond:
            self.closed = True
            self.cond.notify_all()


class Share:
    """One side of the extras. send(kind, data) writes a frame; event(dict) tells the screen or the red bar."""
    def __init__(self, send, event, folder, take_files=True):
        self.send, self.event, self.folder, self.take_files = send, event, folder, take_files
        self.queue = collections.deque()
        self.out = None          # the file being sent
        self.inc = None          # the file being received
        self.next_id = 1

    # --- sending (only from the session's loop)
    def say(self, text):
        text = clean_text(text)
        if text:
            self.send(1, {"t": "msg", "text": text})

    def send_path(self, path):
        p = Path(path)
        try:
            if not p.is_file():
                raise OSError("not a file")
            f = open(p, "rb")
        except OSError:
            return self.event({"kind": "failed", "way": "out", "name": p.name, "why": "read"})
        self.send_source(f, p.name, os.fstat(f.fileno()).st_size)

    def send_source(self, src, name, size, ref=None):
        """src has read(n) -> bytes, b'' (it ended) or None (not yet), and close()."""
        if size > MAX_FILE or len(self.queue) >= MAX_QUEUE:
            src.close()
            return self.event({"kind": "failed", "way": "out", "name": name, "ref": ref, "why": "big" if size > MAX_FILE else "many"})
        self.queue.append({"src": src, "name": safe_name(name), "size": size, "ref": ref, "sent": 0, "got": 0, "done": False})
        self.step()

    def step(self):
        """Send as much of the current file as the other side can take now."""
        if self.out is None:
            if not self.queue:
                return
            self.out = o = self.queue.popleft()
            o["id"], self.next_id = self.next_id, self.next_id + 1
            self.send(1, {"t": "file", "id": o["id"], "name": o["name"], "size": o["size"]})
        o = self.out
        while o["sent"] < o["size"] and o["sent"] - o["got"] < WINDOW:
            try:
                data = o["src"].read(min(CHUNK, o["size"] - o["sent"]))
            except (OSError, ValueError):
                data = b""
            if data is None:
                return
            if not data:                       # it got shorter, or the disk went away
                return self.stop_sending("read")
            self.send(FILE, data)
            o["sent"] += len(data)
        if o["sent"] == o["size"] and not o["done"]:
            o["done"] = True
            self.send(1, {"t": "filedone", "id": o["id"]})

    def stop_sending(self, why="cancelled", tell=True):
        o, self.out = self.out, None
        if o is None:
            return
        o["src"].close()
        if tell:
            self.send(1, {"t": "filestop", "id": o["id"], "why": why})
        self.event({"kind": "failed", "way": "out", "name": o["name"], "ref": o["ref"], "why": why})
        self.step()

    # --- receiving
    def handle(self, kind, body):
        """A frame that isn't screen data. True if it was one of ours."""
        if kind == FILE:
            self._piece(body)
            return True
        if not isinstance(body, dict):
            return False
        t = body.get("t")
        if t == "msg":
            text = clean_text(body.get("text", ""))
            if text:
                self.event({"kind": "msg", "text": text})
        elif t == "file":
            self._start(body)
        elif t == "filedone":
            self._finish(body.get("id"))
        elif t == "got":
            o, n = self.out, body.get("n")
            if o and o["id"] == body.get("id") and isinstance(n, int) and o["got"] <= n <= o["sent"]:
                o["got"] = n
                self.event({"kind": "progress", "way": "out", "name": o["name"], "ref": o["ref"], "n": n, "size": o["size"]})
                self.step()
        elif t == "saved":
            o = self.out
            if o and o["id"] == body.get("id") and o["done"]:
                self.out = None
                o["src"].close()
                self.event({"kind": "saved", "way": "out", "name": o["name"], "ref": o["ref"]})
                self.step()
        elif t == "filestop":
            why = body.get("why") if body.get("why") in ("cancelled", "read", "off", "big", "space", "disk") else "cancelled"
            if self.out and self.out["id"] == body.get("id"):
                self.stop_sending(why, tell=False)
            elif self.inc and self.inc["id"] == body.get("id"):
                self._drop(why, tell=False)
        else:
            return False
        return True

    def _start(self, m):
        self._drop("cancelled", tell=False)
        i, size = m.get("id"), m.get("size")
        if not isinstance(i, int) or not isinstance(size, int) or size < 0:
            raise ValueError("bad file offer")
        name = safe_name(m.get("name", ""))
        why = None
        if not self.take_files:
            why = "off"
        elif size > MAX_FILE:
            why = "big"
        else:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                if shutil.disk_usage(self.folder).free < size + 200 * 1024 ** 2:
                    why = "space"
                else:
                    part = self.folder / f".{os.urandom(6).hex()}.part"
                    f = os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb")
            except OSError:
                why = "disk"
        if why:
            self.send(1, {"t": "filestop", "id": i, "why": why})
            return self.event({"kind": "failed", "way": "in", "name": name, "why": why})
        self.inc = {"id": i, "name": name, "size": size, "n": 0, "f": f, "part": part}
        self.event({"kind": "progress", "way": "in", "name": name, "n": 0, "size": size})

    def _piece(self, data):
        r = self.inc
        if r is None:
            return              # pieces that were on their way when we gave up
        if r["n"] + len(data) > r["size"]:
            return self._drop("read")
        try:
            r["f"].write(data)
        except OSError:
            return self._drop("disk")
        r["n"] += len(data)
        self.send(1, {"t": "got", "id": r["id"], "n": r["n"]})
        self.event({"kind": "progress", "way": "in", "name": r["name"], "n": r["n"], "size": r["size"]})

    def _finish(self, i):
        r = self.inc
        if r is None or r["id"] != i:
            return
        if r["n"] != r["size"]:
            return self._drop("read")
        try:
            r["f"].close()
            path = self._keep(r["part"], r["name"])
        except OSError:
            return self._drop("disk")
        self.inc = None
        self.send(1, {"t": "saved", "id": i})
        self.event({"kind": "saved", "way": "in", "name": path.name})

    def _keep(self, part, name):
        """Give the finished file its real name, or "name (2)" if that's taken. Never replaces anything."""
        p = Path(name)
        for k in range(1, 1000):
            to = self.folder / (name if k == 1 else f"{p.stem} ({k}){p.suffix}")
            try:
                os.close(os.open(to, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))    # ours now
            except FileExistsError:
                continue
            os.replace(part, to)
            if WINDOWS:        # Windows warns before it runs a file marked as coming from elsewhere
                try:
                    with open(f"{to}:Zone.Identifier", "w") as z:
                        z.write("[ZoneTransfer]\nZoneId=3\n")
                except OSError:
                    pass
            return to
        raise OSError("no free name")

    def _drop(self, why, tell=True):
        r, self.inc = self.inc, None
        if r is None:
            return
        try:
            r["f"].close()
        except OSError:
            pass
        try:
            r["part"].unlink()
        except OSError:
            pass
        if tell:
            self.send(1, {"t": "filestop", "id": r["id"], "why": why})
        self.event({"kind": "failed", "way": "in", "name": r["name"], "why": why})

    def close(self):
        """The session is over: nothing half-finished stays behind."""
        self._drop("cancelled", tell=False)
        for o in ([self.out] if self.out else []) + list(self.queue):
            o["src"].close()
            self.event({"kind": "failed", "way": "out", "name": o["name"], "ref": o["ref"], "why": "cancelled"})
        self.out = None
        self.queue.clear()


class WatchFilter:
    """"Only let them watch": follows what the helper's viewer sends to the screen server (the VNC protocol) and
    leaves out keys, mouse, clipboard and screen changes. It must understand every message to do that, so anything
    it doesn't know ends the session."""
    KEEP = {0: 20, 3: 10, 150: 10}                 # pixel format, please update, continuous updates
    LEAVE_OUT = {4: 8, 5: 6, 250: 4, 255: 12}      # key, pointer, power, extended key

    def __init__(self):
        self.buf = b""
        self.start = 14        # version (12), security type (1), ClientInit (1)

    def feed(self, data):
        self.buf += data
        out = b""
        if self.start:
            out, self.buf = self.buf[:self.start], self.buf[self.start:]
            self.start -= len(out)
        while self.buf:
            size, keep = self._message()
            if size is None or len(self.buf) < size:
                break
            if keep:
                out += self.buf[:size]
            self.buf = self.buf[size:]
        return out

    def _message(self):
        """(size, pass it on?) of the message at the front; size None if too little of it is here."""
        b, t = self.buf, self.buf[0]
        if t in self.KEEP:
            return self.KEEP[t], True
        if t in self.LEAVE_OUT:
            return self.LEAVE_OUT[t], False
        if t == 2:             # which encodings the viewer knows
            return (4 + 4 * struct.unpack(">H", b[2:4])[0], True) if len(b) >= 4 else (None, True)
        if t == 6:             # clipboard (a negative size means the extended kind)
            if len(b) < 8:
                return None, False
            n = abs(struct.unpack(">i", b[4:8])[0])
            if n > 1 << 24:
                raise ValueError("clipboard too big")
            return 8 + n, False
        if t == 248:           # fence
            return (9 + b[8], True) if len(b) >= 9 else (None, True)
        if t == 251:           # change the screen's size
            return (8 + 16 * b[6], False) if len(b) >= 7 else (None, False)
        raise ValueError(f"unknown viewer message {t}")
