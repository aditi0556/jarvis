"""Voice in and out.

In:  PipeWire's pw-record -> stop on silence -> Whisper (Groq, free) -> text
Out: edge-tts (free Microsoft neural voices) -> mp3 -> pw-play
"""
import array
import asyncio
import io
import math
import re
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

import edge_tts
from openai import OpenAI

import config

RATE = 16000
CHUNK = RATE // 10 * 2  # 100 ms of 16-bit mono audio, in bytes

_stt = None
_speak_lock = threading.Lock()


def _rms(chunk):
    samples = array.array("h", chunk)
    if not samples:
        return 0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def record(max_wait=7.0, max_len=25.0, silence_after=1.3):
    """Record from the mic until the speaker goes quiet. Returns WAV bytes, or None if nobody spoke."""
    proc = subprocess.Popen(
        ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    frames, started, quiet_for = [], False, 0.0
    try:
        # 0.4 s of background noise sets the threshold
        noise = [_rms(proc.stdout.read(CHUNK)) for _ in range(4)]
        threshold = max(400, sum(noise) / len(noise) * 2.5)
        t0 = time.time()
        while True:
            chunk = proc.stdout.read(CHUNK)
            if not chunk:
                break
            loud = _rms(chunk) > threshold
            if not started:
                frames = (frames + [chunk])[-3:]  # keep a little audio from before speech starts
                if loud:
                    started = True
                elif time.time() - t0 > max_wait:
                    return None
                continue
            frames.append(chunk)
            quiet_for = 0.0 if loud else quiet_for + 0.1
            if quiet_for >= silence_after or time.time() - t0 > max_len:
                break
    finally:
        proc.terminate()
        proc.wait()
    if not started:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(frames))
    return buf.getvalue()


def transcribe(wav_bytes):
    global _stt
    if _stt is None:
        _stt = OpenAI(api_key=config.STT_API_KEY, base_url=config.STT_BASE_URL)
    result = _stt.audio.transcriptions.create(model=config.STT_MODEL, file=("speech.wav", wav_bytes))
    return result.text.strip()


def listen(max_wait=7.0):
    """Record and transcribe one utterance. Returns text, or '' if nothing was said."""
    wav = record(max_wait=max_wait)
    return transcribe(wav) if wav else ""


def _clean_for_speech(text):
    text = re.sub(r"```.*?```", " (code shown on screen) ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "the link on screen", text)
    text = re.sub(r"[*_#`>|]", "", text)
    return text.strip()


def speak(text):
    text = _clean_for_speech(text)
    if not text:
        return
    with _speak_lock:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "say.mp3"
            try:
                asyncio.run(edge_tts.Communicate(text, config.TTS_VOICE).save(str(path)))
                subprocess.run(["pw-play", str(path)], stderr=subprocess.DEVNULL)
            except Exception as e:
                print(f"  (couldn't speak: {e})")
