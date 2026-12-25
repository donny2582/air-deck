"""游標：把手在攝影機畫面上的位置，變成平順、不跳動的螢幕游標位置（雷射筆、滑鼠模式共用）。

  紅框    手在紅框內移動就能涵蓋整個螢幕；大小跟著手掌大小變（box）
  平滑    手停著時壓住抖動，手一動就立刻跟上（OneEuro）
  不跳動  停住游標（hold）之後再移動，會從原地接著走，不會跳到手現在對應的位置；
          差距在移動途中慢慢補回來，手不動時游標也不會自己飄
"""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Protocol

from air_deck import config
from air_deck.gestures import hand_scale


class CursorOutput(Protocol):
    def move_mouse(self, nx: float, ny: float) -> None: ...


class OneEuro:
    """One Euro 濾波：速度越慢平滑越重（不抖），速度越快平滑越輕（不拖）。"""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.t: float | None = None
        self.x = self.y = self.vx = self.vy = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        return 1 / (1 + 1 / (2 * math.pi * cutoff * dt))

    def __call__(self, x: float, y: float, t: float) -> tuple[float, float]:
        if self.t is None:
            self.t, self.x, self.y = t, x, y
            return x, y
        dt = max(t - self.t, 1e-3)
        a = self._alpha(config.CURSOR_SPEED_CUTOFF, dt)
        self.vx += ((x - self.x) / dt - self.vx) * a
        self.vy += ((y - self.y) / dt - self.vy) * a
        k = self._alpha(config.CURSOR_MIN_CUTOFF + config.CURSOR_BETA * math.hypot(self.vx, self.vy), dt)
        self.t, self.x, self.y = t, self.x + (x - self.x) * k, self.y + (y - self.y) * k
        return self.x, self.y


class Cursor:
    def __init__(self, output: CursorOutput, scale: float = config.POINTER_SCALE):
        self.output = output
        self.scale = self._clamp_scale(scale)  # 紅框倍率（--pointer-scale、- / + 鍵）
        self.hand_size: float | None = None    # 平滑後的手掌大小，決定紅框大小
        # 螢幕寬高比：讓手橫向、縱向移動同樣距離時，游標也移動同樣距離
        self.screen_ratio = getattr(output, "screen_h", 9) / getattr(output, "screen_w", 16)
        self._filter = OneEuro()
        self.reset()

    def reset(self) -> None:
        """重新開始：下一次 move() 直接到手對應的位置。"""
        self.pos: tuple[float, float] | None = None  # 目前游標位置（螢幕比例 0~1）
        self._hand = (0.0, 0.0)                      # 上一幀手對應的螢幕位置（已平滑）
        self._held = False
        self.relative = False  # 比 YA 移過手之後：像觸控板一樣一比一移動，不再補差距
        self._history: deque[tuple[float, float, float]] = deque()
        self._filter.reset()

    # ---- 紅框 ----
    @staticmethod
    def _clamp_scale(scale: float) -> float:
        return round(min(max(scale, config.POINTER_SCALE_MIN), config.POINTER_SCALE_MAX), 2)

    def change_scale(self, step: int) -> None:
        """預覽視窗的 - / + 鍵：step = -1 縮小紅框（更靈敏、手移動更少），+1 放大。"""
        scale = self._clamp_scale(self.scale + step * config.POINTER_SCALE_STEP)
        if scale != self.scale:
            self.scale = scale
            print(f"[{time.strftime('%H:%M:%S')}] 感應範圍倍率 x{scale:.1f}（已記住）")

    def update_hand_size(self, lm) -> None:
        """慢慢跟上手掌大小（手離鏡頭遠近）。"""
        size = hand_scale(lm)
        if self.hand_size is None:
            self.hand_size = size
        else:
            self.hand_size += (size - self.hand_size) * config.HAND_SIZE_SMOOTH

    def box(self) -> tuple[float, float, float, float]:
        """紅框在攝影機畫面上的位置 (x1, y1, x2, y2)，0~1。大小 = 手掌大小 × POINTER_PALMS × 倍率。"""
        size = (self.hand_size or config.DEFAULT_HAND_SIZE) * config.POINTER_PALMS
        lo, hi = config.POINTER_BOX_MIN, config.POINTER_BOX_MAX
        # 先限制大小再乘倍率：手離鏡頭很近、紅框已經最大時，從預設倍率按一下 - 也會馬上縮小
        base_max = hi / max(config.POINTER_SCALE, 1.0)
        bw = min(max(min(size / config.CAMERA_ASPECT, base_max) * self.scale, lo), hi)  # 寬：畫面寬度比例
        bh = min(max(min(size * self.screen_ratio, base_max) * self.scale, lo), hi)     # 高：照螢幕比例，上下左右靈敏度一致
        cy = min(max(config.POINTER_CENTER_Y, bh / 2), 1 - bh / 2)
        return 0.5 - bw / 2, cy - bh / 2, 0.5 + bw / 2, cy + bh / 2

    # ---- 移動 ----
    def move(self, x: float, y: float, now: float, speed: float = 1.0) -> None:
        """x, y：手在攝影機畫面上的位置 (0~1)；speed < 1 時游標放慢（準備點擊時對準用）。"""
        x1, y1, x2, y2 = self.box()
        # 手在紅框裡的位置 -> 螢幕位置；手快到紅框邊緣時，游標就已經到螢幕邊緣
        o = config.POINTER_OVERSHOOT
        hx = (x - x1) / (x2 - x1) * (1 + 2 * o) - o
        hy = (y - y1) / (y2 - y1) * (1 + 2 * o) - o

        if self._held or self.pos is None:
            self._filter.reset()
            self._hand = self._filter(hx, hy, now)
            if self.pos is None:  # 第一次：直接到手對應的位置
                self._goto(*self._hand)
            self._held = False    # 停住後：從原地接著走，這一幀先不動
            return

        px, py = self._hand
        self._hand = fx, fy = self._filter(hx, hy, now)
        # 手跟游標的位置有差距時，移動途中慢慢補回來；手幾乎不動時不補，游標才不會自己飄
        blend = min(math.hypot(self._filter.vx, self._filter.vy) / config.CURSOR_CATCH_UP_SPEED, 1.0)
        blend *= 0.0 if self.relative else speed  # 放慢時也少補一點，不然補差距會抵消放慢
        self._goto(self._advance(self.pos[0], px, fx, blend, speed), self._advance(self.pos[1], py, fy, blend, speed))

        self._history.append((now, *self.pos))
        while now - self._history[0][0] > 0.5:
            self._history.popleft()

    @staticmethod
    def _advance(pos: float, before: float, after: float, blend: float, speed: float) -> float:
        """手從 before 移到 after，游標從 pos 要移到哪裡。

        讓「游標離螢幕邊緣的距離」和「手離紅框邊緣的距離」同時走完，所以不管差距多少，
        往任何一邊移動都到得了螢幕邊緣，途中也不會跳。沒有差距時就是一比一。
        """
        edge = 1.0 if after > before else 0.0
        hand_left = (edge - before) if edge else before  # 手已經超出紅框時 <= 0，用最大倍率
        lo, hi = config.CURSOR_GAIN_MIN, config.CURSOR_GAIN_MAX
        gain = min(max(abs(edge - pos) / hand_left, lo), hi) if hand_left > 1e-6 else hi
        return min(max(pos + (after - before) * (1 + (gain - 1) * blend) * speed, 0.0), 1.0)

    def _goto(self, nx: float, ny: float) -> None:
        self.pos = (nx, ny)
        self.output.move_mouse(nx, ny)

    def hold(self) -> None:
        """游標停在原地，直到下一次 move()。"""
        self._held = True

    def rewind(self, now: float) -> None:
        """回到手指開始捏之前的位置並停住：捏的動作會帶動手，點擊才不會偏掉。

        只修正小偏移；手正在快速移動時不動，避免游標往回跳。
        """
        if self.pos is not None:
            before = [e for e in self._history if now - e[0] >= config.REWIND_SECONDS]
            if before and math.dist(before[-1][1:], self.pos) < config.REWIND_MAX:
                self._goto(*before[-1][1:])
        self.hold()
