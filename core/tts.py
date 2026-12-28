import asyncio
import queue
import re
import threading
import time

import edge_tts
import miniaudio
import numpy as np
import sounddevice as sd

from core import config

_cache = {}  # remembers short phrases so they play instantly the second time
_stop = threading.Event()               # stops the queue of sentences
_DONE = object()
_gain = {"v": 1.0}                      # playback volume factor (lowered while listening for "stop")
_current_cut = {"ev": None}             # cuts the sound that is playing right now
_speaking = {"n": 0}


async def _synthesize(text):
    """Ask the online voice service for audio and return the MP3 bytes."""
    communicate = edge_tts.Communicate(
        text,
        config.VOICE_NAME,
        rate=config.VOICE_RATE,
        pitch=config.VOICE_PITCH,
    )
    chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


def synthesize(text):
    """Turn text into audio without playing it.

    Returns (samples, sample_rate), or None if something went wrong
    (for example no internet connection).
    """
    text = text.strip()
    if not text:
        return None
    if text in _cache:
        return _cache[text]
    try:
        mp3 = asyncio.run(_synthesize(text))
        decoded = miniaudio.decode(
            mp3,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=24000,
        )
        samples = np.frombuffer(decoded.samples, dtype=np.int16).copy()
        result = (samples, decoded.sample_rate)
        if len(text) < 80 and len(_cache) < 40:
            _cache[text] = result
        return result
    except Exception as e:
        print(f"[tts] failed: {e}")
        return None


def is_speaking():
    return _speaking["n"] > 0


def play(audio):
    """Play audio made by synthesize(). Blocks until finished or stop() is called.
    Plays through a callback, so the volume can be lowered or the sound cut instantly."""
    if audio is None:
        return False
    samples, rate = audio
    data = samples.astype(np.float32) / 32768.0
    cut = threading.Event()
    _current_cut["ev"] = cut
    pos = {"i": 0}
    finished = threading.Event()

    def callback(outdata, frames, time_info, status):
        if cut.is_set():
            outdata[:] = 0
            raise sd.CallbackStop
        i = pos["i"]
        chunk = data[i:i + frames]
        n = len(chunk)
        outdata[:n, 0] = chunk * _gain["v"]
        if n < frames:
            outdata[n:, 0] = 0
            raise sd.CallbackStop
        pos["i"] = i + frames

    _speaking["n"] += 1
    try:
        with sd.OutputStream(
            samplerate=rate, channels=1, dtype="float32",
            callback=callback, finished_callback=finished.set,
        ):
            finished.wait()
    finally:
        _speaking["n"] -= 1
        if _current_cut["ev"] is cut:
            _current_cut["ev"] = None
    return not cut.is_set()


def _sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", str(text).strip())
    return [p for p in parts if p.strip()]


def _barge_in_monitor(done):
    """While JARVIS speaks, listen for the user saying "stop".

    When someone talks over JARVIS, its volume is lowered, the phrase is recorded and
    checked, and speech is stopped only if the phrase was a stop word."""
    try:
        from core import control, stt

        rate = config.SAMPLE_RATE
        block = int(rate * 0.03)
        base = None
        loud = 0
        cooldown_until = 0.0
        with sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=block) as stream:
            while not done.is_set() and not _stop.is_set():
                data, _ = stream.read(block)
                rms = float(np.sqrt(np.mean(data[:, 0] ** 2)))
                if base is None:
                    base = rms
                trigger = max(config.BARGE_IN_MIN_RMS, base * config.BARGE_IN_RATIO)
                if time.time() < cooldown_until or rms <= trigger:
                    loud = 0
                    base = 0.97 * base + 0.03 * rms   # learn how loud JARVIS's own echo is
                    continue
                loud += 1
                if loud < 8:                           # needs about a quarter of a second
                    continue

                # someone is talking over JARVIS: lower the volume and record the phrase
                _gain["v"] = 0.12
                frames, quiet, started = [], 0, time.time()
                while not done.is_set() and time.time() - started < 3.0:
                    d, _ = stream.read(block)
                    frames.append(d[:, 0].copy())
                    r = float(np.sqrt(np.mean(d[:, 0] ** 2)))
                    quiet = quiet + 1 if r < max(0.02, trigger * 0.5) else 0
                    if quiet * 0.03 >= 0.45:
                        break
                audio = np.concatenate(frames) if frames else None
                text = stt.transcribe(audio) if audio is not None and len(audio) > rate * 0.3 else ""
                if control.is_stop_phrase(text):
                    control.request_stop()
                    return
                _gain["v"] = 1.0                       # it was not "stop": carry on
                cooldown_until = time.time() + 3.0
                loud = 0
                base = rms
    except Exception as e:
        print(f"[barge-in] {e}", flush=True)
    finally:
        _gain["v"] = 1.0


def speak_streaming(text, on_first_audio=None):
    """Speak sentence by sentence: play the first one as soon as it is ready while
    the next ones are still being prepared.

    on_first_audio() is called right before the first sound plays.
    Returns True if everything was spoken, False if something failed.
    """
    sentences = _sentences(text)
    if not sentences:
        return False
    _stop.clear()
    _gain["v"] = 1.0
    ready = queue.Queue()
    done = threading.Event()

    def producer():
        for s in sentences:
            if _stop.is_set():
                break
            ready.put(synthesize(s))
        ready.put(_DONE)

    threading.Thread(target=producer, daemon=True).start()

    ok = True
    first = True
    monitor = None
    while True:
        item = ready.get()
        if item is _DONE or _stop.is_set():
            break
        if item is None:
            ok = False
            continue
        if first:
            first = False
            if on_first_audio:
                on_first_audio()
            if config.BARGE_IN:
                monitor = threading.Thread(target=_barge_in_monitor, args=(done,), daemon=True)
                monitor.start()
        play(item)  # blocks while speaking; meanwhile the next sentence is prepared
    done.set()
    if monitor is not None:
        monitor.join(timeout=3)
    _gain["v"] = 1.0
    return ok and not first


def speak(text):
    """Convenience: synthesize and play in one go."""
    return play(synthesize(text))


def stop():
    """Immediately cut off any speech (this is part of the emergency stop)."""
    _stop.set()
    ev = _current_cut["ev"]
    if ev is not None:
        ev.set()
    try:
        sd.stop()
    except Exception:
        pass


if __name__ == "__main__":
    speak_streaming("Voice module online. Good evening. All systems are operational. I am ready when you are.")