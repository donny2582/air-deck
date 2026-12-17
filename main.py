"""保留 `uv run main.py` 的用法；程式本體在 src/air_deck/。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from air_deck.app import main  # noqa: E402

if __name__ == "__main__":
    main()
