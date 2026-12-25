"""滑鼠模式：用手操作滑鼠。開啟時簡報手勢全部停用，兩邊不會同時作用。

手保持放鬆，只有兩種「捏合」，捏著再移動就是第二種功能，中間不用換手形：

              捏一下放開     捏著移動
  拇指 + 食指   左鍵          拖移（左鍵按住）
  拇指 + 中指   右鍵          上下移動 = 捲動

食指捏合就是滑鼠左鍵：捏下去立刻按、放開立刻放，所以點兩下、拖移、選取文字都跟真的滑鼠一樣。
中指捏合要等放開（右鍵）或移動（捲動）才知道是哪一種。

比 YA = 游標停住，像觸控板抬起手指：比著 YA 把手移到舒服的位置，放開後游標從原地接著走。
收回 YA 後 YA_CLICK_LOCK_SECONDS 秒內不能點擊，避免收手的動作被當成捏合。

設計重點
  其他手指：伸直、彎曲都可以，不影響判斷
  捏中指時食指要分開：食指也貼著拇指就當左鍵，避免角度造成誤判
  哪一根手指：捏下去時決定，放開前不會換；食指和中指都很近時多看幾幀，選比較近的
  準備捏的時候游標放慢：食指或中指微微彎向拇指就變慢，方便對準；張開就恢復
  先張開才能捏：握拳、OK 鎖定完還沒鬆手時，不會誤點
  捏的時候游標停住，移動超過 MOVE_START 才開始拖移 / 捲動；放開後也停一下，點兩下才會在同一點
  手短暫沒偵測到（LOST_GRACE 內）：當作還捏著，拖移不會斷
"""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Protocol

from air_deck import config
from air_deck.cursor import Cursor
from air_deck.gestures import finger_reach, hand_scale, index_apart, is_ya, knuckles, touch_ratio

INDEX_TIP, MIDDLE_TIP = 8, 12
APART = 0  # _unsure 每一幀裡，存「食指離其他手指多遠」的欄位


class MouseOutput(Protocol):
    def click(self, button: str = "left") -> None: ...
    def mouse_down(self) -> None: ...
    def mouse_up(self) -> None: ...
    def scroll(self, steps: float) -> None: ...


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}")


class MouseMode:
    def __init__(self, output: MouseOutput, cursor: Cursor, pinch_on: float = config.PINCH_ON,
                 index_apart_min: float = config.INDEX_APART):
        self.output = output
        self.cursor = cursor
        self.pinch_on = self._clamp_pinch(pinch_on)  # 多近算捏到（--pinch、[ / ] 鍵）
        self.index_apart_min = index_apart_min  # 捏中指時食指要離多遠（校正會調整）
        self.last_action_t = 0.0  # 上次點擊 / 拖移的時間（預覽畫面顯示 ACTION!）
        self._reset()

    @staticmethod
    def _clamp_pinch(value: float) -> float:
        return round(min(max(value, config.PINCH_ON_MIN), config.PINCH_ON_MAX), 2)

    def change_pinch(self, step: int) -> None:
        """預覽視窗的 [ / ] 鍵：-1 要捏得更緊才算（避免誤點），+1 比較鬆（比較容易點到）。"""
        self.pinch_on = self._clamp_pinch(self.pinch_on + step * config.PINCH_ON_STEP)
        log(f"捏合鬆緊 {self.pinch_on}（已記住）")

    def _reset(self) -> None:
        self.finger: int | None = None  # 正捏著哪根手指（INDEX_TIP / MIDDLE_TIP）
        self.moved = False              # 捏著之後有移動 = 拖移 / 捲動
        self.armed = {INDEX_TIP: False, MIDDLE_TIP: False}  # 這根手指張開過，可以捏了
        self.anchor = (0.0, 0.0)        # 捏下去（或放開）時手的位置
        self.scale = 1.0                # 捏下去時的手掌大小，移動距離用它當單位
        self.relaxed: dict[int, float] = {}  # 這根手指平常放鬆時離拇指多遠（每個人不同，自動學）
        self.speed = 1.0                # 游標速度倍率；準備捏時 < 1
        self.settle_until = 0.0         # 放開後游標停住到什麼時候
        self.last_seen: float | None = None
        self._unsure: list[dict[int, float]] = []  # 食指、中指都很近、還分不出來的幀
        self._ya_frames = 0
        self._hold_start = 0.0
        self.click_locked_until = 0.0   # YA 剛收回，這個時間之前不能點擊
        self.click_locked = False
        self.holding = False            # 比 YA 中，游標停住
        self._curl: deque[float] = deque(maxlen=5)  # 最近幾幀無名指、小指伸出多少
        self._open_frames = 0           # 連續幾幀看起來放開了
        self._scroll_y = self._scroll_acc = 0.0

    # ---- 狀態（給 Controller 與預覽畫面看） ----
    @property
    def pinching(self) -> bool:
        return self.finger is not None or bool(self._unsure) or self.holding

    @property
    def state(self) -> str:
        """HOLD（YA 停住）/ WAIT（YA 剛收回，還不能點擊）/ MOVE / AIM（準備捏，游標放慢）/ LEFT / DRAG / RIGHT / SCROLL。"""
        if self.holding:
            return "HOLD"
        if self.click_locked:
            return "WAIT"
        if self.finger is None:
            return "AIM" if self.speed < 0.8 else "MOVE"
        if self.finger == INDEX_TIP:
            return "DRAG" if self.moved else "LEFT"
        return "SCROLL" if self.moved else "RIGHT"

    def _action(self, msg: str) -> None:
        self.last_action_t = time.time()
        log(msg)

    def release(self) -> None:
        """離開滑鼠模式、手不見、暫停、結束程式時呼叫：左鍵按著就一定要放開。"""
        if self.finger == INDEX_TIP:
            self.output.mouse_up()
            self._action("放開左鍵")
        self._reset()

    def tolerate_lost(self, now: float) -> bool:
        """這一幀沒偵測到手：剛不見一下下就先維持原狀（回傳 True），拖移才不會斷。"""
        return self.last_seen is not None and now - self.last_seen < config.LOST_GRACE

    # ---- 主邏輯 ----
    def update(self, lm, leaving: bool, now: float) -> None:
        """leaving：五指正撐開準備離開滑鼠模式，游標停住。"""
        dt = now - self.last_seen if self.last_seen is not None else 0.0
        self.last_seen = now
        self._curl.append((finger_reach(lm, 16) + finger_reach(lm, 20)) / 2)
        hand = knuckles(lm)  # 四個指根的平均：捏手指時幾乎不動，也比單一關節穩
        if self.finger is not None:
            if self._is_released(lm):
                self._on_release(hand, now)
            else:
                self._on_hold(hand, now)
            return

        self._ya_frames = self._ya_frames + 1 if is_ya(lm, self.holding) else 0
        if self._ya_frames >= config.YA_FRAMES:
            if not self.holding:
                self._hold_start = now
                self.cursor.rewind(now)  # 抵消換手形帶來的偏移
                self.cursor.relative = True
                self.holding, self._unsure = True, []
                log("YA：游標停住")
            return
        if self.holding:  # 剛放開 YA：先停一下，換手形的動作不要帶走游標
            self.holding = False
            self.anchor, self.scale = hand, hand_scale(lm)
            self.settle_until = now + config.SETTLE_SECONDS
            if now - self._hold_start >= config.YA_MIN_HOLD:
                self.click_locked_until = now + config.YA_CLICK_LOCK_SECONDS
        self._update_speed(lm, dt)
        self.click_locked = now < self.click_locked_until
        if self.click_locked:
            # 鎖住時一直當作「還沒張開」：時間到了手指還捏著也不會點，要張開再捏
            self.armed = dict.fromkeys(self.armed, False)
            self._unsure = []
            finger = None
        else:
            finger = self._pick_finger(lm)
        if finger is not None:
            self._on_press(finger, lm, hand, now)
        elif self._unsure or leaving:
            self.cursor.hold()  # 還分不出哪根手指，或五指撐開準備離開：游標先停住
        elif now < self.settle_until and self._distance(hand) < config.MOVE_START:
            self.cursor.hold()  # 剛放開：手指張開的晃動不要帶走游標
        else:
            self.settle_until = 0.0
            self.cursor.move(*hand, now, self.speed)

    def _distance(self, hand: tuple[float, float]) -> float:
        """手離 anchor 多遠，單位是手掌大小（離鏡頭遠近都一樣）。"""
        return math.hypot((hand[0] - self.anchor[0]) * config.CAMERA_ASPECT, hand[1] - self.anchor[1]) / self.scale

    def _update_speed(self, lm, dt: float) -> None:
        """食指或中指比平常更靠近拇指 = 準備捏：越近游標越慢。"""
        progress = 0.0
        for tip in self.armed:
            if finger_reach(lm, tip) < config.PINCH_REACH_ON:
                self.relaxed.pop(tip, None)  # 整根握起來不是準備捏，伸出來後重新學
                continue
            r = touch_ratio(lm, tip)
            base = self.relaxed.get(tip, r)
            # 張開時馬上跟上；靠近時慢慢適應，瞄準途中才不會自己變快
            seconds = 0.15 if r > base else config.AIM_ADAPT_SECONDS
            self.relaxed[tip] = base = base + (r - base) * (1 - math.exp(-dt / seconds))
            progress = max(progress, (base - r) / max(base - self.pinch_on, 0.1))
        k = min(max((progress - config.AIM_START) / (config.AIM_FULL - config.AIM_START), 0.0), 1.0)
        target = 1 - (1 - config.AIM_SPEED) * k
        self.speed += (target - self.speed) * 0.5  # 分幾幀變化，速度不會忽快忽慢

    def _pick_finger(self, lm) -> int | None:
        """拇指剛捏到哪根手指；沒捏到、或還分不出來就回傳 None。"""
        ratios = {tip: touch_ratio(lm, tip) for tip in self.armed}
        for tip, r in ratios.items():
            if r > (config.PINCH_ARM + self.pinch_on - config.PINCH_ON):
                self.armed[tip] = True
            elif finger_reach(lm, tip) < config.PINCH_REACH_OFF:
                self.armed[tip] = False  # 握拳：要先張開才能捏
        # 握著（指尖縮在掌心）的手指不可能是要捏的那根，不列入比較
        viable = sorted((r, tip) for tip, r in ratios.items()
                        if self.armed[tip] and finger_reach(lm, tip) > config.PINCH_REACH_ON)
        if not viable:
            self._unsure = []
            return None
        # 整隻手正在握起來：食指、中指會經過拇指旁邊，等停下來再判斷
        # 整段縮了夠多，而且最近兩幀還在縮（停下來就馬上判斷，點擊才不會慢）
        recent = list(self._curl)[-3:]
        closing = (max(self._curl) - self._curl[-1] > config.FIST_CLOSING
                   and recent[0] - recent[-1] > config.FIST_CLOSING / 3)
        # 已經在分辨時用比較寬的門檻，不會游標停住了卻沒有捏下去
        nearest, tip = viable[0]
        waiting = bool(self._unsure)
        if nearest >= (self.pinch_on + config.PINCH_ON_STEP * 2 if waiting else self.pinch_on):
            finger = None
            if waiting and not closing:  # 捏得很快，還沒分出來就放開了：補上這一下
                finger = self._confirm(min(self.armed, key=lambda t: min(f[t] for f in self._unsure)))
            self._unsure = []
            return finger
        self._unsure.append({**ratios, APART: index_apart(lm)})
        if closing:
            return None
        if waiting:  # 分辨過程中已經有一根明顯捏得比較緊，就是它（不看當下這一幀，可能正在放開）
            best = {t: min(f[t] for f in self._unsure) for t in self.armed}
            if abs(best[INDEX_TIP] - best[MIDDLE_TIP]) >= config.PINCH_MARGIN / 2:
                return self._confirm(min(best, key=best.get))
        elif len(viable) == 1 or viable[1][0] - nearest >= config.PINCH_MARGIN:
            return self._confirm(tip)
        # 兩根都很近：多看幾幀，選平均比較近的
        if len(self._unsure) < config.PINCH_UNSURE_FRAMES:
            return None
        return self._confirm(min((t for _, t in viable), key=lambda t: sum(f[t] for f in self._unsure)))

    def _confirm(self, finger: int) -> int | None:
        """捏中指要多確認一件事：食指沒有跟拇指、中指碰在一起。

        捏食指時從某些角度看，拇指反而離中指比較近；食指也貼著拇指就是左鍵。
        食指只是貼著中指、離拇指還遠時，兩種都不算，等食指分開。
        看的是中指捏得最緊的那一幀，不受捏下去、放開途中的影響。
        """
        if finger == INDEX_TIP:
            return finger
        frame = min(self._unsure, key=lambda f: f[MIDDLE_TIP])
        if frame[APART] > self.index_apart_min:
            return finger
        return INDEX_TIP if self.armed[INDEX_TIP] and frame[INDEX_TIP] < (config.PINCH_OFF + self.pinch_on - config.PINCH_ON) else None

    def _on_press(self, finger: int, lm, hand: tuple[float, float], now: float) -> None:
        if now >= self.settle_until:  # 連點兩下時游標本來就停著，不用修正
            self.cursor.rewind(now)
        self.finger, self.moved = finger, False
        self.anchor, self.scale = hand, hand_scale(lm)
        self._unsure, self._open_frames = [], 0
        if finger == INDEX_TIP:
            self.output.mouse_down()

    def _on_hold(self, hand: tuple[float, float], now: float) -> None:
        if not self.moved:
            if self._distance(hand) < config.MOVE_START:
                return
            self.moved = True
            self._scroll_y, self._scroll_acc = hand[1], 0.0
            self._action("開始拖移" if self.finger == INDEX_TIP else "開始捲動")
        if self.finger == INDEX_TIP:
            self.cursor.move(*hand, now)
            return
        # 捲動：手往上 = 往上捲。每次送出不到一格，畫面才會平順
        self._scroll_acc += (self._scroll_y - hand[1]) / self.scale / config.SCROLL_PALMS
        self._scroll_y = hand[1]
        parts = int(self._scroll_acc / config.SCROLL_UNIT)
        if parts:
            self._scroll_acc -= parts * config.SCROLL_UNIT
            self.output.scroll(parts * config.SCROLL_UNIT)

    def _is_released(self, lm) -> bool:
        is_open = (touch_ratio(lm, self.finger) > (config.PINCH_OFF + self.pinch_on - config.PINCH_ON)
                   or finger_reach(lm, self.finger) < config.PINCH_REACH_OFF)
        self._open_frames = self._open_frames + 1 if is_open else 0
        # 移動中畫面容易糊，多確認一幀才算放開，拖移才不會中途掉下來
        return self._open_frames >= (config.RELEASE_FRAMES_MOVING if self.moved else 1)

    def _on_release(self, hand: tuple[float, float], now: float) -> None:
        if self.finger == INDEX_TIP:
            self.output.mouse_up()
            self._action("放開拖移" if self.moved else "左鍵點擊")
        elif not self.moved:
            self.output.click("right")
            self._action("右鍵")
        self.finger, self.moved = None, False
        self.anchor, self.settle_until = hand, now + config.SETTLE_SECONDS
        self.cursor.hold()
