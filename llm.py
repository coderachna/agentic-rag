"""Minimal Gemini client: one HTTP request, no heavy libraries."""
import json
import os
import re
import time

import httpx
from dotenv import load_dotenv

load_dotenv()
MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
_client = httpx.Client(timeout=60, transport=httpx.HTTPTransport(local_address="0.0.0.0"))  # force IPv4
CALLS = 0          # how many requests were sent (the evaluation script reports this)
RETRY_WAITS = [5, 15, 30, 60]   # seconds to wait after "too many requests" / server busy


def chat(system, user, json_mode=False):
    global CALLS
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
    }
    if json_mode:  # ask Gemini to reply with valid JSON only
        body["generationConfig"] = {"responseMimeType": "application/json"}
    for wait in RETRY_WAITS + [None]:
        CALLS += 1
        resp = _client.post(URL, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body)
        # 429 = too many requests (free-tier rate limit), 500/503 = server busy: wait and retry
        if resp.status_code in (429, 500, 503) and wait is not None:
            print(f"  (Gemini {resp.status_code}, waiting {wait} s and retrying)")
            time.sleep(wait)
            continue
        break
    if resp.status_code != 200:
        raise RuntimeError(f"Gemini error {resp.status_code}: {resp.text}")
    parts = resp.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def chat_json(system, user):
    """Like chat(), but returns parsed JSON. Tolerates ```json fences around the reply."""
    text = chat(system, user, json_mode=True).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


if __name__ == "__main__":
    import time
    for _ in range(2):
        t = time.time()
        print(chat("Be brief.", "Say hi"), f"({time.time() - t:.1f} s)")
    print(chat_json("Reply in JSON.", 'Return {"ok": true}'))