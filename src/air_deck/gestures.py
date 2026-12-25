"""從 MediaPipe 的 21 個手部關節判斷手勢。只做計算，方便單獨測試。

關節編號：0 手腕；1-4 拇指；5-8 食指；9-12 中指；13-16 無名指；17-20 小指
（每根手指依序是 根部 / PIP / DIP / 指尖）。座標是畫面比例 0~1，y 往下增加。
"""

from __future__ import annotations

import math
from enum import StrEnum

from air_deck import config


class Gesture(StrEnum):
    NONE = "NONE"
    OPEN = "OPEN"
    FIST = "FIST"
    THUMBS_UP = "THUMBS_UP"
    INDEX_UP = "INDEX_UP"
    INDEX_DOWN = "INDEX_DOWN"
    TWO_TOGETHER = "TWO_TOGETHER"  # 食指 + 中指併攏：開雷射筆
    YA = "YA"                      # 食指 + 中指張開：關雷射筆


def dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def palm_size(lm) -> float:
    """手腕到中指根部的距離，當作「一個手掌」的長度。"""
    return dist(lm[0], lm[9]) or 1e-6


def palm_center(lm) -> tuple[float, float]:
    """手掌中心（中指根部）。"""
    return lm[9].x, lm[9].y


def finger_states(lm) -> dict[str, bool]:
    """回傳每根手指是否伸直。以「指尖離手腕比 PIP 關節遠」判斷，不受手掌旋轉影響。"""
    wrist = lm[0]

    def extended(tip: int, pip: int) -> bool:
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


def four_fingers_open(lm) -> bool:
    """四指（不含拇指）都伸直；揮手用。"""
    f = finger_states(lm)
    return f["index"] and f["middle"] and f["ring"] and f["pinky"]


def classify(lm) -> Gesture:
    f = finger_states(lm)
    palm = palm_size(lm)
    four = [f["index"], f["middle"], f["ring"], f["pinky"]]

    if all(four) and f["thumb"]:
        return Gesture.OPEN
    if not any(four):
        # 比讚：四指握起、拇指伸直且指尖明顯高於食指根部（拇指朝上）
        thumb_up = (lm[5].y - lm[4].y) / palm > config.THUMB_UP_MIN and lm[4].y < lm[3].y < lm[2].y
        if f["thumb"] and thumb_up:
            return Gesture.THUMBS_UP
        return Gesture.FIST
    if f["index"] and not f["middle"] and not f["ring"] and not f["pinky"]:
        # 只伸食指：看食指根部 -> 指尖的方向
        vx, vy = lm[8].x - lm[5].x, lm[8].y - lm[5].y
        if abs(vy) > abs(vx) * config.POINT_VERTICAL_RATIO and abs(vy) / palm > config.POINT_MIN_LEN:
            return Gesture.INDEX_UP if vy < 0 else Gesture.INDEX_DOWN
        return Gesture.NONE
    if f["index"] and f["middle"] and not f["ring"] and not f["pinky"]:
        gap = dist(lm[8], lm[12]) / palm
        if gap < config.TWO_TOGETHER_MAX:
            return Gesture.TWO_TOGETHER
        if gap > config.TWO_SPREAD_MIN:
            return Gesture.YA
    return Gesture.NONE


def is_ok_sign(lm) -> bool:
    """👌：拇指尖碰食指尖，中指、無名指、小指伸直。"""
    f = finger_states(lm)
    return dist(lm[4], lm[8]) / palm_size(lm) < config.OK_TOUCH_MAX and f["middle"] and f["ring"] and f["pinky"]


# ---- 滑鼠模式用：校正畫面寬高比的真實比例（單位 = 畫面高度） ----
def real_dist(a, b) -> float:
    return math.hypot((a.x - b.x) * config.CAMERA_ASPECT, a.y - b.y)


def hand_scale(lm) -> float:
    """手掌大小。手掌長與手掌寬（換算成長度）取大的：手往前傾或側轉時只有一個會縮短，結果比較穩。"""
    return max(real_dist(lm[0], lm[9]), real_dist(lm[5], lm[17]) / config.PALM_WIDTH_RATIO, 1e-6)


def knuckles(lm) -> tuple[float, float]:
    """食指到小指四個指根的平均位置，代表「手在哪裡」。"""
    return sum(lm[i].x for i in (5, 9, 13, 17)) / 4, sum(lm[i].y for i in (5, 9, 13, 17)) / 4


def touch_ratio(lm, tip: int) -> float:
    """拇指尖到某個指尖（8 食指、12 中指）的距離 / 手掌大小；越小捏得越緊。"""
    return real_dist(lm[4], lm[tip]) / hand_scale(lm)


def index_apart(lm) -> float:
    """食指尖離拇指尖、中指尖多遠（取近的）/ 手掌大小；捏中指時用來確認食指沒有碰在一起。"""
    return min(real_dist(lm[8], lm[4]), real_dist(lm[8], lm[12])) / hand_scale(lm)


def finger_reach(lm, tip: int) -> float:
    """指尖離手腕的距離 / 指根離手腕的距離：捏合時 > 1；握拳時指尖縮回掌心，< 1。"""
    return real_dist(lm[tip], lm[0]) / max(real_dist(lm[tip - 3], lm[0]), 1e-6)


def is_ya(lm, holding: bool = False) -> bool:
    """✌️ 食指、中指伸直張開，無名指、小指彎著；滑鼠模式停住游標用。

    holding：已經比著 YA 時不再要求兩指張開，手轉動時才不會斷斷續續。
    """
    f = finger_states(lm)
    if not (f["index"] and f["middle"]) or f["ring"] or f["pinky"]:
        return False
    if min(touch_ratio(lm, 8), touch_ratio(lm, 12)) < config.PINCH_OFF:
        return False  # 拇指正靠近指尖 = 要捏了
    return holding or real_dist(lm[8], lm[12]) / hand_scale(lm) > config.YA_SPREAD


def fingers_spread(lm) -> bool:
    """五指用力撐開（離開滑鼠模式用）。放鬆張開的手指幾乎平行，不算。"""
    def angle(base: int, tip: int) -> float:
        return math.atan2((lm[tip].x - lm[base].x) * config.CAMERA_ASPECT, lm[base].y - lm[tip].y)

    fan = abs(math.remainder(angle(5, 8) - angle(17, 20), math.tau))
    return math.degrees(fan) > config.SPREAD_ANGLE and touch_ratio(lm, 8) > config.PINCH_OFF
