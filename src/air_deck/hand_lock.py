"""比 OK 停住鎖定一隻手，之後每幀用位置（和左右手）追蹤同一隻手。"""

from __future__ import annotations

import math
import time

from air_deck import config
from air_deck.gestures import is_ok_sign, palm_center


class HandLock:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.locked = False
        self.pos: tuple[float, float] | None = None
        self.label: str | None = None
        self.last_seen = 0.0
        self.ok_start: float | None = None
        self.ok_pos: tuple[float, float] | None = None
        self.just_switched = False  # 這一幀剛鎖定 / 換手

    def ok_progress(self, now: float) -> float:
        if self.ok_start is None or self.ok_pos is None:
            return 0.0
        if self.locked and self.pos and math.dist(self.ok_pos, self.pos) <= config.LOCK_MAX_JUMP:
            return 0.0  # 已經鎖定的那隻手（例如滑鼠模式的捏合很像 OK），不用顯示進度
        return min((now - self.ok_start) / config.LOCK_HOLD_SECONDS, 1.0)

    def update(self, hands: list, labels: list[str | None], now: float) -> int | None:
        """回傳要拿來控制的那隻手的 index；沒鎖定或找不到就回傳 None。"""
        self.just_switched = False
        if not self.enabled:
            return 0 if hands else None

        locked_idx = self._check_ok_sign(hands, labels, now)
        if locked_idx is not None:
            return locked_idx
        if not self.locked:
            return None
        return self._follow(hands, labels, now)

    def _check_ok_sign(self, hands: list, labels: list[str | None], now: float) -> int | None:
        """任何一隻手比 OK 停住 -> 鎖定（或換成）那隻手，回傳它的 index。"""
        ok_idx = None
        for i, lm in enumerate(hands):
            if is_ok_sign(lm):
                c = palm_center(lm)
                # 同時有多隻手比 OK 時，延續上一幀那隻
                if ok_idx is None or (
                    self.ok_pos is not None
                    and math.dist(c, self.ok_pos) < math.dist(palm_center(hands[ok_idx]), self.ok_pos)
                ):
                    ok_idx = i
        if ok_idx is None:
            self.ok_start = self.ok_pos = None
            return None

        c = palm_center(hands[ok_idx])
        if self.ok_start is None or self.ok_pos is None or math.dist(c, self.ok_pos) > config.LOCK_MAX_JUMP:
            self.ok_start = now
        self.ok_pos = c
        if now - self.ok_start < config.LOCK_HOLD_SECONDS:
            return None

        changed = not self.locked or self.pos is None or math.dist(c, self.pos) > config.LOCK_MAX_JUMP
        self.locked, self.pos, self.label, self.last_seen = True, c, labels[ok_idx], now
        self.ok_start = None
        self.just_switched = changed
        if changed:
            print(f"[{time.strftime('%H:%M:%S')}] 已鎖定手（{self.label or '?'}）")
        return ok_idx

    def _follow(self, hands: list, labels: list[str | None], now: float) -> int | None:
        """已鎖定：找離上次位置最近的手，左右手不同就加懲罰。"""
        best, best_d = None, float("inf")
        for i, lm in enumerate(hands):
            d = math.dist(palm_center(lm), self.pos)
            if self.label and labels[i] and labels[i] != self.label:
                d += config.LOCK_LABEL_PENALTY
            if d < best_d:
                best, best_d = i, d
        lost_for = now - self.last_seen
        max_d = config.LOCK_MAX_JUMP if lost_for < 0.3 else config.LOCK_REACQUIRE_DIST
        if best is not None and best_d <= max_d:
            self.pos, self.last_seen = palm_center(hands[best]), now
            return best

        if lost_for > config.LOCK_LOST_TIMEOUT:
            self.locked = False
            print(f"[{time.strftime('%H:%M:%S')}] 鎖定的手消失太久，已解除鎖定，請重新比 OK")
        return None
