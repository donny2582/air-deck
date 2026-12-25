"""自動記憶：把使用者調過的設定存在電腦裡，下次打開直接沿用。

存在 %APPDATA%\\AirDeck\\settings.json（環境變數 AIR_DECK_SETTINGS 可以改位置），只有這幾個值，
不會上傳，也沒有任何攝影機畫面。跟預設值一樣的不存，之後程式改了預設值才會跟著更新。
檔案壞掉、讀不到或寫不進去都不影響使用，只是不記得而已。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from air_deck import config
from air_deck.apps import DEFAULT_APP, PROFILES


@dataclass
class Settings:
    app: str = DEFAULT_APP                        # 上次用的版本（ppt / slides / pdf）
    pointer_scale: float = config.POINTER_SCALE   # 紅框大小（Area）
    pinch: float = config.PINCH_ON                # 捏合鬆緊（Pinch）
    index_apart: float = config.INDEX_APART       # 捏中指時食指要離多遠（校正結果）
    window_w: int = config.PREVIEW_WIDTH          # 預覽視窗大小
    window_h: int = config.PREVIEW_HEIGHT


def _valid(name: str, value) -> bool:
    if name == "app":
        return value in PROFILES if isinstance(value, str) else False
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    lo, hi = {"pointer_scale": (config.POINTER_SCALE_MIN, config.POINTER_SCALE_MAX),
              "pinch": (config.PINCH_ON_MIN, config.PINCH_ON_MAX),
              "index_apart": (config.INDEX_APART_MIN, config.INDEX_APART_MAX)}.get(name, (200, 10000))
    return lo <= value <= hi and (not name.startswith("window") or isinstance(value, int))


def default_path() -> Path:
    if custom := os.environ.get("AIR_DECK_SETTINGS"):
        return Path(custom)
    return Path(os.environ.get("APPDATA") or Path.home() / ".config") / "AirDeck" / "settings.json"


class SettingsStore:
    def __init__(self, path: Path | None = None):
        self.path = path or default_path()
        self._saved = Settings()
        self._next_save = 0.0

    def load(self) -> Settings:
        """讀取上次的設定；沒有檔案或某個值不合理，就用預設值。"""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        self._saved = Settings(**{f.name: data[f.name] for f in fields(Settings)
                                  if f.name in data and _valid(f.name, data[f.name])})
        return Settings(**asdict(self._saved))

    def save(self, current: Settings, now: float | None = None) -> None:
        """有改變才寫檔。給 now 時每秒最多寫一次（主迴圈每幀呼叫，直接關掉視窗也不會漏存）。"""
        if now is not None and now < self._next_save:
            return
        if now is not None:
            self._next_save = now + 1.0
        if current == self._saved:
            return
        self._saved = Settings(**asdict(current))
        defaults = asdict(Settings())
        data = {k: v for k, v in asdict(current).items() if v != defaults[k]}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")  # 先寫暫存檔再換過去，寫到一半關機也不會壞掉
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as e:
            print(f"設定存不進去（{e}），這次的調整下次不會記得")
