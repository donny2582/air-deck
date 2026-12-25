"""預覽視窗：畫手部骨架、狀態文字、版本切換按鈕。OpenCV 字型不支援中文，畫面上只用英文。"""

from __future__ import annotations

import time

import cv2

from air_deck import config
from air_deck.apps import PROFILES
from air_deck.controller import Controller
from air_deck.hand_lock import HandLock
from air_deck.mouse_mode import INDEX_TIP

WINDOW_TITLE = "Air Deck"
QUIT = "quit"    # button_at() 點到結束按鈕時的回傳值
MOUSE = "mouse"  # button_at() 點到滑鼠模式按鈕時的回傳值
RESET = "reset"  # button_at() 點到恢復預設按鈕時的回傳值
AREA_DOWN, AREA_UP, PINCH_DOWN, PINCH_UP = "area-", "area+", "pinch-", "pinch+"  # 調整按鈕
ADJUST_W = 35
BUTTON_W, BUTTON_H, BUTTON_GAP, BUTTON_MARGIN = 76, 34, 6, 10

# 21 個關節的連線，用來在預覽畫面畫骨架
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]

GREEN, ORANGE, RED, BLUE, WHITE = (0, 255, 0), (0, 165, 255), (0, 0, 255), (255, 120, 0), (255, 255, 255)
FONT = cv2.FONT_HERSHEY_SIMPLEX


def button_rects(w: int) -> list[tuple[str, tuple[int, int, int, int]]]:
    """預覽畫面右上角的版本切換按鈕 [(app id, (x1, y1, x2, y2))]，順序同 PROFILES。"""
    ids = list(PROFILES)
    x1 = w - BUTTON_MARGIN - len(ids) * BUTTON_W - (len(ids) - 1) * BUTTON_GAP
    rects = []
    for app in ids:
        rects.append((app, (x1, BUTTON_MARGIN, x1 + BUTTON_W, BUTTON_MARGIN + BUTTON_H)))
        x1 += BUTTON_W + BUTTON_GAP
    return rects


def quit_rect(w: int) -> tuple[int, int, int, int]:
    """結束按鈕：版本按鈕下面一排，靠右。"""
    y1 = BUTTON_MARGIN + BUTTON_H + BUTTON_GAP
    return (w - BUTTON_MARGIN - BUTTON_W, y1, w - BUTTON_MARGIN, y1 + BUTTON_H)


def mouse_rect(w: int) -> tuple[int, int, int, int]:
    """滑鼠模式按鈕：結束按鈕左邊。"""
    x1, y1, _, y2 = quit_rect(w)
    return (x1 - BUTTON_GAP - BUTTON_W, y1, x1 - BUTTON_GAP, y2)


def reset_rect(w: int) -> tuple[int, int, int, int]:
    """恢復預設按鈕：滑鼠模式按鈕左邊。"""
    x1, y1, _, y2 = mouse_rect(w)
    return (x1 - BUTTON_GAP - BUTTON_W, y1, x1 - BUTTON_GAP, y2)


def adjust_rects(w: int) -> list[tuple[str, tuple[int, int, int, int]]]:
    """調整用的 - / + 按鈕：第一排紅框大小、第二排捏合鬆緊，在結束按鈕下面靠右。

    點按鈕不需要預覽視窗有焦點；鍵盤按鍵則要先點一下預覽視窗才收得到。
    """
    rects = []
    y1 = quit_rect(w)[3] + BUTTON_GAP
    for minus, plus in ((AREA_DOWN, AREA_UP), (PINCH_DOWN, PINCH_UP)):
        x2 = w - BUTTON_MARGIN
        rects.append((plus, (x2 - ADJUST_W, y1, x2, y1 + BUTTON_H)))
        x2 -= ADJUST_W + BUTTON_GAP
        rects.append((minus, (x2 - ADJUST_W, y1, x2, y1 + BUTTON_H)))
        y1 += BUTTON_H + BUTTON_GAP
    return rects


def button_at(x: int, y: int, w: int) -> str | None:
    """滑鼠點在哪個按鈕上：版本按鈕回傳 app id，另外有 MOUSE、QUIT，都沒有回傳 None。"""
    for name, (x1, y1, x2, y2) in [*button_rects(w), (MOUSE, mouse_rect(w)), (QUIT, quit_rect(w)),
                                   (RESET, reset_rect(w)),
                                   *adjust_rects(w)]:
        if x1 <= x <= x2 and y1 <= y <= y2:
            return name
    return None


def _draw_button(frame, rect, label: str, fill) -> None:
    x1, y1, x2, y2 = rect
    cv2.rectangle(frame, (x1, y1), (x2, y2), fill, -1)
    cv2.rectangle(frame, (x1, y1), (x2, y2), WHITE, 1)
    (tw, th), _ = cv2.getTextSize(label, FONT, 0.6, 2)
    cv2.putText(frame, label, (x1 + (x2 - x1 - tw) // 2, y1 + (y2 - y1 + th) // 2), FONT, 0.6, WHITE, 2)


def draw_buttons(frame, current_app: str, mouse_on: bool = False) -> None:
    w = frame.shape[1]
    for app, rect in button_rects(w):
        _draw_button(frame, rect, PROFILES[app].button, (0, 160, 0) if app == current_app else (60, 60, 60))
    _draw_button(frame, mouse_rect(w), "Mouse", (200, 120, 0) if mouse_on else (60, 60, 60))
    _draw_button(frame, reset_rect(w), "Reset", (60, 60, 60))
    _draw_button(frame, quit_rect(w), "Quit", (0, 0, 180))
    for name, rect in adjust_rects(w):
        _draw_button(frame, rect, name[-1], (60, 60, 60))
        if name.endswith("-"):  # 標籤寫在 - 按鈕左邊
            label = "Area" if name == AREA_DOWN else "Pinch"
            (tw, th), _ = cv2.getTextSize(label, FONT, 0.55, 2)
            cv2.putText(frame, label, (rect[0] - tw - 8, (rect[1] + rect[3] + th) // 2), FONT, 0.55, GREEN, 2)


def draw_hand(frame, lm, color) -> None:
    h, w = frame.shape[:2]
    pts = [(int(p.x * w), int(p.y * h)) for p in lm]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], color, 2)
    for p in pts:
        cv2.circle(frame, p, 3, WHITE, -1)


def draw_pinch(frame, lm, finger: int) -> None:
    """捏著時在指尖畫圓點：食指（左鍵）藍色、中指（右鍵 / 捲動）橘色，看得出有沒有捏到。"""
    h, w = frame.shape[:2]
    center = (int((lm[4].x + lm[finger].x) / 2 * w), int((lm[4].y + lm[finger].y) / 2 * h))
    cv2.circle(frame, center, 14, BLUE if finger == INDEX_TIP else ORANGE, -1)
    cv2.circle(frame, center, 14, WHITE, 2)


def draw(frame, hands, active: int | None, lock: HandLock, ctrl: Controller, fps: float) -> None:
    h, w = frame.shape[:2]
    now = time.time()
    draw_buttons(frame, ctrl.app, ctrl.mouse_mode)
    for i, lm in enumerate(hands):
        draw_hand(frame, lm, (0, 200, 255) if i == active else (130, 130, 130))
        if i == active and ctrl.mouse_mode and ctrl.mouse.finger is not None:
            draw_pinch(frame, lm, ctrl.mouse.finger)

    # 右下：鎖定狀態與比 OK 進度
    lock_text = "lock disabled" if not lock.enabled else "LOCKED" if lock.locked else "make OK sign to lock"
    cv2.putText(frame, lock_text, (w - 260, h - 15), FONT, 0.6,
                GREEN if lock.locked or not lock.enabled else ORANGE, 2)
    p = lock.ok_progress(now)
    if p > 0:
        cv2.rectangle(frame, (w - 260, h - 45), (w - 260 + int(200 * p), h - 35), (255, 0, 255), -1)

    # 滑鼠模式開了但沒有手可以控制：用大字說明原因，不然看起來像沒反應
    if ctrl.mouse_mode and active is None:
        hint = "Make OK sign to start" if lock.enabled and not lock.locked else "Show your hand"
        (tw, _), _ = cv2.getTextSize(hint, FONT, 1.0, 2)
        cv2.rectangle(frame, ((w - tw) // 2 - 12, h // 2 + 70), ((w + tw) // 2 + 12, h // 2 + 118), (0, 0, 0), -1)
        cv2.putText(frame, hint, ((w - tw) // 2, h // 2 + 104), FONT, 1.0, ORANGE, 2)

    # 雷射筆 / 滑鼠模式：手在紅框內移動就能涵蓋整個螢幕
    if ctrl.pointer_on or ctrl.mouse_mode:
        x1, y1, x2, y2 = ctrl.cursor.box()
        cv2.rectangle(frame, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), RED, 2)

    # 左上：狀態文字
    start_keys = "+".join(ctrl.profile.start).upper()
    if ctrl.mouse_mode:
        mode = f"MOUSE ({ctrl.mouse.state})"
    elif ctrl.presenting:
        mode = "SLIDESHOW"
    else:
        mode = f"EDIT (thumbs up = {start_keys})"
    status = [
        f"Gesture: {ctrl.stable}",
        f"Mode: {mode}",
        "index=L/drag  middle=R/scroll  V=hold" if ctrl.mouse_mode
        else f"Pointer: {'ON' if ctrl.pointer_on else 'off'}",
        f"FPS: {fps:.0f}" + (f"   Area x{ctrl.cursor.scale:.1f} (-/+)" if ctrl.pointer_on or ctrl.mouse_mode else ""),
    ]
    if ctrl.mouse_mode:
        status.append(f"Pinch {ctrl.mouse.pinch_on:.2f} ([ tighter  ] looser)")
    if ctrl.paused:
        status.append("PAUSED (space)")
    for i, text in enumerate(status):
        cv2.putText(frame, text, (10, 25 + i * 24), FONT, 0.65, GREEN, 2)

    # 左下：停住進度
    ratio = ctrl.hold_progress(now)
    if ratio > 0:
        cv2.rectangle(frame, (10, h - 20), (10 + int(200 * ratio), h - 10), (0, 255, 255), -1)
    # 中文訊息印在終端機，畫面上只提示有觸發
    if now - max(ctrl.message_t, ctrl.mouse.last_action_t) < 1.0:
        cv2.putText(frame, "ACTION!", (w - 150, 200), FONT, 0.9, RED, 2)
