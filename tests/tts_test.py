import asyncio
import time

import edge_tts
import miniaudio
import numpy as np
import sounddevice as sd

TEXT = "Good evening. All systems are online. How can I help you today?"

# (label, voice, pitch, rate). More negative pitch = deeper.
VARIANTS = [
    ("1  Ryan, pitch -15", "en-GB-RyanNeural", "-15Hz", "-5%"),
    ("2  Ryan, pitch -30", "en-GB-RyanNeural", "-30Hz", "-8%"),
    ("3  Thomas, pitch -25", "en-GB-ThomasNeural", "-25Hz", "-5%"),
    ("4  Christopher, pitch -25", "en-US-ChristopherNeural", "-25Hz", "-5%"),
    ("5  Guy, pitch -30", "en-US-GuyNeural", "-30Hz", "-8%"),
    ("6  William, pitch -25", "en-AU-WilliamNeural", "-25Hz", "-5%"),
]


async def synthesize(text, voice, pitch, rate):
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


def play_mp3(mp3_bytes):
    decoded = miniaudio.decode(
        mp3_bytes,
        output_format=miniaudio.SampleFormat.SIGNED16,
        nchannels=1,
        sample_rate=24000,
    )
    samples = np.frombuffer(decoded.samples, dtype=np.int16)
    sd.play(samples, decoded.sample_rate)
    sd.wait()


def main():
    for label, voice, pitch, rate in VARIANTS:
        print(f"\nVariant {label}")
        try:
            t0 = time.perf_counter()
            mp3 = asyncio.run(synthesize(TEXT, voice, pitch, rate))
            print(f"  synthesis {time.perf_counter() - t0:.2f} s, speaking...")
            play_mp3(mp3)
        except Exception as e:
            print(f"  skipped, this voice failed: {e}")
        time.sleep(0.8)
    print("\nDone. Tell me the number of your favorite.")


if __name__ == "__main__":
    main()