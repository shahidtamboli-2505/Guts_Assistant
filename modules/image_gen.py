"""
Image generation via Gemini (Imagen) REST API.
Saves PNG to outputs/.
"""
from __future__ import annotations
import base64, datetime, requests
from pathlib import Path
from config import GEMINI_API_KEY, GEMINI_IMAGE_MODEL, OUTPUTS_DIR


def generate_image(prompt: str, n: int = 1) -> list[str]:
    """Return list of saved image paths."""
    if not GEMINI_API_KEY or "your_" in GEMINI_API_KEY.lower():
        return []
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_IMAGE_MODEL}:predict?key={GEMINI_API_KEY}")
    payload = {
        "instances": [{"prompt": prompt}],
        "parameters": {
            "sampleCount": max(1, min(4, n)),
            "aspectRatio": "1:1",
        }
    }
    try:
        r = requests.post(url, json=payload, timeout=120)
        if r.status_code != 200:
            print(f"[image_gen] HTTP {r.status_code}: {r.text[:300]}")
            return []
        data = r.json()
    except Exception as e:
        print(f"[image_gen] error: {e}")
        return []

    paths = []
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    predictions = data.get("predictions", [])
    for i, item in enumerate(predictions):
        b64 = item.get("bytesBase64Encoded") or item.get("image", {}).get("bytesBase64Encoded")
        if not b64:
            continue
        out = OUTPUTS_DIR / f"image_{ts}_{i}.png"
        with open(out, "wb") as f:
            f.write(base64.b64decode(b64))
        paths.append(str(out))
    return paths
