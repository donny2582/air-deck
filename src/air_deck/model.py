"""MediaPipe 手部模型：第一次執行時下載到 models/。"""

from __future__ import annotations

import urllib.request
from pathlib import Path

from air_deck import config


def ensure_model(path: Path = config.MODEL_PATH, url: str = config.MODEL_URL) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"下載手部模型到 {path} ...")
        urllib.request.urlretrieve(url, path)
    return path
