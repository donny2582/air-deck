"""實際送出按鍵與移動滑鼠。Controller 只透過這裡碰鍵盤滑鼠，方便測試時換成假的。"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from air_deck import config


class Glider:
    """讓游標在攝影機的兩幀之間平順滑過去。

    攝影機每秒約 30 幀，直接設定位置會一格一格跳；這裡用背景執行緒每秒更新 GLIDE_HZ 次。
    到達目標後就停下來等，不會一直搶真的滑鼠。
    """

    def __init__(self, get_pos: Callable[[], tuple[int, int]], set_pos: Callable[[tuple[int, int]], None]):
        self._get_pos, self._set_pos = get_pos, set_pos
        self._cond = threading.Condition()
        self._start = self._target = self._pos = (0.0, 0.0)
        self._t0 = 0.0
        self._moving = False
        threading.Thread(target=self._run, daemon=True).start()

    def to(self, x: float, y: float) -> None:
        with self._cond:
            now = time.perf_counter()
            if not self._moving and now - self._t0 > 0.2:
                self._pos = self._get_pos()  # 停了一陣子，游標可能被真的滑鼠移走了
            self._start, self._target, self._t0, self._moving = self._pos, (x, y), now, True
            self._cond.notify()

    def finish(self) -> None:
        """立刻到達目標：按下 / 放開滑鼠鍵之前呼叫，才會點在對的位置。"""
        with self._cond:
            if self._moving:
                self._step(1.0)

    def _step(self, p: float) -> None:
        (x0, y0), (x1, y1) = self._start, self._target
        self._pos = (x0 + (x1 - x0) * p, y0 + (y1 - y0) * p)
        self._set_pos((round(self._pos[0]), round(self._pos[1])))
        self._moving = p < 1

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._moving:
                    self._cond.wait()
                self._step(min((time.perf_counter() - self._t0) / config.GLIDE_SECONDS, 1.0))
            time.sleep(1 / config.GLIDE_HZ)


class KeyboardMouse:
    """用 pyautogui 送按鍵、pynput 移動滑鼠。dry_run 時什麼都不送。"""

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        import pyautogui
        from pynput.mouse import Button
        from pynput.mouse import Controller as MouseController

        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0
        self._pyautogui = pyautogui
        self._mouse = MouseController()
        self._buttons = {"left": Button.left, "right": Button.right}
        self.screen_w, self.screen_h = pyautogui.size()
        self._glider = None if dry_run else Glider(
            lambda: self._mouse.position, lambda pos: setattr(self._mouse, "position", pos))

    def send(self, keys: tuple[str, ...]) -> None:
        if self.dry_run or not keys:
            return
        if len(keys) > 1:
            self._pyautogui.hotkey(*keys)
        else:
            self._pyautogui.press(keys[0])

    def move_mouse(self, nx: float, ny: float) -> None:
        """nx, ny：螢幕比例 0~1。游標會平順滑過去。"""
        if self._glider:
            self._glider.to(nx * (self.screen_w - 1), ny * (self.screen_h - 1))

    def click(self, button: str = "left") -> None:
        if self._glider:
            self._glider.finish()
            self._mouse.click(self._buttons[button])

    def mouse_down(self) -> None:
        """按下左鍵。"""
        if self._glider:
            self._glider.finish()
            self._mouse.press(self._buttons["left"])

    def mouse_up(self) -> None:
        """放開左鍵。"""
        if self._glider:
            self._glider.finish()
            self._mouse.release(self._buttons["left"])

    def scroll(self, steps: float) -> None:
        """捲動滾輪；正數往上、負數往下。可以不到一格（例如 0.25），捲起來比較平順。"""
        if not self.dry_run and steps:
            self._mouse.scroll(0, steps)
