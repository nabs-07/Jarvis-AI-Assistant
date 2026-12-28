import sounddevice as sd
from openwakeword.model import Model
from openwakeword.utils import download_models

from core import config

FRAME = 1280  # 80 ms of audio per step
_model = None


def load_model():
    """Load the wake-word model once."""
    global _model
    if _model is None:
        try:
            _model = Model(wakeword_models=[config.WAKE_WORD_MODEL], inference_framework="onnx")
        except Exception:
            download_models()  # first run: fetch the model files, then retry
            _model = Model(wakeword_models=[config.WAKE_WORD_MODEL], inference_framework="onnx")
    return _model


def wait_for_wake_word(should_stop):
    """Block until the wake word is heard. Returns True if heard, False if should_stop() became True."""
    model = load_model()
    if hasattr(model, "reset"):
        model.reset()
    with sd.InputStream(
        samplerate=config.SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME
    ) as stream:
        while not should_stop():
            data, _ = stream.read(FRAME)
            scores = model.predict(data[:, 0])
            if scores and max(scores.values()) > config.WAKE_THRESHOLD:
                return True
    return False