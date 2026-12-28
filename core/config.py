# JARVIS settings.
# API keys and other secrets do NOT go in this file (they go in the .env file).
import os

# ---- Voice output (text-to-speech) ----
VOICE_NAME = "en-US-ChristopherNeural"
VOICE_PITCH = "-25Hz"   # more negative = deeper
VOICE_RATE = "-5%"      # negative = slower

# ---- Audio input / speech recognition ----
SAMPLE_RATE = 16000
STT_MODEL = "base.en"       # local fallback model
STT_LANGUAGE = "en"
SILENCE_SECONDS = 0.5     # how long a pause means "I finished talking"
MAX_WAIT_SECONDS = 6        # give up if nobody speaks for this long after the wake word
MAX_RECORD_SECONDS = 20    # hard limit for one sentence

# ---- Noise rejection ----
VAD_MODE = 2                 # speech detector strictness, 0 to 3 (3 = strictest)
SPEECH_START_FRAMES = 5   # needs a longer burst of speech before it starts listening
MIN_UTTERANCE_SECONDS = 0.3  # ignores short bangs and clicks
MIN_SPEECH_RMS = 0.03        # minimum loudness that counts as speech (lower it if JARVIS misses you)

# ---- Wake word ----
WAKE_WORD_MODEL = "hey_jarvis"
WAKE_THRESHOLD = 0.4         # raise it if it triggers by accident, lower it if it misses you
WAKE_VAD_THRESHOLD = 0.4

# ---- Conversation ----
FOLLOWUP_SECONDS = 15   # how long JARVIS keeps listening after an answer, without the wake word
AFTER_STOP_SECONDS = 60  # how long the screen stays open, listening, after a stop

# ---- AI brain ----
BRAIN_PROVIDER = "groq"   # "groq" or "gemini"
PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-20b",
        "extra": {"reasoning_effort": "low"},  # think less = answer sooner
        "key_env": "GROQ_API_KEY",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.1-flash-lite",     # check the current free model name in Google AI Studio
        "key_env": "GEMINI_API_KEY",
    },
}
BRAIN_MAX_TOKENS = 700    # keeps answers short, so the voice is quick
BRAIN_TEMPERATURE = 0.5
MEMORY_TURNS = 8          # how many recent exchanges JARVIS remembers in one conversation
USER_TITLE = "Sir"        # how JARVIS addresses you

# ---- Weather ----
HOME_CITY = "Karachi"     # used when you ask for the weather without naming a city

# ---- Speech recognition backend ----
STT_BACKEND = "groq"                    # "groq" = fast, online; "local" = offline, slower
STT_GROQ_MODEL = "whisper-large-v3-turbo"

# ---- Screen reading (vision) ----
VISION_MODEL = "qwen/qwen3.8-27b"

# ---- Documents JARVIS creates ----
OUTPUT_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "JARVIS")

# ---- Saying "stop" while JARVIS is speaking ----
BARGE_IN = True            # set to False to switch this off
BARGE_IN_MIN_RMS = 0.03    # how loud you must be, at least
BARGE_IN_RATIO = 1.8       # how much louder than JARVIS's own echo (higher = less sensitive)