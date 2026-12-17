"""實際送出按鍵與移動滑鼠。Controller 只透過這裡碰鍵盤滑鼠，方便測試時換成假的。"""

from __future__ import annotations


class KeyboardMouse:
    """用 pyautogui 送按鍵、pynput 移動滑鼠。dry_run 時什麼都不送。"""

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        import pyautogui
        from pynput.mouse import Controller as MouseController

        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0
        self._pyautogui = pyautogui
        self._mouse = MouseController()
        self.screen_w, self.screen_h = pyautogui.size()

    def send(self, keys: tuple[str, ...]) -> None:
        if self.dry_run or not keys:
            return
        if len(keys) > 1:
            self._pyautogui.hotkey(*keys)
        else:
            self._pyautogui.press(keys[0])

    def move_mouse(self, nx: float, ny: float) -> None:
        """nx, ny：螢幕比例 0~1。"""
        if self.dry_run:
            return
        self._mouse.position = (int(nx * (self.screen_w - 1)), int(ny * (self.screen_h - 1)))
