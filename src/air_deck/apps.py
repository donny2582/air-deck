"""各簡報軟體的按鍵設定。要支援新的軟體，在 PROFILES 加一筆即可。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from air_deck.winapi import powerpoint_presenting

Keys = tuple[str, ...]  # pyautogui 的按鍵名稱；多個 = 組合鍵；空的 = 不送按鍵


@dataclass(frozen=True)
class AppProfile:
    id: str        # 命令列 --app 用的代號
    name: str      # 終端機顯示的名稱
    button: str    # 預覽視窗按鈕上的字（OpenCV 字型只能用英文）
    start: Keys    # 比讚：開始放映
    end: Keys      # 握拳：結束放映
    prev: Keys     # 上一頁
    next: Keys     # 下一頁
    pointer_on: Keys   # 開雷射筆
    pointer_off: Keys  # 關雷射筆
    # 偵測是否正在放映；None = 無法偵測，靠比讚 / 握拳 / s 鍵自己記
    detect_presenting: Callable[[], bool | None] | None = None


PROFILES: dict[str, AppProfile] = {
    p.id: p
    for p in (
        AppProfile(
            id="ppt", name="PowerPoint", button="PPT",
            start=("f5",), end=("esc",), prev=("up",), next=("down",),
            pointer_on=("ctrl", "l"), pointer_off=("ctrl", "a"),
            detect_presenting=powerpoint_presenting,
        ),
        AppProfile(
            id="slides", name="Google 簡報", button="Slides",
            start=("ctrl", "f5"), end=("esc",), prev=("up",), next=("down",),
            pointer_on=("l",), pointer_off=("l",),
        ),
        # 瀏覽器（Edge / Chrome）內建 PDF 閱讀器：F11 全螢幕，PageUp / PageDown 換頁，沒有雷射筆
        AppProfile(
            id="pdf", name="PDF（瀏覽器）", button="PDF",
            start=("f11",), end=("f11",), prev=("pageup",), next=("pagedown",),
            pointer_on=(), pointer_off=(),
        ),
    )
}
DEFAULT_APP = "ppt"
