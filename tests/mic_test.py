import os
import wave

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000  # 16 kHz mono is what speech recognition expects
SECONDS = 4


def main():
    print("Input devices found:")
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            print(f"  [{i}] {d['name']}")
    print(f"\nDefault input device index: {sd.default.device[0]}")

    print(f"\nRecording {SECONDS} seconds... speak now!")
    try:
        audio = sd.rec(
            int(SECONDS * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
        )
        sd.wait()
    except Exception as e:
        print(f"\nRecording failed: {e}")
        return

    peak = int(np.abs(audio).max())
    print(f"Done. Peak level: {peak} / 32767")
    if peak < 500:
        print("That is very quiet. The mic may be muted or the wrong device is selected.")
    elif peak > 30000:
        print("That is very loud and may be clipping. Try speaking a bit further away.")
    else:
        print("Level looks good.")

    out_path = os.path.join(os.path.dirname(__file__), "..", "data", "mic_test.wav")
    out_path = os.path.abspath(out_path)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    print(f"Saved to {out_path}")

    print("Playing it back... you should hear yourself.")
    sd.play(audio, SAMPLE_RATE)
    sd.wait()
    print("Finished.")


if __name__ == "__main__":
    main()