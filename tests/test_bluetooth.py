"""Settings → Bluetooth (dvapps/bluetooth.py), against a pretend BlueZ on a private D-Bus: searching, every way of
pairing, connecting, a phone that starts it, and the answers when things go wrong. Run: python3 -m unittest discover tests"""
import os
import shutil
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "config/includes.chroot/usr/lib/dantevera"))
from dvapps import bluetooth as bt  # noqa: E402

try:
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    HAVE = bool(shutil.which("dbus-daemon"))
except (ImportError, ValueError):
    HAVE = False

XML = """<node>
<interface name="org.freedesktop.DBus.ObjectManager"><method name="GetManagedObjects"><arg direction="out" type="a{oa{sa{sv}}}"/></method></interface>
<interface name="org.bluez.AgentManager1"><method name="RegisterAgent"><arg direction="in" type="o"/><arg direction="in" type="s"/></method>
<method name="UnregisterAgent"><arg direction="in" type="o"/></method><method name="RequestDefaultAgent"><arg direction="in" type="o"/></method></interface>
<interface name="org.bluez.Adapter1"><method name="StartDiscovery"/><method name="StopDiscovery"/><method name="SetDiscoveryFilter"><arg direction="in" type="a{sv}"/></method>
<method name="RemoveDevice"><arg direction="in" type="o"/></method></interface>
<interface name="org.bluez.Device1"><method name="Pair"/><method name="Connect"/><method name="Disconnect"/><method name="CancelPairing"/></interface>
<interface name="org.freedesktop.DBus.Properties"><method name="Set"><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="v"/></method></interface>
</node>"""
HCI = "/org/bluez/hci0"
SIG = {"RSSI": "n", "UUIDs": "as", "Adapter": "o", "Percentage": "y", "Class": "u", "Appearance": "q", "DiscoverableTimeout": "u"}


def mac(n):
    return f"AA:00:00:00:00:{n:02d}"


def path(n):
    return HCI + "/dev_" + mac(n).replace(":", "_")


class FakeBluez:
    """The parts of BlueZ the page uses. how[n] says what device n does when it's paired."""
    def __init__(self, address):
        self.calls, self.agent, self.default, self.how, self.answers = [], None, False, {}, []
        self.obj = {HCI: {bt.ADAPTER: {"Address": "AA:00:00:00:00:00", "Alias": "test-pc", "Powered": True, "Discoverable": False}}}
        self.bus = connect(address)
        self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName", GLib.Variant("(su)", ("org.bluez", 0)), None, 0, 5000, None)
        ready = threading.Event()
        threading.Thread(target=self.loop, args=(ready,), daemon=True).start()
        ready.wait(5)

    def loop(self, ready):
        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        self.node = Gio.DBusNodeInfo.new_for_xml(XML)
        for p, names in (("/", ("ObjectManager",)), ("/org/bluez", ("AgentManager1",)), (HCI, ("Adapter1", "Properties"))):
            self.export(p, names)
        for n in range(1, 10):
            self.export(path(n), ("Device1", "Properties"))
        ready.set()
        GLib.MainLoop.new(ctx, False).run()

    def export(self, p, names):
        for i in self.node.interfaces:
            if i.name.split(".")[-1] in names:
                self.bus.register_object(p, i, self.called, None, None)

    def add(self, n, name, **more):
        self.obj[path(n)] = {bt.DEVICE: {"Address": mac(n), "Alias": name, "Adapter": HCI, "Paired": False, "Connected": False, "Trusted": False, **more}}
        self.signal()

    def signal(self):
        self.bus.emit_signal(None, HCI, "org.freedesktop.DBus.Properties", "PropertiesChanged", GLib.Variant("(sa{sv}as)", (bt.ADAPTER, {}, [])))

    def called(self, _bus, sender, p, _iface, method, params, inv):
        threading.Thread(target=self.work, args=(sender, p, method, params.unpack(), inv), daemon=True).start()

    def ask(self, method, sig=None, *args):
        r = self.bus.call_sync(self.agent, bt.AGENT_PATH, "org.bluez.Agent1", method, GLib.Variant(sig, args) if sig else None, None, 0, 9000, None)
        self.answers.append((method, r.unpack()))

    def work(self, sender, p, method, args, inv):
        self.calls.append((method, p[-2:], *args))
        d = self.obj.get(p, {}).get(bt.DEVICE)
        try:
            if method == "GetManagedObjects":
                out = {q: {i: {k: GLib.Variant(SIG.get(k, "b" if isinstance(v, bool) else "s"), v) for k, v in props.items()} for i, props in list(ifs.items())} for q, ifs in list(self.obj.items())}
                return inv.return_value(GLib.Variant("(a{oa{sa{sv}}})", (out,)))
            if method == "RegisterAgent":
                self.agent = sender
            elif method == "RequestDefaultAgent":
                self.default = True
            elif method == "UnregisterAgent":
                self.default = False
            elif method == "Set":
                self.obj[p][args[0]][args[1]] = args[2]
            elif method == "RemoveDevice":
                self.obj.pop(args[0])
            elif method == "StopDiscovery":
                for o in self.obj.values():
                    o.get(bt.DEVICE, {}).pop("RSSI", None)
            elif method == "Pair":
                self.how.get(int(p[-2:]), lambda: None)()
                d["Paired"] = True
            elif method == "Connect":
                if d["Alias"] == "Asleep":
                    raise RuntimeError("Failed")
                d["Connected"] = True
            elif method == "Disconnect":
                d["Connected"] = False
            inv.return_value(None)
        except Exception as e:
            name = "org.bluez.Error.AuthenticationFailed" if method == "Pair" else "org.bluez.Error.Failed"
            inv.return_dbus_error(name, "br-connection-page-timeout" if method == "Connect" else str(e))
        self.signal()


def connect(address):
    f = Gio.DBusConnectionFlags
    return Gio.DBusConnection.new_for_address_sync(address, f.AUTHENTICATION_CLIENT | f.MESSAGE_BUS_CONNECTION, None, None)


class CanRunTest(unittest.TestCase):
    def test_not_skipped_before_publishing(self):
        """On GitHub these tests decide whether an update goes out: being skipped there is a failure."""
        self.assertTrue(HAVE or not os.environ.get("GITHUB_ACTIONS"), "python3-gi or dbus-daemon is missing")


@unittest.skipUnless(HAVE, "needs python3-gi and dbus-daemon")
class EngineTest(unittest.TestCase):
    def setUp(self):
        self.daemon = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
        self.daemon.up()
        self.address = self.daemon.get_bus_address()
        self.z = FakeBluez(self.address)
        self.events = []
        self.bt = bt.Bluetooth(lambda name, data: self.events.append(data), connect=lambda: connect(self.address))
        for name in ("sound",):
            setattr(self.bt, name, lambda _mac: None)
        self.wait(lambda: self.z.agent)

    def tearDown(self):
        for c in (self.bt.bus, self.z.bus):
            c.set_exit_on_close(False)
            c.close_sync(None)
        self.daemon.stop()

    def wait(self, what, seconds=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            r = what()
            if r:
                return r
            time.sleep(.02)
        self.fail(f"didn't happen; flow={self.bt.flow} calls={self.z.calls[-6:]}")

    def dev(self, n):
        return next((d for d in self.bt.state()["devices"] if d["mac"] == mac(n)), None)

    def ask(self):
        return self.wait(lambda: self.bt.flow and self.bt.flow["ask"])

    def step(self, name):
        return self.wait(lambda: self.bt.flow and self.bt.flow["step"] == name and self.bt.flow)

    def test_search_list_and_signals(self):
        self.z.add(1, "Buds", RSSI=-50, Icon="audio-headset")
        self.z.add(2, "AA-00-00-00-00-02", RSSI=-90)
        self.z.add(3, "Long gone")
        self.z.add(4, "Mine", Paired=True, Trusted=True, Connected=True, Icon="input-mouse")
        self.z.obj[path(4)][bt.BATTERY] = {"Percentage": 40}
        s = self.bt.do("scan", value=True)
        self.assertTrue(s["scanning"])
        self.assertIn(("SetDiscoveryFilter", "i0", {"Transport": "auto"}), self.z.calls)
        self.assertEqual([(d["name"], d["kind"], d["bars"], d["battery"]) for d in s["devices"]],
                         [("Mine", "mouse", 0, 40), ("", "other", 1, None), ("Buds", "headphones", 4, None)])
        self.events.clear()
        self.z.add(5, "New one", RSSI=-60)
        self.wait(lambda: self.events and any(d["name"] == "New one" for d in self.events[-1]["devices"]))
        s = self.bt.do("scan", value=False)                        # the search is over: what it found stays in the list
        self.assertEqual((s["scanning"], self.dev(5)["bars"]), (False, 3))
        self.z.obj.pop(path(5))
        self.assertIsNone(self.dev(5))

    def test_search_stops_by_itself(self):
        self.bt.do("scan", value=True)
        self.bt.scan_until = time.monotonic() - 1
        self.wait(lambda: any(c[0] == "StopDiscovery" for c in self.z.calls))
        self.assertFalse(self.bt.state()["scanning"])

    def test_pair_without_a_code(self):
        self.z.add(1, "Speaker", RSSI=-50, Icon="audio-card")
        self.z.how[1] = lambda: self.z.ask("RequestAuthorization", "(o)", path(1))
        self.bt.do("scan", value=True)
        self.bt.do("pair", mac(1))
        self.assertEqual(self.step("done")["error"], "")
        names = [c[0] for c in self.z.calls]
        self.assertLess(names.index("StopDiscovery"), names.index("Pair"))       # searching gets in the way
        d = self.dev(1)
        self.assertEqual((d["paired"], d["connected"], d["auto"]), (True, True, True))
        self.assertIsNone(self.bt.do("close")["flow"])

    def test_keyboard_shows_the_code_to_type(self):
        typed = threading.Event()

        def how():
            self.z.ask("DisplayPasskey", "(ouq)", path(1), 1234, 0)
            self.z.ask("DisplayPasskey", "(ouq)", path(1), 1234, 2)
            typed.wait(5)
        self.z.add(1, "Keys", RSSI=-50, Icon="input-keyboard")
        self.z.how[1] = how
        self.bt.do("pair", mac(1))
        self.wait(lambda: self.bt.flow["ask"] == {"type": "show", "code": "001234", "typed": 2})
        typed.set()
        self.step("done")

    def test_compare_codes(self):
        self.z.add(1, "Phone", RSSI=-50, Icon="phone")
        self.z.how[1] = lambda: self.z.ask("RequestConfirmation", "(ou)", path(1), 42)
        self.bt.do("pair", mac(1))
        self.assertEqual(self.ask(), {"type": "confirm", "code": "000042"})
        self.assertRaises(RuntimeError, self.bt.do, "pair", mac(1))              # one at a time
        self.bt.do("answer", value=True)
        self.step("done")
        self.bt.do("close")
        self.z.obj[path(1)][bt.DEVICE].update(Paired=False, Connected=False)
        self.bt.do("pair", mac(1))
        self.ask()
        self.bt.do("answer", value=False)
        self.assertIn("said no", self.step("failed")["error"])
        self.assertFalse(self.dev(1)["paired"])

    def test_old_device_asks_for_a_pin(self):
        self.z.add(1, "Old", RSSI=-50)
        self.z.how[1] = lambda: self.z.ask("RequestPinCode", "(o)", path(1))
        self.bt.do("pair", mac(1))
        self.assertEqual(self.ask()["type"], "pin")
        self.bt.do("answer", value="0000")
        self.step("done")
        self.assertEqual(self.z.answers, [("RequestPinCode", ("0000",))])

    def test_cancel_while_it_asks(self):
        self.z.add(1, "Phone", RSSI=-50)
        self.z.how[1] = lambda: self.z.ask("RequestConfirmation", "(ou)", path(1), 42)
        self.bt.do("pair", mac(1))
        self.ask()
        self.assertIsNone(self.bt.do("close")["flow"])
        self.wait(lambda: any(c[0] == "CancelPairing" for c in self.z.calls))
        time.sleep(.3)
        self.assertIsNone(self.bt.flow)
        self.assertFalse(self.dev(1)["paired"])

    def test_phone_starts_it(self):
        self.z.add(1, "Phone", Icon="phone")
        self.assertTrue(self.bt.do("visible", value=True)["visible"])
        self.assertTrue(self.z.default)

        def phone():
            self.z.ask("RequestConfirmation", "(ou)", path(1), 7)
            self.z.obj[path(1)][bt.DEVICE]["Paired"] = True
            self.z.signal()
        threading.Thread(target=phone, daemon=True).start()
        self.assertEqual((self.ask()["code"], self.bt.flow["incoming"], self.bt.flow["name"]), ("000007", True, "Phone"))
        self.bt.do("answer", value=True)
        self.step("done")
        self.assertTrue(self.dev(1)["auto"])
        self.bt.do("close")
        self.z.obj[HCI][bt.ADAPTER]["Discoverable"] = False                      # its 3 minutes are over
        self.z.signal()
        self.wait(lambda: not self.z.default)

    def test_only_bluez_may_ask(self):
        other = connect(self.address)
        other.set_exit_on_close(False)
        self.z.add(1, "Phone")
        with self.assertRaisesRegex(GLib.Error, "Not BlueZ"):
            other.call_sync(self.bt.bus.get_unique_name(), bt.AGENT_PATH, "org.bluez.Agent1", "RequestConfirmation", GLib.Variant("(ou)", (path(1), 1)), None, 0, 3000, None)
        self.assertIsNone(self.bt.flow)
        other.close_sync(None)

    def test_connect_and_its_failure(self):
        self.z.add(1, "Mouse", Paired=True)
        self.z.add(2, "Asleep", Paired=True)
        self.bt.do("connect", mac(1))
        self.assertTrue(self.dev(1)["connected"])
        self.bt.do("disconnect", mac(1))
        self.assertFalse(self.dev(1)["connected"])
        self.bt.do("connect", mac(2))
        self.assertIn("didn't answer", self.dev(2)["failed"])
        self.assertEqual(self.dev(2)["busy"], "")

    def test_added_but_asleep(self):
        self.z.add(1, "Asleep", RSSI=-50, Icon="input-mouse")
        self.bt.do("pair", mac(1))
        self.assertIn("It's added", self.step("done")["error"])

    def test_rename_auto_forget_power(self):
        self.z.add(1, "Mouse", Paired=True)
        self.bt.do("rename", mac(1), "My\nmouse \x07")
        self.assertEqual(self.dev(1)["name"], "My mouse")
        self.bt.do("auto", mac(1), True)
        self.assertTrue(self.dev(1)["auto"])
        self.bt.do("forget", mac(1))
        self.assertIsNone(self.dev(1))
        self.assertFalse(self.bt.do("power", value=False)["powered"])
        for bad in ("", "x", "AA:00:00:00:00:01; rm"):
            self.assertRaises(RuntimeError, self.bt.do, "connect", bad)

    def test_no_adapter(self):
        del self.z.obj[HCI]
        s = self.bt.do("state")
        self.assertEqual((s["available"], s["service"]), (False, True))
        self.assertRaises(RuntimeError, self.bt.do, "scan", "", True)


class PiecesTest(unittest.TestCase):
    def test_kinds(self):
        for d, want in (({"Icon": "input-gaming"}, "controller"), ({"Icon": "camera-photo", "Name": "x"}, "other"), ({"Name": "Slim Pen 2"}, "pen"),
                        ({"Name": "Open"}, "other"), ({"Class": 0x704}, "watch"), ({"Alias": "Lab Glove v2", "Icon": "input-keyboard"}, "glove")):
            self.assertEqual(bt.kind_of(d, "glove"), want, d)

    def test_errors_say_what_to_do(self):
        self.assertIn("Forget it here", bt.explain("org.bluez.Error.AuthenticationFailed"))
        self.assertIn("pairing mode", bt.explain("org.bluez.Error.ConnectionAttemptFailed: Page Timeout", True))
        self.assertIn("Sign out", bt.explain("br-connection-profile-unavailable", kind="headphones"))

    def test_sound(self):
        def dump(now, default="bluez_output.1"):
            return [{"id": 40, "type": "PipeWire:Interface:Device", "info": {"props": {"api.bluez5.address": mac(1)}, "params": {
                        "EnumProfile": [{"index": 0, "name": "off", "available": "yes"}, {"index": 1, "name": "headset-head-unit", "priority": 1, "available": "yes"},
                                        {"index": 2, "name": "a2dp-sink", "priority": 18, "available": "yes"}, {"index": 3, "name": "a2dp-sink-sbc", "priority": 17, "available": "yes"}],
                        "Profile": [{"index": now}]}}},
                    {"id": 50, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Sink", "device.id": 40, "node.name": "bluez_output.1"}}},
                    {"id": 60, "type": "PipeWire:Interface:Metadata", "metadata": [{"key": "default.audio.sink", "value": {"name": default}}]}, {"id": 70, "info": None}]
        s = bt.sound_info(dump(3), mac(1))
        self.assertEqual((s["device"], s["sink"], s["default"]), (40, 50, True))
        self.assertEqual([(m["index"], m["on"]) for m in s["modes"]], [(3, True), (1, False)])
        self.assertEqual([m["index"] for m in bt.sound_info(dump(1), mac(1))["modes"]], [2, 1])
        self.assertFalse(bt.sound_info(dump(1, "other"), mac(1))["default"])
        self.assertIsNone(bt.sound_info(dump(1), mac(2)))

    def test_pretend_one_has_the_same_fields(self):
        f = bt.FakeBluetooth(lambda *a: None)
        f.started = time.monotonic() - 60
        s = f.do("state")
        want = {"mac", "name", "kind", "paired", "connected", "auto", "battery", "rssi", "bars", "busy", "failed", "files"}
        for d in s["devices"]:
            self.assertLessEqual(want, set(d))
        self.assertLessEqual({"available", "service", "powered", "scanning", "me", "visible", "devices", "flow"}, set(s))


if __name__ == "__main__":
    unittest.main()
