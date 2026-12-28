import time

import numpy as np
import sounddevice as sd
from openwakeword.model import Model
from openwakeword.utils import download_models

SAMPLE_RATE = 16000
FRAME = 1280  # 80 ms of audio per step, what openWakeWord expects
THRESHOLD = 0.5  # raise it if it triggers too easily, lower it if it never does
RUN_SECONDS = 60


def main():
    print("Checking wake-word models (the first run needs internet)...")
    download_models()

    model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
    print(f"\nListening for 'Hey Jarvis' for {RUN_SECONDS} seconds. Ctrl+C to stop early.\n")

    start = time.time()
    last_trigger = 0.0
    frames = 0
    total_ms = 0.0
    top_score = 0.0

    try:
        with sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME
        ) as stream:
            while time.time() - start < RUN_SECONDS:
                data, _ = stream.read(FRAME)
                frame = data[:, 0]

                t0 = time.perf_counter()
                scores = model.predict(frame)
                total_ms += (time.perf_counter() - t0) * 1000
                frames += 1

                score = max(scores.values()) if scores else 0.0
                top_score = max(top_score, score)
                bar = "#" * int(score * 30)
                print(f"\rscore {score:0.2f} |{bar:<30}|", end="", flush=True)

                if score > THRESHOLD and time.time() - last_trigger > 2:
                    last_trigger = time.time()
                    print(f"\n>>> WAKE WORD DETECTED (score {score:.2f})")
    except KeyboardInterrupt:
        pass

    print("\n\nStopped.")
    if frames:
        avg = total_ms / frames
        print(f"Highest score heard: {top_score:.2f}")
        print(f"Average processing time: {avg:.1f} ms per 80 ms frame")
        print("(Must stay well under 80 ms to keep up in real time.)")


if __name__ == "__main__":
    main()