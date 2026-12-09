"""Minimal Gemini client: one HTTP request, no heavy libraries."""
import os
import httpx
from dotenv import load_dotenv

load_dotenv()
MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
_client = httpx.Client(timeout=60, transport=httpx.HTTPTransport(local_address="0.0.0.0"))  # force IPv4


def chat(system, user):
    resp = _client.post(URL, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json={
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
    })
    if resp.status_code != 200:
        raise RuntimeError(f"Gemini error {resp.status_code}: {resp.text}")
    parts = resp.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


if __name__ == "__main__":
    import time
    for _ in range(2):
        t = time.time()
        print(chat("Be brief.", "Say hi"), f"({time.time() - t:.1f} s)")
