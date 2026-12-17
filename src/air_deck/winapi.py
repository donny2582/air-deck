"""Windows 專用的功能。其他作業系統呼叫時什麼都不做（或回傳 None）。"""

from __future__ import annotations

import ctypes
import sys

IS_WINDOWS = sys.platform == "win32"
SLIDESHOW_WINDOW_CLASSES = ("screenClass",)  # PowerPoint 放映視窗的 class 名稱


def _user32():
    return ctypes.windll.user32


def set_dpi_aware() -> None:
    """讓游標座標對應實際螢幕解析度（不受 Windows 縮放影響）。"""
    if IS_WINDOWS:
        try:
            _user32().SetProcessDPIAware()
        except Exception:
            pass


def powerpoint_presenting() -> bool | None:
    """偵測 PowerPoint 是否在放映。非 Windows 回傳 None。"""
    if not IS_WINDOWS:
        return None
    return any(_user32().FindWindowW(c, None) for c in SLIDESHOW_WINDOW_CLASSES)


class FocusKeeper:
    """記住上一個不是預覽視窗的前景視窗（通常是簡報），點完預覽視窗後把焦點還回去。"""

    def __init__(self, own_title: str):
        self.own_title = own_title
        self.own = None
        self.last_other = None

    def track(self) -> None:
        if not IS_WINDOWS:
            return
        user32 = _user32()
        if not self.own:
            self.own = user32.FindWindowW(None, self.own_title)
        fg = user32.GetForegroundWindow()
        if fg and fg != self.own:
            self.last_other = fg

    def restore(self) -> None:
        if IS_WINDOWS and self.last_other and _user32().IsWindow(self.last_other):
            _user32().SetForegroundWindow(self.last_other)
