import collections
import io
import os
import re
import time
import wave

import numpy as np
import sounddevice as sd
from dotenv import load_dotenv
from openai import OpenAI

from core import config, control

try:
    import webrtcvad          # the speech detector (pip install webrtcvad-wheels)
except Exception:
    webrtcvad = None

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_ROOT, ".env"))

_local = None
_groq_client = None
BLOCK_SECONDS = 0.03  # analyse the mic in 30 ms pieces (a size the speech detector accepts)


# ---------------- the two recognisers ----------------
def _local_model():
    """Local Whisper model (offline). Loaded only when it is actually needed."""
    global _local
    if _local is None:
        from faster_whisper import WhisperModel
        _local = WhisperModel(config.STT_MODEL, device="cpu", compute_type="int8")
    return _local


def _groq():
    global _groq_client
    if _groq_client is None:
        key = os.getenv("GROQ_API_KEY")
        if not key:
            raise RuntimeError("No GROQ_API_KEY found in the .env file.")
        _groq_client = OpenAI(
            base_url="https://api.groq.com/openai/v1", api_key=key, timeout=15.0, max_retries=1
        )
    return _groq_client


def load_model():
    """Prepare speech recognition. With the online backend nothing needs loading."""
    if config.STT_BACKEND == "local":
        _local_model()


def _transcribe_local(audio):
    segments, _info = _local_model().transcribe(
        audio, language=config.STT_LANGUAGE, beam_size=1, vad_filter=True
    )
    return " ".join(seg.text.strip() for seg in segments).strip()


def _transcribe_groq(audio):
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(config.SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    resp = _groq().audio.transcriptions.create(
        model=config.STT_GROQ_MODEL,
        file=("speech.wav", buf.getvalue(), "audio/wav"),
        language=config.STT_LANGUAGE,
        temperature=0,
    )
    return (resp.text or "").strip()


_NOISE_TEXTS = {
    "", "you", "thanks for watching", "thank you for watching", "please subscribe",
    "subtitles by the amaraorg community",
}


def _is_noise(text):
    """Whisper sometimes invents a few words when it only hears background noise."""
    clean = re.sub(r"[^a-z ]", "", text.lower()).strip()
    return clean in _NOISE_TEXTS


def transcribe(audio):
    """Turn recorded audio into text (online first, local model as the fallback)."""
    if config.STT_BACKEND == "groq":
        try:
            text = _transcribe_groq(audio)
        except Exception as e:
            print(f"[stt] online recognition failed, using local model: {e}", flush=True)
            text = _transcribe_local(audio)
    else:
        text = _transcribe_local(audio)
    return "" if _is_noise(text) else text


# ---------------- recording ----------------
def _make_vad():
    if webrtcvad is None:
        return None
    try:
        return webrtcvad.Vad(int(getattr(config, "VAD_MODE", 2)))
    except Exception:
        return None


def record_until_silence(on_level=None, max_wait=None):
    """Wait for the user to speak, record, and stop after a pause or when the mic button is pressed.

    on_level(x) is called with a 0..1 loudness value, so the UI can react to the voice.
    max_wait: seconds to wait for speech to begin (default from config).
    Returns the audio as a float32 array, or None if nobody spoke.
    """
    wait_limit = max_wait if max_wait is not None else config.MAX_WAIT_SECONDS
    rate = config.SAMPLE_RATE
    block = int(rate * BLOCK_SECONDS)
    vad = _make_vad()
    start_frames = max(3, int(getattr(config, "SPEECH_START_FRAMES", 5)))
    min_voiced = max(5, int(float(getattr(config, "MIN_UTTERANCE_SECONDS", 0.3)) / BLOCK_SECONDS * 0.5))
    preroll = collections.deque(maxlen=int(0.4 / BLOCK_SECONDS))      # keeps the start of the sentence
    recent = collections.deque(maxlen=start_frames + 4)               # which recent pieces were speech
    everything = collections.deque(maxlen=int(10 / BLOCK_SECONDS))    # last 10 s, used if the button is pressed early
    calibration = []
    threshold = None
    frames = []
    speaking = False
    voiced_count = 0
    silent_run = 0
    start = time.time()

    with sd.InputStream(
        samplerate=rate, channels=1, dtype="float32", blocksize=block
    ) as stream:
        while True:
            data, _ = stream.read(block)
            chunk = data[:, 0].copy()
            rms = float(np.sqrt(np.mean(chunk ** 2)))
            if on_level:
                on_level(min(1.0, rms * 8))
            everything.append(chunk)

            # the on-screen mic button: "I have finished talking"
            if control.finish_requested():
                control.clear_finish()
                if speaking and frames:
                    break
                if len(everything) * BLOCK_SECONDS >= 0.5:
                    frames = list(everything)
                    break
                return None

            # is this 30 ms piece speech? it must be loud enough AND sound like a voice
            voiced = False
            if threshold is not None and rms > threshold:
                voiced = True
                if vad is not None:
                    try:
                        pcm = (np.clip(chunk, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
                        voiced = vad.is_speech(pcm, rate)
                    except Exception:
                        voiced = True

            if not speaking:
                preroll.append(chunk)
                if threshold is None:
                    # first 0.3 s: measure the room's background noise
                    calibration.append(rms)
                    if len(calibration) >= 10:
                        noise = float(np.percentile(calibration, 20))
                        threshold = max(config.MIN_SPEECH_RMS, noise * 3)
                else:
                    recent.append(voiced)
                    if sum(recent) >= start_frames:
                        speaking = True
                        frames = list(preroll)
                        voiced_count = sum(recent)
                        silent_run = 0
                if not speaking and time.time() - start > wait_limit:
                    return None
            else:
                frames.append(chunk)
                if voiced:
                    voiced_count += 1
                    silent_run = 0
                else:
                    silent_run += 1
                if silent_run * BLOCK_SECONDS >= config.SILENCE_SECONDS:
                    if voiced_count >= min_voiced:
                        break
                    speaking = False        # a click or a bang, not a sentence: keep waiting
                    frames = []
                    recent.clear()
                    preroll.clear()
                elif len(frames) * BLOCK_SECONDS >= config.MAX_RECORD_SECONDS:
                    break

    return np.concatenate(frames)


def listen(on_level=None, max_wait=None):
    """Full step: wait for speech, record it, return the text ('' if nothing was said)."""
    audio = record_until_silence(on_level, max_wait)
    if audio is None:
        return ""
    return transcribe(audio)


if __name__ == "__main__":
    print(f"Speech recognition backend: {config.STT_BACKEND}")
    print(f"Speech detector: {'on' if webrtcvad is not None else 'OFF (install webrtcvad-wheels)'}\n")
    load_model()
    for attempt in range(1, 4):
        print(f"[{attempt}/3] Speak now. It stops by itself when you pause.")
        audio = record_until_silence(
            on_level=lambda x: print(f"\r  level |{'#' * int(x * 30):<30}|", end="", flush=True)
        )
        print()
        if audio is None:
            print("  (nobody spoke, timed out)\n")
            continue
        heard_for = len(audio) / config.SAMPLE_RATE
        t1 = time.perf_counter()
        text = transcribe(audio)
        print(f'  Heard: "{text}"')
        print(f"  Recorded {heard_for:.1f} s of audio, transcribed in {time.perf_counter() - t1:.1f} s\n")