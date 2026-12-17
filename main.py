"""Air Deck：用 Webcam 手勢控制 PowerPoint 投影片。

先比 OK 👌 停住約 1 秒，鎖定要控制的手（之後只跟著這隻手；換手也是比 OK）。

手勢對照：
  食指朝上停住 -> 上一頁 (←)
  食指朝下停住 -> 下一頁 (→)
  手掌向右揮  -> 上一頁 (←)          （備用；可用 --swap-swipe 對調）
  手掌向左揮  -> 下一頁 (→)
  比讚停住     -> 開始放映 (F5)
  握拳停住     -> 結束放映 (Esc)
  食指+中指併攏 -> 開啟雷射筆 (Ctrl+L)，之後指尖移動 = 滑鼠移動
  比 YA（兩指張開）-> 關閉雷射筆 (Ctrl+A，回到一般游標)

為避免衝突，會偵測 PowerPoint 是否正在放映：
  未放映時只認「比讚停住 -> F5」；放映中才認換頁、握拳、雷射筆。

預覽視窗中按 q / Esc 離開，空白鍵 暫停/恢復手勢，s 手動切換「放映中/編輯」模式。
"""

from __future__ import annotations

import argparse
import ctypes
import math
import sys
import time
import urllib.request
from collections import deque
from pathlib import Path

import cv2
import mediapipe as mp
import pyautogui
from mediapipe.tasks.python import BaseOptions, vision
from pynput.mouse import Controller as MouseController

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_PATH = Path(__file__).with_name("models") / "hand_landmarker.task"

# 21 個關節的連線，用來在預覽畫面畫骨架
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]

# ---- 可調參數 ---------------------------------------------------------------
STABLE_FRAMES = 5          # 靜態手勢需連續幾幀一致才算數
HOLD_SECONDS = 0.8         # 張開/握拳 需維持多久才觸發
HOLD_MAX_MOVE = 0.06       # 「停住」時手掌允許的移動範圍（畫面比例）
ACTION_COOLDOWN = 1.2      # 同類動作的冷卻時間（秒）
SWIPE_WINDOW = 0.5         # 揮手判定的時間窗（秒）
SWIPE_MIN_PALMS = 0.9      # 揮手最少水平位移 = 幾個手掌長（手離鏡頭遠近都適用）
SWIPE_MIN_DX = 0.07        # 揮手位移下限（畫面寬度比例），避免手抖誤觸
SWIPE_MAX_DX = 0.15        # 揮手位移上限：手很靠近鏡頭時也不用揮太大
SWIPE_MAX_DY_RATIO = 0.8   # 垂直位移 / 水平位移 的上限
SWIPE_OPEN_RATIO = 0.6     # 時間窗內至少多少比例的幀是「四指張開」（容忍動態模糊）
SWIPE_SAME_DIR_COOLDOWN = 0.5  # 同方向連續揮的間隔（可連續翻頁）
SWIPE_COOLDOWN = 1.2       # 反方向的冷卻，避免手收回來被當成反方向
POINT_HOLD_SECONDS = 0.5   # 食指朝上/朝下 停住多久換頁
POINT_VERTICAL_RATIO = 1.2 # 食指要夠「直」：垂直分量 / 水平分量
POINT_MIN_LEN = 0.5        # 食指根部到指尖的垂直長度 / 手掌大小
THUMB_UP_MIN = 0.5        # 比讚：拇指尖高於食指根部的距離 / 手掌大小
TWO_TOGETHER_MAX = 0.28   # 食指中指指尖距離 / 手掌大小 < 此值 = 併攏
TWO_SPREAD_MIN = 0.45      # 食指中指指尖距離 / 手掌大小 > 此值 = YA
OK_TOUCH_MAX = 0.35        # 比 OK：拇指尖與食指尖距離 / 手掌大小 < 此值
LOCK_HOLD_SECONDS = 0.8    # 比 OK 要維持多久才鎖定
LOCK_MAX_JUMP = 0.22       # 幀與幀之間同一隻手最多移動多少（畫面比例）
LOCK_REACQUIRE_DIST = 0.30 # 短暫消失後，在多遠內重新出現仍算同一隻手
LOCK_LABEL_PENALTY = 0.20  # 左右手判斷不同時加的距離懲罰
LOCK_LOST_TIMEOUT = 3.0    # 鎖定的手消失超過幾秒就解除鎖定
POINTER_MARGIN = 0.18     # 畫面邊緣保留，讓手不用伸到最邊邊就能到螢幕角落
POINTER_SMOOTH = 0.35      # 游標平滑係數（越小越穩但越慢）
# ---------------------------------------------------------------------------


def ensure_model() -> Path:
    if not MODEL_PATH.exists():
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        print(f"下載手部模型到 {MODEL_PATH} ...")
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    return MODEL_PATH


SLIDESHOW_WINDOW_CLASSES = ("screenClass",)  # PowerPoint 放映視窗的 class 名稱


def powerpoint_presenting() -> bool | None:
    """偵測 PowerPoint 是否在放映。非 Windows 回傳 None。"""
    if sys.platform != "win32":
        return None
    return any(ctypes.windll.user32.FindWindowW(c, None) for c in SLIDESHOW_WINDOW_CLASSES)


def dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def finger_states(lm) -> dict[str, bool]:
    """回傳每根手指是否伸直。以「指尖離手腕比 PIP 關節遠」判斷，不受手掌旋轉影響。"""
    wrist = lm[0]

    def extended(tip, pip):
        return dist(lm[tip], wrist) > dist(lm[pip], wrist) * 1.15

    # 拇指：指尖離小指根部(17)要比 IP 關節(3)遠
    thumb = dist(lm[4], lm[17]) > dist(lm[3], lm[17]) * 1.1
    return {
        "thumb": thumb,
        "index": extended(8, 6),
        "middle": extended(12, 10),
        "ring": extended(16, 14),
        "pinky": extended(20, 18),
    }


def classify(lm) -> str:
    f = finger_states(lm)
    palm = dist(lm[0], lm[9]) or 1e-6
    four = [f["index"], f["middle"], f["ring"], f["pinky"]]

    if all(four) and f["thumb"]:
        return "OPEN"
    if not any(four):
        # 比讚：四指握起、拇指伸直且指尖明顯高於食指根部（拇指朝上）
        thumb_up = (lm[5].y - lm[4].y) / palm > THUMB_UP_MIN and lm[4].y < lm[3].y < lm[2].y
        if f["thumb"] and thumb_up:
            return "THUMBS_UP"
        return "FIST"
    if f["index"] and not f["middle"] and not f["ring"] and not f["pinky"]:
        # 只伸食指：看食指根部 -> 指尖的方向
        vx, vy = lm[8].x - lm[5].x, lm[8].y - lm[5].y
        if abs(vy) > abs(vx) * POINT_VERTICAL_RATIO and abs(vy) / palm > POINT_MIN_LEN:
            return "INDEX_UP" if vy < 0 else "INDEX_DOWN"
        return "NONE"
    if f["index"] and f["middle"] and not f["ring"] and not f["pinky"]:
        gap = dist(lm[8], lm[12]) / palm
        if gap < TWO_TOGETHER_MAX:
            return "TWO_TOGETHER"
        if gap > TWO_SPREAD_MIN:
            return "YA"
    return "NONE"


class Controller:
    def __init__(self, swap_swipe: bool, dry_run: bool):
        self.swap_swipe = swap_swipe
        self.dry_run = dry_run
        self.mouse = MouseController()
        self.screen_w, self.screen_h = pyautogui.size()

        self.pointer_on = False
        self.paused = False
        self.last_action: dict[str, float] = {}
        self.last_swipe = 0.0
        self.history: deque[tuple[float, float, float, bool, float]] = deque()  # (t, x, y, 四指張開, 手掌大小)
        self.last_swipe_dir = 0
        self.swipe_scale = 1.0  # 揮手靈敏度倍率（--swipe-sensitivity）
        self.raw_gesture = "NONE"
        self.raw_count = 0
        self.stable = "NONE"
        self.hold_start: float | None = None
        self.hold_gesture: str | None = None
        self.hold_done = False
        self.hold_anchor: tuple[float, float] | None = None
        self.smooth_xy: tuple[float, float] | None = None
        self.message = ""
        self.message_t = 0.0
        self.presenting = False
        self.manual_presenting = False  # 自己記的狀態：比讚後設為 True、握拳後設為 False、也可按 s 切換
        self._last_detected = False
        self._presenting_checked = 0.0

    def refresh_presenting(self, now: float):
        if now - self._presenting_checked < 0.2:
            return
        self._presenting_checked = now
        detected = bool(powerpoint_presenting())
        if self._last_detected and not detected:
            self.manual_presenting = False  # 偵測到放映視窗關掉了
        self._last_detected = detected
        # 偵測或自己記的狀態任一為真就算放映中，偵測失效時（例如 WPS）也能用
        presenting = detected or self.manual_presenting
        if presenting != self.presenting:
            src = "偵測到放映視窗" if detected else "手動/手勢狀態"
            print(f"[{time.strftime('%H:%M:%S')}] 模式 -> {'放映中' if presenting else '編輯'}（{src}）")
        self.presenting = presenting
        if not self.presenting:
            self.pointer_on = False

    # ---- 輸出 ----
    def fire(self, name: str, *keys: str):
        now = time.time()
        if now - self.last_action.get(name, 0) < ACTION_COOLDOWN:
            return False
        self.last_action[name] = now
        self.message, self.message_t = name, now
        print(f"[{time.strftime('%H:%M:%S')}] {name}  ({'+'.join(keys)})")
        if not self.dry_run:
            if len(keys) > 1:
                pyautogui.hotkey(*keys)
            else:
                pyautogui.press(keys[0])
        return True

    def move_pointer(self, x: float, y: float):
        m = POINTER_MARGIN
        nx = min(max((x - m) / (1 - 2 * m), 0.0), 1.0)
        ny = min(max((y - m) / (1 - 2 * m), 0.0), 1.0)
        if self.smooth_xy is None:
            self.smooth_xy = (nx, ny)
        else:
            sx, sy = self.smooth_xy
            self.smooth_xy = (
                sx + (nx - sx) * POINTER_SMOOTH,
                sy + (ny - sy) * POINTER_SMOOTH,
            )
        sx, sy = self.smooth_xy
        if not self.dry_run:
            self.mouse.position = (int(sx * (self.screen_w - 1)), int(sy * (self.screen_h - 1)))

    # ---- 主邏輯 ----
    def update(self, lm, now: float):
        if lm is None:
            self.history.clear()
            self.hold_start, self.hold_gesture, self.hold_done = None, None, False
            self.raw_gesture, self.raw_count, self.stable = "NONE", 0, "NONE"
            return

        g = classify(lm)
        if g == self.raw_gesture:
            self.raw_count += 1
        else:
            self.raw_gesture, self.raw_count = g, 1
        if self.raw_count >= STABLE_FRAMES and self.stable != g:
            self.stable = g
            if g != "NONE":
                mode = "放映中" if self.presenting else "編輯"
                print(f"  手勢 {g}（模式：{mode}）")

        cx, cy = lm[9].x, lm[9].y  # 手掌中心（中指根部）

        self.refresh_presenting(now)
        if self.paused:
            return

        # 依 PowerPoint 狀態決定哪些手勢有效：
        #   未放映：只有「比讚停住 -> F5」
        #   放映中：揮手換頁、握拳結束、雷射筆
        if not self.presenting:
            self.history.clear()
            if self.track_hold(now, cx, cy, "THUMBS_UP", HOLD_SECONDS):
                if self.fire("開始放映", "f5"):
                    self.manual_presenting = True
                self._presenting_checked = 0.0  # 下一幀立刻重新偵測
            return

        # 雷射筆模式：兩指併攏時指尖帶動游標（只剩食指時也跟著動，不換頁）
        if self.pointer_on and g in ("TWO_TOGETHER", "NONE", "INDEX_UP", "INDEX_DOWN"):
            tip_x = (lm[8].x + lm[12].x) / 2
            tip_y = (lm[8].y + lm[12].y) / 2
            self.move_pointer(tip_x, tip_y)

        # 揮手偵測：四指張開就算（不要求拇指），中間偶爾認不出來的模糊幀也保留
        f = finger_states(lm)
        open4 = f["index"] and f["middle"] and f["ring"] and f["pinky"]
        self.history.append((now, cx, cy, open4, dist(lm[0], lm[9])))
        while self.history and now - self.history[0][0] > SWIPE_WINDOW:
            self.history.popleft()
        if self.detect_swipe(now):
            return

        s = self.stable
        if self.track_hold(now, cx, cy, "FIST", HOLD_SECONDS):
            if self.pointer_on:
                self.set_pointer(False)
            if self.fire("結束放映", "esc"):
                self.manual_presenting = False
            self._presenting_checked = 0.0
        elif not self.pointer_on:
            # 食指朝上 = 上一頁、朝下 = 下一頁；每比一次只翻一頁
            if self.track_hold(now, cx, cy, "INDEX_UP", POINT_HOLD_SECONDS):
                self.last_action.pop("上一頁", None)
                self.fire("上一頁", "left")
            elif self.track_hold(now, cx, cy, "INDEX_DOWN", POINT_HOLD_SECONDS):
                self.last_action.pop("下一頁", None)
                self.fire("下一頁", "right")

        if s == "TWO_TOGETHER" and not self.pointer_on:
            self.set_pointer(True)
        elif s == "YA" and self.pointer_on:
            self.set_pointer(False)

    def track_hold(self, now: float, cx: float, cy: float, gesture: str, seconds: float) -> bool:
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
        if math.hypot(cx - self.hold_anchor[0], cy - self.hold_anchor[1]) > HOLD_MAX_MOVE:
            self.hold_start, self.hold_anchor = now, (cx, cy)  # 有在動，重新計時
            return False
        if now - self.hold_start >= seconds and now - self.last_swipe > SWIPE_COOLDOWN:
            self.hold_done = True
            return True
        return False

    def hold_progress(self, now: float) -> float:
        if self.hold_start is None or self.hold_done or self.hold_gesture is None:
            return 0.0
        seconds = POINT_HOLD_SECONDS if self.hold_gesture.startswith("INDEX") else HOLD_SECONDS
        return min((now - self.hold_start) / seconds, 1.0)

    def set_pointer(self, on: bool):
        if on:
            self.last_action.pop("關閉雷射筆", None)
            if self.fire("開啟雷射筆", "ctrl", "l"):
                self.pointer_on = True
                self.smooth_xy = None
        else:
            self.last_action.pop("開啟雷射筆", None)
            if self.fire("關閉雷射筆", "ctrl", "a"):
                self.pointer_on = False

    def detect_swipe(self, now: float) -> bool:
        h = self.history
        if len(h) < 3 or now - self.last_swipe < SWIPE_SAME_DIR_COOLDOWN:
            return False
        if sum(e[3] for e in h) < len(h) * SWIPE_OPEN_RATIO or not h[-1][3] and not h[-2][3]:
            return False
        _, x1, y1, _, _ = h[-1]
        # 取時間窗內離現在位置最遠的那一點當起點
        start = max(h, key=lambda e: abs(x1 - e[1]))
        dx, dy = x1 - start[1], y1 - start[2]
        palm = sorted(e[4] for e in h)[len(h) // 2]
        need = min(max(palm * SWIPE_MIN_PALMS, SWIPE_MIN_DX), SWIPE_MAX_DX) / self.swipe_scale
        if abs(dx) < need or abs(dy) > abs(dx) * SWIPE_MAX_DY_RATIO:
            return False
        direction = 1 if dx > 0 else -1
        if direction != self.last_swipe_dir and now - self.last_swipe < SWIPE_COOLDOWN:
            return False  # 剛揮完，手收回來的反方向動作不算
        self.last_swipe_dir = direction
        # 畫面已鏡像：dx > 0 = 使用者的手往自己右邊揮
        to_right = dx > 0
        if self.swap_swipe:
            to_right = not to_right
        self.last_swipe = now
        self.last_action.pop("上一頁", None)
        self.last_action.pop("下一頁", None)
        if to_right:
            self.fire("上一頁", "left")
        else:
            self.fire("下一頁", "right")
        self.history.clear()
        self.hold_start = None
        return True


def is_ok_sign(lm) -> bool:
    """👌：拇指尖碰食指尖，中指、無名指、小指伸直。"""
    f = finger_states(lm)
    palm = dist(lm[0], lm[9]) or 1e-6
    return dist(lm[4], lm[8]) / palm < OK_TOUCH_MAX and f["middle"] and f["ring"] and f["pinky"]


class HandLock:
    """比 OK 停住鎖定一隻手，之後每幀用位置（和左右手）追蹤同一隻手。"""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.locked = False
        self.pos: tuple[float, float] | None = None
        self.label: str | None = None
        self.last_seen = 0.0
        self.ok_start: float | None = None
        self.ok_pos: tuple[float, float] | None = None
        self.just_switched = False  # 這一幀剛鎖定 / 換手

    @staticmethod
    def center(lm) -> tuple[float, float]:
        return lm[9].x, lm[9].y

    def ok_progress(self, now: float) -> float:
        return 0.0 if self.ok_start is None else min((now - self.ok_start) / LOCK_HOLD_SECONDS, 1.0)

    def update(self, hands: list, labels: list[str | None], now: float) -> int | None:
        """回傳要拿來控制的那隻手的 index；沒鎖定或找不到就回傳 None。"""
        self.just_switched = False
        if not self.enabled:
            return 0 if hands else None

        # 1) 任何一隻手比 OK 停住 -> 鎖定（或換成）那隻手
        ok_idx = None
        for i, lm in enumerate(hands):
            if is_ok_sign(lm):
                c = self.center(lm)
                # 同時有多隻手比 OK 時，延續上一幀那隻
                if ok_idx is None or (
                    self.ok_pos is not None
                    and math.dist(c, self.ok_pos) < math.dist(self.center(hands[ok_idx]), self.ok_pos)
                ):
                    ok_idx = i
        if ok_idx is not None:
            c = self.center(hands[ok_idx])
            if self.ok_start is None or self.ok_pos is None or math.dist(c, self.ok_pos) > LOCK_MAX_JUMP:
                self.ok_start = now
            self.ok_pos = c
            if now - self.ok_start >= LOCK_HOLD_SECONDS:
                changed = not self.locked or self.pos is None or math.dist(c, self.pos) > LOCK_MAX_JUMP
                self.locked, self.pos, self.label, self.last_seen = True, c, labels[ok_idx], now
                self.ok_start = None
                self.just_switched = changed
                if changed:
                    print(f"[{time.strftime('%H:%M:%S')}] 已鎖定手（{self.label or '?'}）")
                return ok_idx
        else:
            self.ok_start = self.ok_pos = None

        if not self.locked:
            return None

        # 2) 已鎖定：找離上次位置最近的手，左右手不同就加懲罰
        best, best_d = None, float("inf")
        for i, lm in enumerate(hands):
            d = math.dist(self.center(lm), self.pos)
            if self.label and labels[i] and labels[i] != self.label:
                d += LOCK_LABEL_PENALTY
            if d < best_d:
                best, best_d = i, d
        lost_for = now - self.last_seen
        max_d = LOCK_MAX_JUMP if lost_for < 0.3 else LOCK_REACQUIRE_DIST
        if best is not None and best_d <= max_d:
            self.pos, self.last_seen = self.center(hands[best]), now
            return best

        if lost_for > LOCK_LOST_TIMEOUT:
            self.locked = False
            print(f"[{time.strftime('%H:%M:%S')}] 鎖定的手消失太久，已解除鎖定，請重新比 OK")
        return None


def draw_hand(frame, lm, color):
    h, w = frame.shape[:2]
    pts = [(int(p.x * w), int(p.y * h)) for p in lm]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], color, 2)
    for p in pts:
        cv2.circle(frame, p, 3, (255, 255, 255), -1)


def draw(frame, hands, active, lock: HandLock, ctrl: Controller, fps: float):
    h, w = frame.shape[:2]
    for i, lm in enumerate(hands):
        draw_hand(frame, lm, (0, 200, 255) if i == active else (130, 130, 130))
    lock_text = "LOCKED" if lock.locked else "make OK sign to lock"
    if not lock.enabled:
        lock_text = "lock disabled"
    cv2.putText(frame, lock_text, (w - 260, h - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (0, 255, 0) if lock.locked or not lock.enabled else (0, 165, 255), 2)
    p = lock.ok_progress(time.time())
    if p > 0:
        cv2.rectangle(frame, (w - 260, h - 45), (w - 260 + int(200 * p), h - 35), (255, 0, 255), -1)
    if ctrl.pointer_on:
        m = POINTER_MARGIN
        cv2.rectangle(frame, (int(m * w), int(m * h)), (int((1 - m) * w), int((1 - m) * h)), (0, 0, 255), 1)

    status = [
        f"Gesture: {ctrl.stable}",
        f"Mode: {'SLIDESHOW' if ctrl.presenting else 'EDIT (thumbs up = F5)'}",
        f"Pointer: {'ON' if ctrl.pointer_on else 'off'}",
        f"FPS: {fps:.0f}",
    ]
    if ctrl.paused:
        status.append("PAUSED (space)")
    for i, text in enumerate(status):
        cv2.putText(frame, text, (10, 25 + i * 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 0), 2)
    ratio = ctrl.hold_progress(time.time())
    if ratio > 0:
        cv2.rectangle(frame, (10, h - 20), (10 + int(200 * ratio), h - 10), (0, 255, 255), -1)
    if time.time() - ctrl.message_t < 1.0:
        # OpenCV 字型不支援中文，畫面上顯示英文代號；中文訊息會印在終端機
        cv2.putText(frame, "ACTION!", (w - 150, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)


def main():
    parser = argparse.ArgumentParser(description="用手勢控制 PowerPoint")
    parser.add_argument("--camera", type=int, default=0, help="Webcam 編號（預設 0）")
    parser.add_argument("--swap-swipe", action="store_true", help="對調左右揮手的方向")
    parser.add_argument("--dry-run", action="store_true", help="只辨識不送出按鍵（測試用）")
    parser.add_argument("--no-preview", action="store_true", help="不顯示預覽視窗")
    parser.add_argument("--swipe-sensitivity", type=float, default=1.0,
                        help="揮手靈敏度倍率，越大越容易觸發（例如 1.5）")
    parser.add_argument("--no-lock", action="store_true", help="不需要比 OK 鎖定，直接用畫面中的第一隻手")
    parser.add_argument("--max-hands", type=int, default=2, help="同時偵測幾隻手（預設 2）")
    args = parser.parse_args()

    if sys.platform == "win32":
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # 讓游標座標對應實際解析度
        except Exception:
            pass
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0

    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(ensure_model())),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1 if args.no_lock else max(args.max_hands, 1),
        min_hand_detection_confidence=0.6,
        min_hand_presence_confidence=0.6,
        min_tracking_confidence=0.5,
    )

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not cap.isOpened():
        sys.exit(f"無法開啟攝影機 {args.camera}")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    ctrl = Controller(swap_swipe=args.swap_swipe, dry_run=args.dry_run)
    ctrl.swipe_scale = max(args.swipe_sensitivity, 0.1)
    lock = HandLock(enabled=not args.no_lock)
    if lock.enabled:
        print("請先對鏡頭比 OK 👌 約 1 秒，鎖定要用來控制的手。之後換手也是比 OK。")
    print("Air Deck 啟動。請點一下 PowerPoint 視窗讓它取得焦點。")
    print("預覽視窗：q/Esc 離開，空白鍵 暫停/恢復，s 切換放映/編輯模式。" if not args.no_preview else "按 Ctrl+C 離開。")

    start = time.monotonic()
    last_ts = -1
    fps, prev = 0.0, time.time()
    win = "Air Deck"
    topmost_set = False
    last_hint = 0.0
    try:
        with vision.HandLandmarker.create_from_options(options) as landmarker:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                frame = cv2.flip(frame, 1)  # 鏡像，讓畫面像照鏡子
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                ts = int((time.monotonic() - start) * 1000)
                if ts <= last_ts:
                    ts = last_ts + 1
                last_ts = ts
                result = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
                hands = result.hand_landmarks or []
                labels = [h[0].category_name if h else None for h in (result.handedness or [])]
                labels += [None] * (len(hands) - len(labels))

                now = time.time()
                active = lock.update(hands, labels, now)
                if hands and lock.enabled and not lock.locked and now - last_hint > 5:
                    print("看到手了，但還沒鎖定：請比 OK 👌 停住約 1 秒")
                    last_hint = now
                if lock.just_switched:
                    ctrl.update(None, now)  # 換手時清掉上一隻手的手勢狀態
                ctrl.update(hands[active] if active is not None else None, now)
                fps = 0.9 * fps + 0.1 * (1 / max(now - prev, 1e-6))
                prev = now

                if not args.no_preview:
                    draw(frame, hands, active, lock, ctrl, fps)
                    cv2.imshow(win, frame)
                    if not topmost_set:
                        # 讓預覽視窗浮在全螢幕放映上面，放映時也看得到狀態
                        cv2.setWindowProperty(win, cv2.WND_PROP_TOPMOST, 1)
                        topmost_set = True
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        break
                    if key == ord("s"):
                        ctrl.manual_presenting = not ctrl.presenting
                        ctrl._presenting_checked = 0.0
                    if key == ord(" "):
                        ctrl.paused = not ctrl.paused
                        print("暫停" if ctrl.paused else "恢復")
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
