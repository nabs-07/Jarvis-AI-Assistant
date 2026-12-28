import time

import sounddevice as sd
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000
SECONDS = 5
MODEL_SIZE = "base.en"  # try "tiny.en" if this is too slow


def main():
    print(f"Loading model '{MODEL_SIZE}' (the first run downloads it, so you need internet)...")
    t0 = time.perf_counter()
    model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
    print(f"Model loaded in {time.perf_counter() - t0:.1f} s")

    input(f"\nPress Enter, then speak for {SECONDS} seconds... ")
    print("Recording... speak now!")
    audio = sd.rec(
        int(SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
    )
    sd.wait()
    audio = audio[:, 0]

    print("Transcribing...")
    t0 = time.perf_counter()
    segments, _info = model.transcribe(
        audio, language="en", beam_size=1, vad_filter=True
    )
    text = " ".join(seg.text.strip() for seg in segments)
    elapsed = time.perf_counter() - t0

    print(f'\nHeard: "{text}"')
    print(f"Transcription took {elapsed:.1f} s for {SECONDS} s of audio")


if __name__ == "__main__":
    main()