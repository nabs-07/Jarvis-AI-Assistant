import numpy as np
import sounddevice as sd

SR = 16000


def rec(sec):
    a = sd.rec(int(sec * SR), samplerate=SR, channels=1, dtype="float32")
    sd.wait()
    x = a[:, 0]
    n = SR * 30 // 1000
    frames = x[: len(x) // n * n].reshape(-1, n)
    return np.sqrt((frames ** 2).mean(axis=1))


input("Leave your normal background noise on (fan, TV, people). Press Enter, then do NOT speak for 5 seconds... ")
noise = rec(5)
input("Now press Enter and speak normally for 5 seconds (read anything aloud)... ")
speech = rec(5)

n95 = float(np.percentile(noise, 95))
s80 = float(np.percentile(speech, 80))
print(f"\nBackground noise level (loud end): {n95:.4f}")
print(f"Your voice level:                  {s80:.4f}")
if s80 < n95 * 2:
    print("\nYour voice is NOT much louder than the background. Move the mic closer (or use a headset)"
          " and run this again, because no setting can fix this.")
else:
    print(f"\nSuggested MIN_SPEECH_RMS = {round((n95 * s80) ** 0.5, 3)}")