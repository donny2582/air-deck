"""手勢 -> 動作的狀態機。

每一幀呼叫 update(手部關節, 時間)，依序判斷（前面的成立就不往下看）：
  1. 張開手掌停住 1.5 秒 -> 切換滑鼠模式（任何時候都有效；要離開時五指要撐開）
  2. 滑鼠模式中：全部交給 MouseMode（點擊、拖移、捲動），簡報手勢全部停用
  3. 未放映（編輯）：只認「比讚停住 -> 開始放映」
  4. 放映中：食指朝上/朝下、揮手換頁；握拳結束；兩指併攏/YA 開關雷射筆
"""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Protocol

from air_deck import config
from air_deck.apps import DEFAULT_APP, PROFILES, AppProfile
from air_deck.calibration import DONE, Calibration
from air_deck.cursor import Cursor
from air_deck.gestures import Gesture, classify, fingers_spread, four_fingers_open, palm_center, palm_size
from air_deck.mouse_mode import MouseMode, MouseOutput

PREV, NEXT = "上一頁", "下一頁"
POINTER_ON, POINTER_OFF = "開啟雷射筆", "關閉雷射筆"
START, END = "開始放映", "結束放映"


class Output(MouseOutput, Protocol):
    def send(self, keys: tuple[str, ...]) -> None: ...
    def move_mouse(self, nx: float, ny: float) -> None: ...


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}")


class Controller:
    def __init__(self, output: Output, app: str = DEFAULT_APP, swap_swipe: bool = False,
                 swipe_scale: float = 1.0, pointer_scale: float = config.POINTER_SCALE,
                 pinch_on: float = config.PINCH_ON,
                 index_apart: float = config.INDEX_APART):
        self.output = output
        self.app = app
        self.swap_swipe = swap_swipe
        self.swipe_scale = max(swipe_scale, 0.1)  # 揮手靈敏度倍率（--swipe-sensitivity）
        self.cursor = Cursor(output, pointer_scale)  # 雷射筆、滑鼠模式共用的游標

        self.paused = False
        self.pointer_on = False
        self.mouse_mode = False
        self.mouse = MouseMode(output, self.cursor, pinch_on, index_apart)
        self.calibration: Calibration | None = None  # 校正中才有值
        self.last_action: dict[str, float] = {}
        self.message_t = 0.0  # 上次觸發動作的時間（預覽畫面顯示 ACTION!）

        # 手勢穩定判斷
        self.raw_gesture = Gesture.NONE
        self.raw_count = 0
        self.stable = Gesture.NONE

        # 停住計時
        self.hold_start: float | None = None
        self.hold_gesture: Gesture | None = None
        self.hold_done = False
        self.hold_anchor: tuple[float, float] | None = None

        # 揮手
        self.history: deque[tuple[float, float, float, bool, float]] = deque()  # (t, x, y, 四指張開, 手掌大小)
        self.last_swipe = 0.0
        self.last_swipe_dir = 0

        # 放映狀態
        self.presenting = False
        self.manual_presenting = False  # 自己記的狀態：比讚後 True、握拳後 False、也可按 s 切換
        self._last_detected = False
        self._presenting_checked = 0.0

    @property
    def profile(self) -> AppProfile:
        return PROFILES[self.app]

    # ---- 外部操作（預覽視窗的按鈕 / 鍵盤） ----
    def set_app(self, app: str) -> None:
        if app == self.app:
            return
        if self.pointer_on:
            self.set_pointer(False)  # 用舊版本的按鍵關掉雷射筆
        self.app = app
        self.manual_presenting = False
        self._presenting_checked = 0.0
        log(f"切換為 {self.profile.name} 版本")

    def toggle_presenting(self) -> None:
        self.manual_presenting = not self.presenting
        self._presenting_checked = 0.0

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        if self.paused:
            self.mouse.release()
        print("暫停" if self.paused else "恢復")

    def set_mouse_mode(self, on: bool) -> None:
        if on == self.mouse_mode:
            return
        if on:
            if self.pointer_on:
                self.set_pointer(False)  # 雷射筆跟滑鼠模式都會動游標，先關掉
            self.history.clear()  # 避免剛才的手部軌跡被當成揮手
        else:
            self.mouse.release()  # 拖移中要先放開左鍵
        self.mouse_mode = on
        self.cursor.reset()
        self.message_t = time.time()
        log(f"滑鼠模式 {'開啟（簡報手勢暫停）' if on else '關閉（回到簡報手勢）'}")

    def reset_settings(self) -> None:
        """Reset 按鈕：紅框大小、捏合鬆緊回到預設，游標重新對準紅框。模式與鎖定的手不變。"""
        self.mouse.release()
        self.cursor.reset()
        self.cursor.scale = config.POINTER_SCALE
        self.mouse.pinch_on = config.PINCH_ON
        self.mouse.index_apart_min = config.INDEX_APART
        self.calibration = None
        self.message_t = time.time()
        log("已恢復預設：紅框大小、捏合鬆緊、游標位置")

    def toggle_calibration(self) -> None:
        """Calib 按鈕：開始校正；校正中再按一次就取消，沿用原本的設定。"""
        self.reset_hand()  # 捏著時先放開左鍵
        if self.calibration:
            if self.calibration.step != DONE:
                log("取消校正，設定不變")
            self.calibration = None
            return
        if self.pointer_on:
            self.set_pointer(False)
        self.calibration = Calibration()
        log("開始校正：照預覽畫面的提示做（再按一次 Calib 取消）")

    def _update_calibration(self, lm, now: float) -> None:
        calib = self.calibration
        before = calib.step
        if lm is None:
            calib.lost()
        else:
            calib.update(lm, now)
        if calib.step == DONE and before != DONE:
            self.mouse.pinch_on, self.mouse.index_apart_min = calib.result.pinch, calib.result.apart
            log(f"校正完成：捏合鬆緊 {calib.result.pinch}，食指分開 {calib.result.apart}（已記住）")
        if calib.finished:
            self.calibration = None
            self.reset_hand()

    def shutdown(self) -> None:
        """程式結束前呼叫：確保沒有按住的滑鼠鍵。"""
        self.mouse.release()

    def reset_hand(self) -> None:
        """手不見了或換手：清掉手勢狀態。"""
        self.mouse.release()
        self.cursor.reset()
        self.history.clear()
        self.hold_start, self.hold_gesture, self.hold_done = None, None, False
        self.raw_gesture, self.raw_count, self.stable = Gesture.NONE, 0, Gesture.NONE

    # ---- 放映狀態 ----
    def refresh_presenting(self, now: float) -> None:
        if now - self._presenting_checked < config.PRESENTING_CHECK_INTERVAL:
            return
        self._presenting_checked = now
        detect = self.profile.detect_presenting
        detected = bool(detect and detect())
        if self._last_detected and not detected:
            self.manual_presenting = False  # 偵測到放映視窗關掉了
        self._last_detected = detected
        # 偵測或自己記的狀態任一為真就算放映中，偵測失效時（例如 WPS）也能用
        presenting = detected or self.manual_presenting
        if presenting != self.presenting:
            src = "偵測到放映視窗" if detected else "手動/手勢狀態"
            log(f"模式 -> {'放映中' if presenting else '編輯'}（{src}）")
        self.presenting = presenting
        if not self.presenting:
            self.pointer_on = False

    # ---- 輸出 ----
    def fire(self, name: str, keys: tuple[str, ...]) -> bool:
        now = time.time()
        if now - self.last_action.get(name, 0) < config.ACTION_COOLDOWN:
            return False
        self.last_action[name] = now
        self.message_t = now
        log(f"{name}  ({'+'.join(keys) or '不送按鍵'})")
        self.output.send(keys)
        return True

    def turn_page(self, name: str) -> None:
        """每次換頁都直接觸發（不受同類冷卻限制）。"""
        self.last_action.pop(name, None)
        self.fire(name, self.profile.prev if name == PREV else self.profile.next)

    def set_pointer(self, on: bool) -> None:
        if on:
            self.last_action.pop(POINTER_OFF, None)
            if self.fire(POINTER_ON, self.profile.pointer_on):
                self.pointer_on = True
                self.cursor.reset()
        else:
            self.last_action.pop(POINTER_ON, None)
            if self.fire(POINTER_OFF, self.profile.pointer_off):
                self.pointer_on = False

    # ---- 主邏輯 ----
    def update(self, lm, now: float) -> None:
        if self.calibration:  # 校正中：任何手勢都不作用
            self._update_calibration(lm, now)
            return
        if lm is None:
            if not (self.mouse_mode and self.mouse.tolerate_lost(now)):
                self.reset_hand()
            return

        g = classify(lm)
        if self.mouse_mode and g == Gesture.OPEN and (self.mouse.pinching or not fingers_spread(lm)):
            g = Gesture.NONE  # 滑鼠模式中手放鬆張開很自然，五指用力撐開才算「要離開」
        self._update_stable(g)
        if not self.mouse.pinching:  # 捏著時紅框不變，游標才不會偏掉
            self.cursor.update_hand_size(lm)
        cx, cy = palm_center(lm)

        self.refresh_presenting(now)
        if self.paused:
            return

        # 1. 張開手掌停住 -> 切換滑鼠模式（放映中、編輯中、滑鼠模式中都有效）
        if self.track_hold(now, cx, cy, Gesture.OPEN, config.MOUSE_TOGGLE_SECONDS):
            self.set_mouse_mode(not self.mouse_mode)
            return

        # 2. 滑鼠模式：簡報手勢全部不看
        if self.mouse_mode:
            self.mouse.update(lm, g == self.stable == Gesture.OPEN, now)
            return

        if not self.presenting:
            self.history.clear()
            if self.track_hold(now, cx, cy, Gesture.THUMBS_UP, config.HOLD_SECONDS):
                if self.fire(START, self.profile.start):
                    self.manual_presenting = True
                self._presenting_checked = 0.0  # 下一幀立刻重新偵測
            return

        # 雷射筆模式：兩指併攏時指尖帶動游標（只剩食指時也跟著動，不換頁）
        if self.pointer_on and g in (Gesture.TWO_TOGETHER, Gesture.NONE, Gesture.INDEX_UP, Gesture.INDEX_DOWN):
            self.cursor.move((lm[8].x + lm[12].x) / 2, (lm[8].y + lm[12].y) / 2, now)

        # 揮手偵測：四指張開就算（不要求拇指），中間偶爾認不出來的模糊幀也保留
        self.history.append((now, cx, cy, four_fingers_open(lm), palm_size(lm)))
        while self.history and now - self.history[0][0] > config.SWIPE_WINDOW:
            self.history.popleft()
        if self.detect_swipe(now):
            return

        if self.track_hold(now, cx, cy, Gesture.FIST, config.HOLD_SECONDS):
            if self.pointer_on:
                self.set_pointer(False)
            if self.fire(END, self.profile.end):
                self.manual_presenting = False
            self._presenting_checked = 0.0
        elif not self.pointer_on:
            # 食指朝上 = 上一頁、朝下 = 下一頁；每比一次只翻一頁
            if self.track_hold(now, cx, cy, Gesture.INDEX_UP, config.POINT_HOLD_SECONDS):
                self.turn_page(PREV)
            elif self.track_hold(now, cx, cy, Gesture.INDEX_DOWN, config.POINT_HOLD_SECONDS):
                self.turn_page(NEXT)

        if self.stable == Gesture.TWO_TOGETHER and not self.pointer_on:
            self.set_pointer(True)
        elif self.stable == Gesture.YA and self.pointer_on:
            self.set_pointer(False)

    def _update_stable(self, g: Gesture) -> None:
        """同一個手勢連續 STABLE_FRAMES 幀才算穩定，避免抖動誤觸。"""
        if g == self.raw_gesture:
            self.raw_count += 1
        else:
            self.raw_gesture, self.raw_count = g, 1
        if self.raw_count >= config.STABLE_FRAMES and self.stable != g:
            self.stable = g
            if g != Gesture.NONE:
                print(f"  手勢 {g}（模式：{'放映中' if self.presenting else '編輯'}）")

    def track_hold(self, now: float, cx: float, cy: float, gesture: Gesture, seconds: float) -> bool:
        """目前穩定手勢是 gesture 且在原地停住 seconds 秒時回傳 True；每次比出只觸發一次。"""
        if self.stable != gesture:
            if self.hold_gesture == gesture:
                self.hold_gesture, self.hold_start, self.hold_done = None, None, False
            return False
        if self.hold_gesture != gesture or self.hold_start is None or self.hold_anchor is None:
            self.hold_gesture, self.hold_start, self.hold_anchor, self.hold_done = gesture, now, (cx, cy), False
            return False
        if self.hold_done:
            return False
        if math.hypot(cx - self.hold_anchor[0], cy - self.hold_anchor[1]) > config.HOLD_MAX_MOVE:
            self.hold_start, self.hold_anchor = now, (cx, cy)  # 有在動，重新計時
            return False
        if now - self.hold_start >= seconds and now - self.last_swipe > config.SWIPE_COOLDOWN:
            self.hold_done = True
            return True
        return False

    def hold_progress(self, now: float) -> float:
        if self.hold_start is None or self.hold_done or self.hold_gesture is None:
            return 0.0
        if self.hold_gesture == Gesture.OPEN:
            seconds = config.MOUSE_TOGGLE_SECONDS
        elif self.hold_gesture.startswith("INDEX"):
            seconds = config.POINT_HOLD_SECONDS
        else:
            seconds = config.HOLD_SECONDS
        return min((now - self.hold_start) / seconds, 1.0)

    def detect_swipe(self, now: float) -> bool:
        h = self.history
        if len(h) < 3 or now - self.last_swipe < config.SWIPE_SAME_DIR_COOLDOWN:
            return False
        if sum(e[3] for e in h) < len(h) * config.SWIPE_OPEN_RATIO or not h[-1][3] and not h[-2][3]:
            return False
        _, x1, y1, _, _ = h[-1]
        # 取時間窗內離現在位置最遠的那一點當起點
        start = max(h, key=lambda e: abs(x1 - e[1]))
        dx, dy = x1 - start[1], y1 - start[2]
        palm = sorted(e[4] for e in h)[len(h) // 2]
        need = min(max(palm * config.SWIPE_MIN_PALMS, config.SWIPE_MIN_DX), config.SWIPE_MAX_DX) / self.swipe_scale
        if abs(dx) < need or abs(dy) > abs(dx) * config.SWIPE_MAX_DY_RATIO:
            return False
        direction = 1 if dx > 0 else -1
        if direction != self.last_swipe_dir and now - self.last_swipe < config.SWIPE_COOLDOWN:
            return False  # 剛揮完，手收回來的反方向動作不算
        self.last_swipe_dir = direction
        # 畫面已鏡像：dx > 0 = 使用者的手往自己右邊揮
        to_right = (dx > 0) != self.swap_swipe
        self.last_swipe = now
        self.last_action.pop(PREV, None)
        self.last_action.pop(NEXT, None)
        self.turn_page(PREV if to_right else NEXT)
        self.history.clear()
        self.hold_start = None
        return True
