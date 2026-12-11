"""Turn a WAV file into text with faster-whisper (used by dantevera-dictate).
Usage: python transcribe.py FILE.wav [MODEL]"""
import sys

from faster_whisper import WhisperModel

path = sys.argv[1]
name = sys.argv[2] if len(sys.argv) > 2 else "base.en"
model = WhisperModel(name, device="cpu", compute_type="int8")
segments, _info = model.transcribe(path, vad_filter=True, beam_size=1)
print(" ".join(s.text.strip() for s in segments).strip())
