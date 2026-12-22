"""DanteVera Remote Help for Windows: help a friend's DanteVera PC from your Windows PC.

Runs the same Remote Help page as on DanteVera ("Help a friend"), in your web browser, served on
127.0.0.1 only. Needs Tailscale for Windows, signed in to the same account as the friend's PC.
Close this window to quit. Built into RemoteHelp.exe by .github/workflows/remotehelp-windows.yml.
"""
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser

PORT = int(os.environ.get("DV_REMOTE_HELP_PORT") or 24873)   # the page on this PC (127.0.0.1 only)

here = getattr(sys, "_MEIPASS", None) or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                                       "config", "includes.chroot", "usr", "lib", "dantevera")
sys.path.insert(0, here if getattr(sys, "_MEIPASS", None) else os.path.normpath(here))
if not getattr(sys, "_MEIPASS", None):
    os.environ.setdefault("DV_APPS_DIR", os.path.join(os.path.normpath(here), "apps"))
else:
    os.environ.setdefault("DV_APPS_DIR", os.path.join(here, "apps"))

from dvapps import webapp  # noqa: E402
from dvapps import remotehelp  # noqa: E402
from dvapps.remotehelp import RemoteHelpBackend  # noqa: E402

try:
    from _version import VERSION
except ImportError:
    VERSION = "dev"


def selftest():
    """Run by the build: the page and noVNC are inside, the key can be made, the page is served."""
    import tempfile
    import urllib.error
    import urllib.request
    from pathlib import Path
    assert (Path(os.environ["DV_APPS_DIR"]) / "remote-help" / "index.html").is_file(), "page missing"
    assert any((Path(d) / "core" / "rfb.js").is_file() for d in remotehelp.novnc_dirs()), "noVNC missing"
    d = Path(tempfile.mkdtemp())
    remotehelp._make_cert(d / "cert.pem", d / "key.pem")
    port = 24899
    bridge = webapp.Bridge(RemoteHelpBackend())
    threading.Thread(target=webapp.run_serve, args=("remote-help", bridge, port), daemon=True).start()
    for _ in range(50):
        try:
            page = urllib.request.urlopen(f"http://127.0.0.1:{port}/remote-help/index.html", timeout=2).read()
            break
        except OSError:
            time.sleep(0.2)
    assert b"Remote Help" in page, "page not served"
    try:      # another website in the same browser has no key
        urllib.request.urlopen(f"http://127.0.0.1:{port}/rpc", data=b'{"method":"state"}', timeout=5)
        raise AssertionError("answered without the key")
    except urllib.error.HTTPError as e:
        assert e.code == 403, e.code
    print(f"RemoteHelp {VERSION}: self-test passed")
    return 0


def already_running():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def link_file():
    return remotehelp.config_path().parent / "remote-help-page.txt"


def save_link(url):
    """For opening RemoteHelp.exe a second time: it shows the running one's page. In your own user folder."""
    f = link_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        out.write(url)


def saved_link():
    try:
        url = link_file().read_text().strip()
    except OSError:
        return None
    return url if url.startswith(f"http://127.0.0.1:{PORT}/#k=") else None


def main():
    if "--selftest" in sys.argv:
        return selftest()
    if already_running():   # opened twice: just show the page again
        url = saved_link()
        if url:
            webbrowser.open(url)
            return 0
        print("Remote Help is already running. Close its other window, then open it again.")
        time.sleep(8)
        return 1
    key = secrets.token_urlsafe(24)      # a new one each start: other websites can't use the page without it
    url = webapp.serve_url(PORT, key)
    save_link(url)
    os.system("title DanteVera Remote Help")
    print(f"DanteVera Remote Help {VERSION} is running.")
    print(f"It opens in your web browser. If it doesn't, open this link: {url}")
    print("Close this window to quit.\n")
    if not os.environ.get("DV_NO_BROWSER"):   # tests open the page themselves
        threading.Thread(target=lambda: (time.sleep(1), webbrowser.open(url)), daemon=True).start()
    bridge = webapp.Bridge(RemoteHelpBackend())
    try:
        webapp.run_serve("remote-help", bridge, PORT, key)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
