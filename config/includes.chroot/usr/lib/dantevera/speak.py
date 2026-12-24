"""Read text aloud with Piper (started by dvapps/speech.py; runs in Piper's own Python, no internet).
Usage: python speak.py VOICE.onnx DICTATION_PID_FILE < text     (one sentence per line)
The first sentence plays while the next ones are being made. SIGTERM: be quiet and leave nothing behind."""
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave


def recording(pid_file):
    """Is the microphone being used for voice typing? Vera waits, so she doesn't talk into it."""
    try:
        with open(pid_file) as f:
            os.kill(int(f.read()), 0)
        return True
    except (OSError, ValueError):
        return False


def main():
    def quiet(*_):
        raise SystemExit(128 + signal.SIGTERM)
    signal.signal(signal.SIGTERM, quiet)
    voice_file, pid_file = sys.argv[1:3]
    lines = [s for s in sys.stdin.read().splitlines() if s.strip()]

    from piper import PiperVoice
    voice = PiperVoice.load(voice_file)
    waiting, stopped = queue.Queue(), threading.Event()

    with tempfile.TemporaryDirectory(prefix="dantevera-say-", dir=os.environ.get("XDG_RUNTIME_DIR")) as d:
        def make():
            try:
                for i, line in enumerate(lines):
                    if stopped.is_set():
                        return
                    path = os.path.join(d, f"{i}.wav")
                    with wave.open(path, "wb") as w:
                        voice.synthesize_wav(line, w)
                    waiting.put(path)
                waiting.put(None)
            except Exception as e:
                waiting.put(e)
        maker = threading.Thread(target=make, daemon=True)
        maker.start()
        try:
            while (item := waiting.get()) is not None:
                if isinstance(item, Exception):
                    raise item
                until = time.monotonic() + 60
                while recording(pid_file) and time.monotonic() < until:
                    time.sleep(0.2)
                subprocess.run(["pw-play", item], check=True)
                os.unlink(item)
        finally:
            stopped.set()
            maker.join(10)


if __name__ == "__main__":
    main()
