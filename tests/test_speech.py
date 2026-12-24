"""Vera's voice (dvapps/speech.py, speak.py, dantevera-say), questions handed to Vera, and the coat's talk button
(dantevera-dictate --stop --vera). Uses a pretend Piper and a pretend player. Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / "config/includes.chroot/usr"
sys.path.insert(0, str(ROOT / "lib/dantevera"))
from dvapps import askvera, speech, vera  # noqa: E402

FAKE_PIPER = '''
class PiperVoice:
    @staticmethod
    def load(path): return PiperVoice()
    def synthesize_wav(self, text, w):
        if "BREAK" in text: raise RuntimeError("no")
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050); w.writeframes(text.encode() * 2)
'''


def wait_for(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.03)
    return False


class Home(unittest.TestCase):
    """A home folder with a pretend Piper that's set up, and commands that only write down what they were given."""
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = d = Path(t.name)
        for n in ("bin", "run", "home", "fake"):
            (d / n).mkdir()
        self.played = d / "played"
        env = {"HOME": str(d / "home"), "XDG_CONFIG_HOME": str(d / "config"), "XDG_DATA_HOME": str(d / "data"),
               "XDG_CACHE_HOME": str(d / "cache"), "XDG_RUNTIME_DIR": str(d / "run"), "PATH": f"{d}/bin:{os.environ['PATH']}",
               "PYTHONPATH": str(d / "fake"), "VERA_WORKSPACE": str(d / "lab"), "DV_LIB": str(ROOT / "lib/dantevera")}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(speech.stop)
        (d / "fake/piper.py").write_text(FAKE_PIPER)
        self.command("pw-play", f'cat "$1" >> {self.played}; echo >> {self.played}; sleep "${{PLAY_SECONDS:-0}}"')
        self.command("dantevera-say", f'exec {sys.executable} {ROOT}/bin/dantevera-say "$@"')
        speech.python_path().parent.mkdir(parents=True)
        speech.python_path().symlink_to(sys.executable)
        speech.voice_path().parent.mkdir(parents=True)
        speech.voice_path().write_text("")
        Path(str(speech.voice_path()) + ".json").write_text("{}")

    def command(self, name, body):
        f = self.d / "bin" / name
        f.write_text("#!/bin/bash\n" + body + "\n")
        f.chmod(0o755)

    def heard(self, words):
        return self.played.exists() and words.encode() in self.played.read_bytes()

    def leftovers(self):
        return list((self.d / "run").glob("dantevera-say-*"))


class Words(unittest.TestCase):
    def say(self, text):
        return " ".join(speech.spoken(text))

    def test_markdown_becomes_plain_sentences(self):
        self.assertEqual(speech.spoken("## Done\n\n- **Wi-Fi** is *on*\n- See [the guide](https://x.y/z)\n1. `ls` works! It's 21 °C 🎉"),
                         ["Done.", "Wi-Fi is on.", "See the guide.", "1.", "ls works!", "It's 21 °C."])
        self.assertEqual(self.say("Open my_file_name.py and 2 * 3 * 4"), "Open my_file_name.py and 2 * 3 * 4.")

    def test_code_tables_and_links_are_not_read(self):
        t = self.say("Run this:\n```sh\nrm -rf x\n```\n| a | b |\n|---|---|\n| 1 | 2 |\nMore at https://example.com/abc?d=e")
        self.assertEqual(t, "Run this: There's code on the screen. There's a table on the screen. More at a link.")
        self.assertNotIn("rm", self.say("```\nrm -rf x"))   # a block that was never closed

    def test_secrets_are_not_read(self):
        t = self.say("Your Wi-Fi password is hunter2. The signal is good.")
        self.assertNotIn("hunter2", t)
        self.assertIn("The signal is good.", t)

    def test_long_answers_are_cut(self):
        t = speech.spoken("This is one sentence of many. And here is another one! " * 1 + " ".join(f"Point number {i} is here." for i in range(200)))
        self.assertLess(sum(map(len, t)), speech.LONGEST + 60)
        self.assertEqual(t[-1], "The rest is on the screen.")
        self.assertLess(len(self.say("word " * 5000)), speech.LONGEST + 60)

    def test_nothing_to_say(self):
        self.assertEqual(speech.spoken("🎉\n\n---\n"), [])


class Speaking(Home):
    def test_off_until_turned_on(self):
        self.assertEqual(speech.settings(), {"on": False, "muted": False})
        self.assertFalse(speech.wanted())
        speech.change(on=True)
        self.assertTrue(speech.wanted())
        speech.change(muted=True)
        self.assertFalse(speech.wanted())

    def test_plays_every_sentence_and_leaves_nothing(self):
        self.assertEqual(speech.say("First one. Second one.").wait(10), 0)
        self.assertTrue(self.heard("First one.") and self.heard("Second one."))
        self.assertEqual(self.leftovers(), [])
        self.assertFalse(speech.speaking())

    def test_stop_interrupts_right_away(self):
        with mock.patch.dict(os.environ, {"PLAY_SECONDS": "30"}):
            p = speech.say("First one. Second one.")
        self.assertTrue(wait_for(lambda: self.heard("First one.")))
        self.assertTrue(speech.speaking())
        start = time.monotonic()
        subprocess.run(["dantevera-say", "--stop"], check=True)
        self.assertFalse(speech.failed(p.wait(10)))
        self.assertLess(time.monotonic() - start, 5)
        self.assertFalse(self.heard("Second one."))
        self.assertEqual(self.leftovers(), [])

    def test_mute_silences_now_and_later(self):
        with mock.patch.dict(os.environ, {"PLAY_SECONDS": "30"}):
            p = speech.say("First one.")
        self.assertTrue(wait_for(lambda: self.heard("First one.")))
        subprocess.run(["dantevera-say", "--mute"], check=True)
        p.wait(10)
        self.assertIsNone(speech.say("Again."))
        subprocess.run(["dantevera-say", "--unmute"], check=True)
        self.assertEqual(speech.say("Again.").wait(10), 0)

    def test_a_new_answer_replaces_the_old_one(self):
        with mock.patch.dict(os.environ, {"PLAY_SECONDS": "30"}):
            old = speech.say("Old answer.")
        self.assertTrue(wait_for(lambda: self.heard("Old answer.")))
        new = speech.say("New answer.")
        old.wait(10)
        self.assertEqual(new.wait(10), 0)
        self.assertTrue(self.heard("New answer."))

    def test_waits_while_you_are_talking(self):
        me = subprocess.Popen(["sleep", "60"])
        self.addCleanup(me.wait)
        self.addCleanup(me.kill)
        (self.d / "run/dantevera-dictate.pid").write_text(str(me.pid))
        p = speech.say("Hello there.")
        time.sleep(1)
        self.assertFalse(self.heard("Hello"))
        (self.d / "run/dantevera-dictate.pid").unlink()
        self.assertEqual(p.wait(10), 0)
        self.assertTrue(self.heard("Hello there."))

    def test_never_stops_another_program(self):
        other = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        (self.d / "run/dantevera-say.pid").write_text(str(other.pid))
        self.assertFalse(speech.stop())
        self.assertIsNone(other.poll())

    def test_a_broken_voice_is_noticed(self):
        self.assertTrue(speech.failed(speech.say("BREAK this.").wait(10)))

    def test_say_command(self):
        subprocess.run(["dantevera-say", "--if-on", "Quiet please."], check=True)
        self.assertFalse(self.played.exists())
        subprocess.run(["dantevera-say", "-"], input="From a pipe.", text=True, check=True)
        self.assertTrue(self.heard("From a pipe."))
        out = subprocess.run(["dantevera-say", "--status"], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "off, not muted, set up, quiet")

    def test_setup_script_is_valid(self):
        subprocess.run(["bash", "-n"], input=speech.setup_script(), text=True, check=True)


class Model:
    label = "test"

    def __init__(self, *replies):
        self.replies, self.systems = list(replies), []

    def complete(self, system, messages, tools, on_text=None):
        self.systems.append(system)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class VeraSpeaks(Home):
    def setUp(self):
        super().setUp()
        self.b = vera.VeraBackend()
        self.events = []
        self.b.emit = lambda name, data=None: self.events.append((name, data))
        self.said = []
        real = speech.say
        p = mock.patch.object(speech, "say", lambda t: (self.said.append(t), real(t))[1])
        p.start()
        self.addCleanup(p.stop)

    def ask(self, *replies):
        m = Model(*replies)
        with mock.patch.object(self.b, "_model", lambda: m):
            self.b.rpc_send("hello")
            self.assertTrue(wait_for(lambda: ("done", {}) in self.events))
        return m

    def test_silent_when_off(self):
        m = self.ask({"content": "Hi.", "tool_calls": []})
        self.assertEqual(self.said, [])
        self.assertNotIn(vera.SPOKEN_NOTE, m.systems[0])

    def test_reads_the_final_answer(self):
        speech.change(on=True)
        look = {"id": "1", "name": "list_files", "args": {}}
        m = self.ask({"content": "Let me check.", "tool_calls": [look]}, {"content": "All **good**.", "tool_calls": []})
        self.assertEqual(self.said, ["All **good**."])
        self.assertIn(vera.SPOKEN_NOTE, m.systems[0])
        self.assertTrue(wait_for(lambda: ("speaking", {"on": False}) in self.events))
        self.assertTrue(self.heard("All good."))

    def test_says_when_she_needs_an_ok_but_not_for_what(self):
        speech.change(on=True)
        call = {"id": "1", "name": "write_file", "args": {"path": "/etc/x", "content": "secret stuff"}}
        m = Model({"content": "", "tool_calls": [call]}, {"content": "OK, I left it.", "tool_calls": []})
        with mock.patch.object(self.b, "_model", lambda: m):
            self.b.rpc_send("change it")
            self.assertTrue(wait_for(lambda: self.b.pending and self.said))
            self.assertEqual(self.said, ["I need your OK on the screen."])
            self.b.rpc_approve(next(iter(self.b.pending)), False)
            self.assertTrue(wait_for(lambda: ("done", {}) in self.events))
        self.assertEqual(self.said[-1], "OK, I left it.")

    def test_errors_are_mentioned(self):
        speech.change(on=True)
        self.ask(RuntimeError("private details"))
        self.assertEqual(self.said, ["Something went wrong. It's on the screen."])

    def test_the_next_question_and_stop_interrupt_her(self):
        speech.change(on=True)
        for interrupt in (self.b.rpc_stop, self.b.rpc_hush, self.b.rpc_new_chat, lambda: self.b.rpc_speech(muted=True)):
            with mock.patch.dict(os.environ, {"PLAY_SECONDS": "30"}):
                self.b._speak("A long story.")
            self.assertTrue(wait_for(speech.speaking))
            interrupt()
            self.assertTrue(wait_for(lambda: not speech.speaking()))
        self.assertIsNone(self.b.talker)

    def test_a_broken_voice_shows_a_message(self):
        speech.change(on=True)
        self.b._speak("BREAK this.")
        self.assertTrue(wait_for(lambda: ("notice", {"text": vera.VOICE_BROKEN}) in self.events))

    def test_turning_on_the_first_time_opens_setup(self):
        speech.voice_path().unlink()
        with mock.patch.object(speech, "setup") as setup:
            self.assertFalse(self.b.rpc_speech(on=True)["ready"])
            setup.assert_called_once()
            self.b.rpc_speech()
            setup.assert_called_once()
        self.assertFalse(speech.wanted())


class Questions(Home):
    def test_handed_over_privately_and_none_lost(self):
        askvera.put("first")
        askvera.put("second")
        self.assertEqual(askvera.ask_file().stat().st_mode & 0o777, 0o600)
        self.assertEqual(askvera.take(), "first\nsecond")
        self.assertEqual(askvera.take(), "")

    def test_an_open_window_is_told_and_a_busy_vera_leaves_it(self):
        b = vera.VeraBackend()
        events = []
        b.emit = lambda name, data=None: events.append(name)
        askvera.put("what time is it")
        self.assertTrue(wait_for(lambda: "ask" in events))
        b.busy = True
        self.assertEqual(b.rpc_pending_ask(), {"text": ""})
        b.busy = False
        self.assertEqual(b.rpc_pending_ask(), {"text": "what time is it"})

    def talk(self, words, *how):
        """Hold the talk button, say something, let go."""
        self.command("dantevera-vera", f'echo "$*" > {self.d}/args; cat > {self.d}/question')
        self.command("pw-record", 'touch "${@: -1}"; exec sleep 30')
        self.command("notify-send", "")
        self.command("wl-copy", f"cat > {self.d}/typed")
        self.command("wtype", "")
        py = self.d / "data/dantevera/whisper/bin/python"
        py.parent.mkdir(parents=True)
        py.write_text(f'#!/bin/sh\n[ "$1" = -c ] || echo "{words}"\n')
        py.chmod(0o755)
        dictate = str(ROOT / "bin/dantevera-dictate")
        subprocess.run(["bash", dictate, "--start"], check=True, timeout=20, stdout=subprocess.DEVNULL)
        self.assertEqual(subprocess.run(["bash", dictate, "--status"], capture_output=True, text=True).stdout.strip(), "recording")
        return subprocess.run(["bash", dictate, "--stop", *how], timeout=20).returncode

    def test_the_coat_button_sends_it_to_vera(self):
        self.assertEqual(self.talk("turn on the lamp", "--vera"), 0)
        self.assertTrue(wait_for(lambda: (self.d / "question").exists() and (self.d / "question").read_text()))
        self.assertEqual((self.d / "question").read_text(), "turn on the lamp")
        self.assertEqual((self.d / "args").read_text().strip(), "--ask -")   # not on the command line
        self.assertFalse((self.d / "typed").exists())

    def test_plain_voice_typing_still_types(self):
        self.assertEqual(self.talk("dear diary"), 0)
        self.assertEqual((self.d / "typed").read_text(), "dear diary")
        self.assertFalse((self.d / "question").exists())

    def test_silence_is_not_sent(self):
        speech.change(on=True)
        self.assertEqual(self.talk("", "--vera"), 1)
        self.assertFalse((self.d / "question").exists())
        self.assertTrue(self.heard("I didn't catch that."))

    def test_talking_interrupts_vera(self):
        with mock.patch.dict(os.environ, {"PLAY_SECONDS": "30"}):
            p = speech.say("A long story.")
        self.assertTrue(wait_for(lambda: self.heard("A long story.")))
        self.talk("wait", "--vera")
        self.assertFalse(speech.failed(p.wait(10)))


class Demo(Home):
    def test_state_has_the_voice(self):
        with mock.patch.dict(os.environ, {"DV_FAKE": "1"}):
            b = vera.VeraBackend()
            s = b.rpc_state()["speech"]
        self.assertEqual(s, {"on": False, "muted": False, "ready": True})
        self.assertTrue(json.dumps(s))


if __name__ == "__main__":
    unittest.main()
