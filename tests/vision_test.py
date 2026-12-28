import base64
import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
from openai import OpenAI
from PIL import ImageGrab

from core import config

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
p = config.PROVIDERS["groq"]
client = OpenAI(base_url=p["base_url"], api_key=os.getenv(p["key_env"]), timeout=30)

img = ImageGrab.grab()
img.thumbnail((1280, 1280))
buf = io.BytesIO()
img.convert("RGB").save(buf, "JPEG", quality=80)
url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
print(f"Screenshot ready ({len(buf.getvalue()) // 1024} KB)\n")

keys = ("qwen", "llama-4", "scout", "maverick", "vision", "muse")
ids = sorted(m.id for m in client.models.list().data if any(k in m.id.lower() for k in keys))
print("Candidate models on your key:", ids, "\n")

for mid in ids:
    for extra in ({"reasoning_effort": "none"}, None):
        try:
            t = time.time()
            r = client.chat.completions.create(
                model=mid, max_tokens=120, extra_body=extra,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": "In one short sentence, what is on this screen?"},
                    {"type": "image_url", "image_url": {"url": url}}]}])
            print(f"OK   {mid} ({time.time() - t:.1f}s): {(r.choices[0].message.content or '').strip()[:200]}\n")
            break
        except Exception as e:
            last = str(e)[:140]
    else:
        print(f"FAIL {mid}: {last}\n")