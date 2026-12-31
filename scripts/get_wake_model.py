"""
Download the offline wake-word model (Vosk small Indian-English, ~36 MB) into models/.
Run once:  myenv\\Scripts\\python scripts\\get_wake_model.py
"""
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MODELS_DIR, VOSK_MODEL_NAME, VOSK_MODEL_DIR  # noqa: E402

URL = f"https://alphacephei.com/vosk/models/{VOSK_MODEL_NAME}.zip"


def main():
    if VOSK_MODEL_DIR.exists():
        print(f"Model already installed: {VOSK_MODEL_DIR}")
        return
    MODELS_DIR.mkdir(exist_ok=True)
    print(f"Downloading {URL} ...")
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "model.zip"
        with urllib.request.urlopen(URL, timeout=60) as r, open(zpath, "wb") as f:
            shutil.copyfileobj(r, f)
        with zipfile.ZipFile(zpath) as z:
            root = MODELS_DIR.resolve()
            for name in z.namelist():                  # refuse paths that escape models/
                if not (root / name).resolve().is_relative_to(root):
                    raise SystemExit(f"Unsafe path in zip: {name}")
            z.extractall(root)
    print(f"Ready: {VOSK_MODEL_DIR}")


if __name__ == "__main__":
    main()
