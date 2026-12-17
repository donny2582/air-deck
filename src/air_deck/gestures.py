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
