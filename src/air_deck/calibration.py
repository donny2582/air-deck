"""手勢校正：量使用者放鬆、假裝捏、捏食指、捏中指時的手指距離，算出適合這個人的捏合門檻。

每一步要維持正確的手形 CALIB_SECONDS 秒才算量到；手形不對或手不見就重新計時，不會記下錯的值。
只負責量測與計算，不碰滑鼠鍵盤；校正期間 Controller 也不會處理任何手勢。
"""

from __future__ import annotations

from dataclasses import dataclass

from air_deck import config
from air_deck.gestures import finger_reach, index_apart, touch_ratio

RELAX, READY, INDEX, MIDDLE, DONE = "relax", "ready", "index", "middle", "done"
STEPS = (RELAX, READY, INDEX, MIDDLE)
TITLES = {RELAX: "手放鬆，自然張開", READY: "假裝捏食指，快碰到但不要碰", INDEX: "拇指捏住食指", MIDDLE: "拇指捏住中指，食指分開", DONE: "校正完成"}


@dataclass
class Result:
    pinch: float  # 多近算捏到
    apart: float  # 捏中指時食指要離多遠


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[round((len(s) - 1) * p)]


def solve(relaxed: float, ready: float, index: float, middle: float, apart: float) -> Result | None:
    """由量到的距離算出門檻；幾種手形差太少、分不清楚時回傳 None。

    relaxed 取放鬆時比較近的那根；ready 是假裝捏的距離；index / middle 是捏到時的距離；apart 是捏中指時食指離多遠。
    門檻在「捏到」和「假裝捏」的中間：準備捏時不會點擊，真的捏到一定會。
    """
    touch = max(index, middle)
    if ready - touch < config.CALIB_MIN_READY:
        return None
    pinch = touch + min((ready - touch) / 2, 0.10)
    pinch = round(max(pinch, config.PINCH_ON_MIN), 2)
    if pinch >= ready:
        return None
    release = pinch + config.PINCH_OFF - config.PINCH_ON
    if pinch > config.PINCH_ON_MAX or release >= relaxed or apart - index < config.CALIB_MIN_APART:
        return None
    lo, hi = config.INDEX_APART_MIN, config.INDEX_APART_MAX
    return Result(pinch, round(min(max((index + apart) / 2, lo), hi), 2))


class Calibration:
    def __init__(self) -> None:
        self.result: Result | None = None
        self.finished = False  # 結果也顯示完了，可以關掉
        self._restart()

    def _restart(self, hint: str = "") -> None:
        self.measured: dict[str, float] = {}
        self._enter(RELAX, hint)

    def _enter(self, step: str, hint: str = "") -> None:
        self.step, self.hint, self.progress = step, hint, 0.0
        self._entered: float | None = None  # 這一步第一次看到手的時間
        self._start: float | None = None    # 手形正確、開始量的時間
        self._bad = 0
        self._too_close_since: float | None = None
        self._samples: list[tuple[float, float, float]] = []

    @property
    def title(self) -> str:
        number = f"{STEPS.index(self.step) + 1}/{len(STEPS)}  " if self.step in STEPS else ""
        return number + TITLES[self.step]

    def lost(self) -> None:
        """沒看到手：這一步重新計時。"""
        if self.step != DONE:
            self._start, self._samples, self.progress = None, [], 0.0

    def update(self, lm, now: float) -> None:
        if self._entered is None:
            self._entered = now
        if self.step == DONE:
            self.finished = now - self._entered >= config.CALIB_RESULT_SECONDS
            return
        if now - self._entered < config.CALIB_PREPARE_SECONDS:
            return  # 給時間看提示、換手形

        sample = (touch_ratio(lm, 8), touch_ratio(lm, 12), index_apart(lm))
        problem = self._problem(lm, sample)
        # 看起來捏住了，卻沒有比假裝捏更近：剛才假裝捏時其實碰到了，回去重做那一步
        # （食指要比中指近才算，捏錯成中指時食指也會跟著靠過來）
        if (problem and self.step == INDEX and sample[0] < sample[1]
                and sample[0] < self.measured["relaxed_index"] * 0.6):
            self._too_close_since = now if self._too_close_since is None else self._too_close_since
            if now - self._too_close_since >= config.CALIB_STUCK_SECONDS:
                self._enter(READY, "剛才太近了，手指離開一點")
                return
        else:
            self._too_close_since = None
        if problem is not None:
            self._bad += 1
            if self._bad > 2:  # 偶爾一兩幀不準沒關係
                self.lost()
                self.hint = problem
            return
        self._bad = 0
        if self._start is None:
            self._start, self.hint = now, ""
        self._samples.append(sample)
        self.progress = min((now - self._start) / config.CALIB_SECONDS, 1.0)
        if self.progress >= 1.0 and len(self._samples) >= config.CALIB_MIN_SAMPLES:
            self._finish_step()

    def _problem(self, lm, sample: tuple[float, float, float]) -> str | None:
        """手形哪裡不對（顯示給使用者看）；正確就回傳 None。"""
        index, middle, apart = sample
        if self.step == RELAX:
            opened = min(finger_reach(lm, 8), finger_reach(lm, 12)) > 1.1 and min(index, middle) > config.CALIB_MIN_RELAXED
            return None if opened else "手指再張開一點"
        if self.step == READY:
            if index > self.measured["relaxed_index"] * 0.85:
                return "食指再彎向拇指一點"
            return None if index > config.PINCH_ON_MIN + config.CALIB_MIN_READY / 2 else "太近了，不要碰到"
        if self.step == INDEX:
            pinched = index <= self.measured["ready"] - config.CALIB_MIN_READY and index < middle
            return None if pinched else "拇指要碰到食指"
        if middle >= self.measured["relaxed_middle"] * 0.6:
            return "拇指要碰到中指"
        return None if apart - self.measured["index"] >= config.CALIB_MIN_APART else "食指離遠一點"

    def _finish_step(self) -> None:
        index, middle, apart = ([s[i] for s in self._samples] for i in range(3))
        m = self.measured
        if self.step == RELAX:
            m["relaxed_index"], m["relaxed_middle"] = percentile(index, 0.2), percentile(middle, 0.2)
            self._enter(READY)
        elif self.step == READY:
            m["ready"] = percentile(index, 0.2)
            self._enter(INDEX)
        elif self.step == INDEX:
            m["index"] = percentile(index, 0.8)
            self._enter(MIDDLE)
        else:
            self.result = solve(min(m["relaxed_index"], m["relaxed_middle"]), m["ready"], m["index"],
                                percentile(middle, 0.8), percentile(apart, 0.2))
            if self.result is None:
                self._restart("假裝捏和真的捏差太少，請再做一次")
            else:
                self._enter(DONE)
