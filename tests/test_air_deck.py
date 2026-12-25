"""不需要攝影機的單元測試：手勢判斷、按鍵設定、控制器狀態機、滑鼠模式、預覽按鈕。"""

import random
import time
from types import SimpleNamespace

import pytest

from air_deck import config
from air_deck.apps import PROFILES
from air_deck.controller import Controller
from air_deck.calibration import DONE, INDEX, MIDDLE, READY, RELAX, solve
from air_deck.cursor import Cursor
from air_deck.gestures import Gesture, classify, fingers_spread, is_ok_sign, touch_ratio
from air_deck.hand_lock import HandLock
from air_deck.output import Glider
from air_deck.settings import Settings, SettingsStore
from air_deck import app as app_module
from air_deck import ui
from air_deck.ui import MOUSE, QUIT, button_at, button_rects, mouse_rect, quit_rect


# ---- 假的手部關節 -------------------------------------------------------------
def P(x, y):
    return SimpleNamespace(x=x, y=y)


def hand(index=False, middle=False, ring=False, pinky=False, thumb_up=False, dx=0.0):
    """產生 21 個關節。手腕在 (0.5, 0.8)，手掌朝上；伸直的手指指尖遠離手腕，彎曲的縮回來。"""
    ox = 0.5 + dx
    lm = [P(ox, 0.8)] + [P(ox, 0.8)] * 20
    # 拇指
    if thumb_up:
        lm[1], lm[2], lm[3], lm[4] = P(ox - 0.05, 0.72), P(ox - 0.06, 0.64), P(ox - 0.06, 0.56), P(ox - 0.06, 0.48)
    else:
        lm[1], lm[2], lm[3], lm[4] = P(ox - 0.04, 0.75), P(ox - 0.05, 0.70), P(ox - 0.03, 0.67), P(ox - 0.01, 0.68)
    fingers = {"index": (5, -0.03, index), "middle": (9, 0.0, middle), "ring": (13, 0.03, ring), "pinky": (17, 0.06, pinky)}
    for base, x_off, straight in fingers.values():
        x = ox + x_off
        lm[base] = P(x, 0.65)
        if straight:
            lm[base + 1], lm[base + 2], lm[base + 3] = P(x, 0.58), P(x, 0.52), P(x, 0.46)
        else:
            lm[base + 1], lm[base + 2], lm[base + 3] = P(x, 0.60), P(x, 0.64), P(x, 0.68)
    return lm


def index_down():
    """食指朝下 = 把食指朝上的手整個上下翻轉。"""
    return [P(p.x, 1.2 - p.y) for p in hand(index=True)]


RELAXED = hand(index=True, middle=True, ring=True)  # 不屬於任何手勢（NONE），當作「把手放下」


def mix(a, b, k):
    """兩個手形之間的中間狀態（k = 0 是 a，1 是 b）；模擬手指慢慢靠近、張開。"""
    return [P(p.x + (q.x - p.x) * k, p.y + (q.y - p.y) * k) for p, q in zip(a, b)]


def natural_hand():
    """放鬆張開的手：手指幾乎平行、微微張開，拇指離食指有一段距離。滑鼠模式移動游標時的樣子。"""
    lm = [P(0.5, 0.8)] * 21
    lm[1], lm[2], lm[3], lm[4] = P(0.46, 0.77), P(0.43, 0.73), P(0.41, 0.69), P(0.385, 0.63)
    for base, x, lean, top in ((5, 0.465, -0.010, 0.50), (9, 0.490, 0.0, 0.48), (13, 0.513, 0.006, 0.50), (17, 0.535, 0.014, 0.54)):
        for i, k in enumerate((0, 0.45, 0.75, 1.0)):
            lm[base + i] = P(x + lean * k, 0.65 + (top - 0.65) * k)
    return lm


def spread_hand():
    """五指用力撐開：離開滑鼠模式。"""
    lm = natural_hand()
    for base, lean in ((5, -0.06), (9, -0.015), (13, 0.03), (17, 0.075)):
        for i, k in enumerate((0, 0.45, 0.75, 1.0)):
            lm[base + i] = P(lm[base].x + lean * k, lm[base + i].y)
    lm[2], lm[3], lm[4] = P(0.42, 0.73), P(0.38, 0.70), P(0.34, 0.67)
    return lm


def pinch(finger, others_curled=False):
    """拇指捏食指（8）或中指（12）；其他手指自然伸直，或彎著。"""
    lm = natural_hand()
    if others_curled:
        for base in (5, 9, 13, 17):
            if base + 3 != finger:
                x = lm[base].x
                lm[base + 1], lm[base + 2], lm[base + 3] = P(x, 0.60), P(x, 0.64), P(x, 0.68)
    x = 0.440 if finger == 8 else 0.455
    base = finger - 3
    lm[base + 1], lm[base + 2], lm[base + 3] = P(lm[base].x - 0.005, 0.585), P(x + 0.008, 0.565), P(x, 0.575)
    lm[3], lm[4] = P(x - 0.015, 0.63), P(x - 0.004, 0.585)
    return lm


def ya_hand():
    """✌️ 食指、中指張開，無名指、小指彎著，拇指壓在無名指上。"""
    lm = natural_hand()
    for base, lean in ((5, -0.045), (9, 0.03)):
        for i, k in enumerate((0, 0.45, 0.75, 1.0)):
            lm[base + i] = P(lm[base].x + lean * k, lm[base + i].y)
    for base in (13, 17):
        x = lm[base].x
        lm[base + 1], lm[base + 2], lm[base + 3] = P(x, 0.60), P(x, 0.64), P(x, 0.68)
    lm[2], lm[3], lm[4] = P(0.44, 0.73), P(0.47, 0.69), P(0.505, 0.665)
    return lm


NATURAL, SPREAD = natural_hand(), spread_hand()
PINCH_L, PINCH_R = pinch(8), pinch(12)


def ok_sign():
    lm = hand(middle=True, ring=True, pinky=True)
    lm[4] = lm[8] = P(0.47, 0.6)
    return lm


OPEN = hand(index=True, middle=True, ring=True, pinky=True, thumb_up=True)
TWO = hand(index=True, middle=True)  # 兩指併攏：簡報模式的雷射筆


def moved(lm, dx=0.0, dy=0.0):
    return [P(p.x + dx, p.y + dy) for p in lm]


class FakeOutput:
    def __init__(self):
        self.sent: list[tuple[str, ...]] = []  # 送出的按鍵
        self.mouse: list = []                  # 滑鼠事件：("click", "right")、"down"、"up"、("scroll", n)
        self.pos: list[tuple[float, float]] = []  # 游標走過的位置（螢幕比例）

    def send(self, keys):
        self.sent.append(keys)

    def move_mouse(self, nx, ny):
        self.pos.append((nx, ny))

    def click(self, button="left"):
        self.mouse.append(("click", button))

    def mouse_down(self):
        self.mouse.append("down")

    def mouse_up(self):
        self.mouse.append("up")

    def scroll(self, steps):
        self.mouse.append(("scroll", steps))


def run(ctrl, lm, t0, seconds, fps=30):
    """持續 seconds 秒每幀餵同一隻手，回傳結束時間。"""
    t = t0
    for _ in range(int(seconds * fps)):
        t += 1 / fps
        ctrl.update(lm, t)
    return t


# ---- 手勢判斷 -----------------------------------------------------------------
@pytest.mark.parametrize("lm, expected", [
    (hand(index=True, middle=True, ring=True, pinky=True, thumb_up=True), Gesture.OPEN),
    (hand(), Gesture.FIST),
    (hand(thumb_up=True), Gesture.THUMBS_UP),
    (hand(index=True), Gesture.INDEX_UP),
    (index_down(), Gesture.INDEX_DOWN),
])
def test_classify(lm, expected):
    assert classify(lm) == expected


def test_ok_sign():
    assert is_ok_sign(ok_sign())
    assert not is_ok_sign(hand())


def test_spread_hand_is_not_a_relaxed_hand():
    assert classify(NATURAL) == classify(SPREAD) == Gesture.OPEN
    assert fingers_spread(SPREAD) and not fingers_spread(NATURAL)
    assert not fingers_spread(PINCH_L)


# ---- 按鍵設定 -----------------------------------------------------------------
def test_profiles_have_all_keys():
    assert list(PROFILES) == ["ppt", "slides", "pdf"]
    assert PROFILES["ppt"].start == ("f5",)
    assert PROFILES["slides"].start == ("ctrl", "f5")
    assert PROFILES["pdf"].next == ("pagedown",)
    assert PROFILES["pdf"].pointer_on == ()


# ---- 控制器 -------------------------------------------------------------------
@pytest.fixture(autouse=True)
def no_detection(monkeypatch):
    """測試時不要真的去找 PowerPoint 視窗。"""
    for p in list(PROFILES.values()):
        if p.detect_presenting:
            monkeypatch.setitem(PROFILES, p.id, type(p)(**{**p.__dict__, "detect_presenting": None}))


@pytest.mark.parametrize("app", list(PROFILES))
def test_thumbs_up_starts_then_index_turns_pages(app):
    out = FakeOutput()
    ctrl = Controller(out, app=app)
    t = run(ctrl, hand(thumb_up=True), 0.0, 1.5)
    assert out.sent == [PROFILES[app].start]
    assert ctrl.manual_presenting
    t = run(ctrl, RELAXED, t, 0.3)  # 放下
    t = run(ctrl, index_down(), t, 1.0)
    assert out.sent[-1] == PROFILES[app].next
    t = run(ctrl, RELAXED, t, 0.3)
    run(ctrl, hand(index=True), t, 1.0)
    assert out.sent[-1] == PROFILES[app].prev


def test_edit_mode_ignores_page_gestures():
    out = FakeOutput()
    ctrl = Controller(out, app="ppt")
    run(ctrl, index_down(), 0.0, 1.5)
    assert out.sent == []


def test_fist_ends_presentation():
    out = FakeOutput()
    ctrl = Controller(out, app="slides")
    ctrl.toggle_presenting()
    run(ctrl, hand(), 0.0, 1.5)
    assert out.sent == [("esc",)]
    assert not ctrl.manual_presenting


def test_swipe_turns_page():
    out = FakeOutput()
    ctrl = Controller(out, app="ppt")
    ctrl.toggle_presenting()
    t = 10.0
    open_hand = dict(index=True, middle=True, ring=True, pinky=True, thumb_up=True)
    for i in range(10):  # 往畫面左邊（使用者的左邊）揮 = 下一頁
        t += 1 / 30
        ctrl.update(hand(**open_hand, dx=-0.025 * i), t)
    assert out.sent == [("down",)]


def test_switch_app_turns_pointer_off_with_old_keys():
    out = FakeOutput()
    ctrl = Controller(out, app="ppt")
    ctrl.pointer_on = True
    ctrl.set_app("slides")
    assert out.sent == [("ctrl", "a")]
    assert ctrl.app == "slides" and not ctrl.pointer_on


# ---- 預覽按鈕 -----------------------------------------------------------------
def test_buttons_fit_and_hit():
    rects = button_rects(config.CAMERA_WIDTH)
    assert [a for a, _ in rects] == list(PROFILES)
    assert all(0 <= x1 < x2 <= config.CAMERA_WIDTH for _, (x1, _, x2, _) in rects)
    for app, (x1, y1, x2, y2) in rects:
        assert button_at((x1 + x2) // 2, (y1 + y2) // 2, config.CAMERA_WIDTH) == app
    assert button_at(5, 5, config.CAMERA_WIDTH) is None


def test_quit_button():
    w = config.CAMERA_WIDTH
    x1, y1, x2, y2 = quit_rect(w)
    assert 0 <= x1 < x2 <= w
    assert button_at((x1 + x2) // 2, (y1 + y2) // 2, w) == QUIT
    # 不能跟版本按鈕重疊
    for _, (bx1, by1, bx2, by2) in button_rects(w):
        assert y1 > by2 or x2 < bx1 or x1 > bx2


# ---- 滑鼠模式 -----------------------------------------------------------------
FPS = 30


def mouse_ctrl(app="ppt", presenting=True):
    """已經在滑鼠模式、手放鬆張開 1 秒的控制器。"""
    out = FakeOutput()
    ctrl = Controller(out, app=app)
    if presenting:
        ctrl.toggle_presenting()
    ctrl.set_mouse_mode(True)
    t = run(ctrl, NATURAL, 0.0, 1.0)
    out.mouse.clear()
    return ctrl, out, t


def tap(ctrl, shape, t, held=0.1, noise=None):
    """捏一下再放開：手指靠近 2 幀 -> 捏著 -> 張開 2 幀 -> 放鬆。"""
    frames = [0.35, 0.7] + [1.0] * max(int(held * FPS), 1) + [0.6, 0.25] + [0.0] * 4
    for k in frames:
        t += 1 / FPS
        lm = mix(NATURAL, shape, k)
        ctrl.update([P(p.x + noise(), p.y + noise()) for p in lm] if noise else lm, t)
    return t


def slide(ctrl, lm, t, seconds, dx=0.0, dy=0.0):
    """保持手形，在 seconds 秒內平移 (dx, dy)；回傳 (結束時間, 移動後的手)。"""
    n = int(seconds * FPS)
    for i in range(1, n + 1):
        t += 1 / FPS
        ctrl.update(moved(lm, dx * i / n, dy * i / n), t)
    return t, moved(lm, dx, dy)


@pytest.mark.parametrize("curled", [False, True])
def test_index_pinch_is_left_click(curled):
    """其他三指伸直（很像 OK）或彎著都要能點。"""
    ctrl, out, t = mouse_ctrl()
    tap(ctrl, pinch(8, curled), t)
    assert out.mouse == ["down", "up"]


@pytest.mark.parametrize("curled", [False, True])
@pytest.mark.parametrize("held", [0.1, 1.5])
def test_middle_pinch_is_right_click(curled, held):
    ctrl, out, t = mouse_ctrl()
    tap(ctrl, pinch(12, curled), t, held)
    assert out.mouse == [("click", "right")]


def test_left_button_goes_down_as_soon_as_fingers_touch():
    ctrl, out, t = mouse_ctrl()
    ctrl.update(PINCH_L, t + 1 / FPS)
    assert out.mouse == ["down"] and ctrl.mouse.state == "LEFT"


def test_clicks_survive_noisy_landmarks():
    """關節位置有雜訊時：每捏一次剛好一個點擊，左右鍵不會搞混。"""
    rng = random.Random(7)
    ctrl, out, t = mouse_ctrl()
    for i in range(200):
        left = i % 2 == 0
        out.mouse.clear()
        t = tap(ctrl, pinch(8 if left else 12, rng.random() < 0.5), t, rng.uniform(0.07, 0.4),
                noise=lambda: rng.gauss(0, 0.002))
        assert out.mouse == (["down", "up"] if left else [("click", "right")]), i


@pytest.mark.parametrize("finger", [8, 12])
def test_getting_ready_to_pinch_never_clicks(finger):
    """手指彎到快碰到、停在那裡、再張開：只放慢，不點擊。"""
    rng = random.Random(finger)
    for k in (0.5, 0.7, 0.78):
        ctrl, out, t = mouse_ctrl()
        for _ in range(20):
            for step in [k / 2] + [k] * 30 + [k / 2, 0, 0]:
                t += 1 / FPS
                lm = mix(NATURAL, pinch(finger), step)
                ctrl.update([P(p.x + rng.gauss(0, 0.001), p.y + rng.gauss(0, 0.001)) for p in lm], t)
        assert out.mouse == [], k


def test_pinch_tightness_keys():
    loose = mix(NATURAL, PINCH_L, 0.8)
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, loose, t, 0.2)
    assert out.mouse == []
    for _ in range(4):
        ctrl.mouse.change_pinch(+1)
    t = run(ctrl, NATURAL, t, 0.3)
    run(ctrl, loose, t, 0.2)
    assert out.mouse == ["down"]
    for _ in range(50):
        ctrl.mouse.change_pinch(-1)
    assert ctrl.mouse.pinch_on == config.PINCH_ON_MIN


def test_pinch_always_ends_in_a_click_even_if_loose_or_ambiguous():
    """游標停住就一定要有結果：沒捏緊、另一根手指也很近、捏得很快，都要點得到。"""
    def both_near(finger):
        lm, other = pinch(finger), 20 - finger
        lm[other - 1] = P(lm[4].x + 0.02, lm[4].y - 0.03)
        lm[other] = P(lm[4].x + 0.028, lm[4].y - 0.004)   # 另一根手指離拇指也很近
        return lm

    for finger, want in ((8, ["down", "up"]), (12, [("click", "right")])):
        for shape in (mix(NATURAL, pinch(finger), 0.9), both_near(finger)):
            if shape[8] != pinch(finger)[8] and finger == 12 and touch_ratio(shape, 8) < config.INDEX_APART:
                want = ["down", "up"]   # 食指也貼著拇指：一律當左鍵
            for frames in (1, 2, 3, 6):
                ctrl, out, t = mouse_ctrl()
                t = run(ctrl, shape, t, frames / FPS + 1e-6)
                run(ctrl, NATURAL, t, 0.3)
                assert out.mouse == want, (finger, frames)


def test_ya_works_like_lifting_a_finger_off_a_touchpad():
    ctrl, out, t = mouse_ctrl()
    ya = ya_hand()

    def morph(a, b, dx, t):
        for k in (0.25, 0.5, 0.75, 1.0, 1.0):
            t += 1 / FPS
            ctrl.update(moved(mix(a, b, k), dx=dx), t)
        return t

    xs = [out.pos[-1][0]]
    for _ in range(3):                                      # 手每次只往右移一小段，比 YA 移回來再繼續
        t, _ = slide(ctrl, NATURAL, t, 0.4, dx=0.06)
        t = morph(NATURAL, ya, 0.06, t)
        assert ctrl.mouse.state == "HOLD"
        x = out.pos[-1][0]
        t, _ = slide(ctrl, moved(ya, dx=0.06), t, 0.4, dx=-0.06)
        assert out.pos[-1][0] == x                          # 比著 YA 移動手，游標不動
        t = morph(ya, NATURAL, 0.0, t)
        t = run(ctrl, NATURAL, t, 0.4)
        assert out.pos[-1][0] == pytest.approx(x, abs=0.01)  # 放開也不會跳
        xs.append(x)
    assert xs[1] > xs[0] + 0.05 and xs[2] > xs[1] + 0.05 and xs[3] >= min(xs[2] + 0.05, 0.99)
    assert out.mouse == [] and out.sent == [] and ctrl.mouse_mode


@pytest.mark.parametrize("finger", [8, 12])
@pytest.mark.parametrize("frames", [1, 3, 8, 15])
def test_putting_ya_away_never_clicks(finger, frames):
    """收回 YA 時拇指掃過指尖，手形就像捏了一下。"""
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, ya_hand(), t, 0.5)
    for a, b in ((ya_hand(), pinch(finger, True)), (pinch(finger, True), NATURAL)):
        for i in range(frames):
            t += 1 / FPS
            ctrl.update(mix(a, b, (i + 1) / frames), t)
    assert ctrl.mouse.state == "WAIT"
    t = run(ctrl, NATURAL, t, config.YA_CLICK_LOCK_SECONDS)
    assert out.mouse == []
    tap(ctrl, pinch(finger), t)                      # 時間過了就能正常點擊
    assert out.mouse == (["down", "up"] if finger == 8 else [("click", "right")])


def test_slow_pinch_passing_through_ya_shape_still_clicks():
    for frames in range(2, 16):
        ctrl, out, t = mouse_ctrl()
        for i in range(frames):
            t += 1 / FPS
            ctrl.update(mix(NATURAL, pinch(8, True), (i + 1) / frames), t)
        t = run(ctrl, pinch(8, True), t, 0.15)
        run(ctrl, NATURAL, t, 0.2)
        assert out.mouse == ["down", "up"] and not ctrl.cursor.relative, frames


def test_pinch_held_through_the_lock_needs_reopening():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, ya_hand(), t, 0.5)
    t = run(ctrl, PINCH_L, t, config.YA_CLICK_LOCK_SECONDS + 1.0)
    assert out.mouse == []                           # 一直捏著，時間到也不會突然點下去
    t = run(ctrl, NATURAL, t, 0.2)
    tap(ctrl, PINCH_L, t)
    assert out.mouse == ["down", "up"]


def test_cursor_still_moves_while_clicks_are_locked():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, ya_hand(), t, 0.5)
    x = out.pos[-1][0]
    slide(ctrl, NATURAL, t, 0.5, dx=0.1)
    assert out.pos[-1][0] > x + 0.05


def test_fist_does_not_hold_the_cursor():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, hand(), t, 0.5)
    assert ctrl.mouse.state != "HOLD" and not ctrl.cursor.relative
    x = out.pos[-1][0]
    slide(ctrl, hand(), t, 0.4, dx=0.06)
    assert out.pos[-1][0] > x + 0.05 and out.mouse == [] and out.sent == []


@pytest.mark.parametrize("shape", [hand(), ya_hand()])
@pytest.mark.parametrize("frames", [2, 3, 5, 8, 12, 18])
def test_changing_to_fist_or_ya_never_clicks(frames, shape):
    rng = random.Random(frames)
    ctrl, out, t = mouse_ctrl()
    for _ in range(100):
        for a, b in ((NATURAL, shape), (shape, NATURAL)):
            for i in range(frames + 8):
                t += 1 / FPS
                lm = mix(a, b, min((i + 1) / frames, 1.0))
                ctrl.update([P(p.x + rng.gauss(0, 0.002), p.y + rng.gauss(0, 0.002)) for p in lm], t)
    assert out.mouse == []


def test_middle_pinch_needs_index_apart():
    def middle_with_index_at(dx, dy):
        lm = pinch(12)
        lm[7], lm[8] = P(lm[12].x + dx, lm[12].y + dy - 0.02), P(lm[12].x + dx, lm[12].y + dy)
        return lm

    # 拇指離中指比較近，但食指也貼著：角度造成的，其實是左鍵
    left = middle_with_index_at(-0.025, -0.005)
    assert touch_ratio(left, 12) < touch_ratio(left, 8)
    # 食指貼著中指、但離拇指還遠：都不算
    unclear = pinch(12)
    unclear[4] = P(unclear[12].x, unclear[12].y + 0.045)
    unclear[7], unclear[8] = P(unclear[12].x, 0.53), P(unclear[12].x, unclear[12].y - 0.04)
    for shape, want in ((left, ["down", "up"]), (unclear, []), (pinch(12), [("click", "right")])):
        ctrl, out, t = mouse_ctrl()
        t = run(ctrl, shape, t, 0.3)
        run(ctrl, NATURAL, t, 0.3)
        assert out.mouse == want


def test_double_click_lands_on_the_same_point():
    ctrl, out, t = mouse_ctrl()
    marks = []
    out.mouse_down = lambda: marks.append(out.pos[-1])
    t = tap(ctrl, PINCH_L, t)
    tap(ctrl, moved(PINCH_L, 0.004, 0.003), t)  # 第二下手有點晃
    assert len(marks) == 2 and marks[0] == marks[1]


def test_click_undoes_the_drift_caused_by_closing_fingers():
    ctrl, out, t = mouse_ctrl()
    before = out.pos[-1]
    for i, k in enumerate((0.3, 0.6, 1.0)):     # 手指靠近時整隻手被帶著往下掉一點
        t += 1 / FPS
        ctrl.update(moved(mix(NATURAL, PINCH_L, k), dy=0.0015 * (i + 1)), t)
    assert out.mouse == ["down"]
    assert out.pos[-1] == pytest.approx(before, abs=1e-3)


def test_pinch_and_move_is_drag_without_jump():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, PINCH_L, t, 0.2)
    start = out.pos[-1]
    t, lm = slide(ctrl, PINCH_L, t, 0.5, dx=0.12)
    assert out.mouse == ["down"] and ctrl.mouse.state == "DRAG"
    path = [start, *out.pos[out.pos.index(start):]]
    steps = [b[0] - a[0] for a, b in zip(path, path[1:])]
    assert out.pos[-1][0] > start[0] + 0.1
    assert min(steps) >= -1e-9 and max(steps) < 0.05   # 一路往右，沒有跳一大步
    run(ctrl, moved(NATURAL, dx=0.12), t, 0.2)
    assert out.mouse == ["down", "up"]                 # 放開就結束，不會多點一下


@pytest.mark.parametrize("shape", [PINCH_L, PINCH_R])
def test_cursor_slows_down_while_getting_ready_to_pinch(shape):
    def travel(k):
        ctrl, out, t = mouse_ctrl()
        lm = mix(NATURAL, shape, k)
        t = run(ctrl, lm, t, 0.3)
        x = out.pos[-1][0]
        t, lm = slide(ctrl, lm, t, 0.5, dx=0.08)
        assert out.mouse == []
        return out.pos[-1][0] - x, ctrl, out, t

    normal, bent, ready = travel(0)[0], travel(0.3)[0], travel(0.55)
    assert ready[0] < bent < normal * 0.9
    assert ready[0] < normal * 0.4 and ready[1].mouse.state == "AIM"
    _, ctrl, out, t = ready
    x = out.pos[-1][0]
    t = run(ctrl, moved(NATURAL, dx=0.08), t, 0.3)     # 手指張開：游標不會跳，速度恢復
    assert abs(out.pos[-1][0] - x) < 0.03 and ctrl.mouse.speed > 0.95


def test_noise_or_curled_fingers_do_not_slow_cursor():
    rng = random.Random(5)
    ctrl, out, t = mouse_ctrl()
    for lm in (NATURAL, hand(index=True), hand()):
        for i in range(60):
            t += 1 / FPS
            ctrl.update([P(p.x + rng.gauss(0, 0.002), p.y + rng.gauss(0, 0.002)) for p in lm], t)
            assert i < 15 or ctrl.mouse.speed > 0.8


def test_small_shake_while_pinching_does_not_drag():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, PINCH_L, t, 0.1)
    n = len(out.pos)
    slide(ctrl, PINCH_L, t, 0.3, dx=0.01)
    assert ctrl.mouse.state == "LEFT" and len(out.pos) == n


def test_drag_survives_short_detection_loss():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, PINCH_L, t, 0.1)
    t, lm = slide(ctrl, PINCH_L, t, 0.3, dx=0.1)
    for _ in range(4):                      # 動太快，約 0.13 秒沒偵測到手
        t += 1 / FPS
        ctrl.update(None, t)
    t += 1 / FPS
    ctrl.update(mix(lm, moved(NATURAL, dx=0.1), 0.9), t)   # 有一幀看起來像放開
    t = run(ctrl, lm, t, 0.2)
    assert out.mouse == ["down"] and ctrl.mouse.state == "DRAG"


def test_left_button_never_stays_down():
    for finish in ("lost", "mode_off", "pause", "shutdown", "fist"):
        ctrl, out, t = mouse_ctrl()
        t = run(ctrl, PINCH_L, t, 0.3)
        assert out.mouse == ["down"]
        {"lost": lambda: ctrl.update(None, t + config.LOST_GRACE + 0.05),
         "mode_off": lambda: ctrl.set_mouse_mode(False), "pause": ctrl.toggle_pause,
         "shutdown": ctrl.shutdown, "fist": lambda: run(ctrl, hand(), t, 0.3)}[finish]()
        assert out.mouse == ["down", "up"], finish


def test_middle_pinch_and_move_scrolls_smoothly():
    for dy, sign in ((-0.12, 1), (0.12, -1)):          # 手往上 = 往上捲
        ctrl, out, t = mouse_ctrl()
        t = run(ctrl, PINCH_R, t, 0.1)
        cursor = out.pos[-1]
        t, lm = slide(ctrl, PINCH_R, t, 0.6, dy=dy)
        run(ctrl, moved(NATURAL, dy=dy), t, 0.1)
        steps = [e[1] for e in out.mouse]
        assert all(e[0] == "scroll" for e in out.mouse)  # 捲動後放開不會跳出右鍵選單
        assert len(steps) > 5 and all(s * sign > 0 for s in steps) and max(map(abs, steps)) <= 1
        assert out.pos[-1] == cursor                     # 捲動時游標不動


def test_relaxed_open_hand_moves_cursor_and_stays_in_mouse_mode():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, NATURAL, t, 4.0)          # 放鬆張開停很久，不會被當成要離開
    assert ctrl.mouse_mode
    x = out.pos[-1][0]
    slide(ctrl, NATURAL, t, 0.5, dx=0.1)
    assert out.pos[-1][0] > x + 0.1


def test_spread_hand_leaves_mouse_mode():
    ctrl, out, t = mouse_ctrl()
    n = len(out.pos)
    t = run(ctrl, SPREAD, t, 1.0)
    assert ctrl.mouse_mode and len(out.pos) < n + 10     # 準備離開時游標停住
    t = run(ctrl, SPREAD, t, 1.0)
    assert not ctrl.mouse_mode
    run(ctrl, SPREAD, t, 3.0)                            # 手還沒放下，不會又切回去
    assert not ctrl.mouse_mode and out.sent == [] and out.mouse == []


def test_open_palm_hold_enters_mouse_mode():
    out = FakeOutput()
    ctrl = Controller(out, app="ppt")
    t = run(ctrl, OPEN, 0.0, 1.0)
    assert not ctrl.mouse_mode
    run(ctrl, OPEN, t, 1.0)
    assert ctrl.mouse_mode and out.sent == []


def test_fist_or_unfinished_ok_does_not_click():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, hand(), t, 0.5)
    for k in (0.3, 0.6, 1.0):                    # 握拳慢慢張開，途中指尖會經過拇指旁邊
        t = run(ctrl, mix(hand(), NATURAL, k), t, 0.1)
    assert out.mouse == [] and out.sent == []
    ctrl.reset_hand()                            # 剛比 OK 鎖定完，手還沒鬆開
    t = run(ctrl, ok_sign(), t, 1.0)
    assert out.mouse == []


def test_pinching_does_not_show_lock_progress_or_switch_hand():
    lock, t = HandLock(), 0.0
    for _ in range(40):
        t += 1 / FPS
        lock.update([ok_sign()], ["Right"], t)
    assert lock.locked and not lock.just_switched
    for _ in range(40):                          # 滑鼠模式捏著不放，跟 OK 幾乎一樣
        t += 1 / FPS
        assert lock.update([ok_sign()], ["Right"], t) == 0
        assert not lock.just_switched and lock.ok_progress(t) == 0.0


def test_mouse_mode_blocks_all_slide_gestures():
    ctrl, out, t = mouse_ctrl()
    for lm in (index_down(), hand(), TWO, hand(index=True)):  # 下一頁、結束、雷射筆、上一頁
        t = run(ctrl, lm, t, 1.5)
        t = run(ctrl, RELAXED, t, 0.3)
    assert out.sent == [] and not ctrl.pointer_on
    assert ctrl.mouse_mode and ctrl.manual_presenting


def test_slide_gestures_work_again_after_mouse_mode():
    ctrl, out, t = mouse_ctrl()
    ctrl.set_mouse_mode(False)
    run(ctrl, index_down(), t, 1.5)
    assert out.sent == [("down",)]


def test_entering_mouse_mode_turns_off_laser_pointer():
    out = FakeOutput()
    ctrl = Controller(out, app="ppt")
    ctrl.toggle_presenting()
    ctrl.pointer_on = True
    ctrl.set_mouse_mode(True)
    assert out.sent == [("ctrl", "a")] and not ctrl.pointer_on


def test_mouse_mode_works_in_edit_mode_too():
    ctrl, out, t = mouse_ctrl(presenting=False)
    tap(ctrl, PINCH_L, t)
    assert out.mouse == ["down", "up"] and out.sent == []


def test_mouse_button_does_not_overlap_other_buttons():
    w = config.CAMERA_WIDTH
    mx1, my1, mx2, my2 = mouse_rect(w)
    assert button_at((mx1 + mx2) // 2, (my1 + my2) // 2, w) == MOUSE
    qx1, _, _, _ = quit_rect(w)
    assert mx2 < qx1
    for _, (bx1, by1, bx2, by2) in button_rects(w):
        assert my1 > by2 or mx2 < bx1 or mx1 > bx2


# ---- 校正 ---------------------------------------------------------------------
def calibrate(ctrl, t, shapes, noise=0.001):
    """依序做每一步的手形，直到換下一步；回傳結束時間。"""
    rng = random.Random(1)
    for step, shape in zip((RELAX, READY, INDEX, MIDDLE), shapes):
        assert ctrl.calibration.step == step
        for _ in range(8 * FPS):
            t += 1 / FPS
            ctrl.update([P(p.x + rng.gauss(0, noise), p.y + rng.gauss(0, noise)) for p in shape], t)
            if ctrl.calibration.step != step:
                break
    return t


def test_calibration_fits_someone_whose_fingers_never_look_fully_closed():
    """這個人捏到時，中指看起來還有一段距離：預設點不到右鍵，校正後可以，而且準備動作不會誤點。"""
    left, right = mix(NATURAL, PINCH_L, 0.84), mix(NATURAL, PINCH_R, 0.84)
    ctrl, out, t = mouse_ctrl()
    t = tap(ctrl, right, t, 0.2)
    assert out.mouse == []
    ctrl.toggle_calibration()
    t = calibrate(ctrl, t, (NATURAL, mix(NATURAL, PINCH_L, 0.65), left, right))
    assert ctrl.calibration.step == DONE and out.mouse == [] and out.sent == []
    t = run(ctrl, NATURAL, t, config.CALIB_RESULT_SECONDS + 0.5)
    assert ctrl.calibration is None and ctrl.mouse_mode
    for shape, want in ((left, ["down", "up"]), (right, [("click", "right")]),
                        (mix(NATURAL, PINCH_L, 0.65), []), (mix(NATURAL, PINCH_R, 0.65), [])):
        out.mouse.clear()
        t = tap(ctrl, shape, t, 0.2)
        t = run(ctrl, NATURAL, t, 0.4)
        assert out.mouse == want


def test_calibration_waits_for_the_right_shape():
    ctrl, out, t = mouse_ctrl()
    before = ctrl.mouse.pinch_on
    ctrl.toggle_calibration()
    t = run(ctrl, hand(), t, 4.0)                       # 握拳：不會被當成放鬆
    assert ctrl.calibration.step == RELAX and ctrl.calibration.hint
    t = run(ctrl, NATURAL, t, 3.2)
    assert ctrl.calibration.step == READY
    t = run(ctrl, NATURAL, t, 3.0)                      # 沒有彎手指
    assert ctrl.calibration.step == READY and ctrl.calibration.hint
    t = run(ctrl, mix(NATURAL, PINCH_L, 0.7), t, 3.2)
    assert ctrl.calibration.step == INDEX
    t = run(ctrl, PINCH_R, t, 4.0)                      # 捏錯手指
    assert ctrl.calibration.step == INDEX and ctrl.calibration.hint
    t = run(ctrl, PINCH_L, t, 1.0)
    ctrl.update(None, t)                                # 手不見：重新計時
    assert ctrl.calibration.progress == 0
    ctrl.toggle_calibration()                           # 取消：設定不變
    assert ctrl.calibration is None and ctrl.mouse.pinch_on == before and out.mouse == []


def test_calibration_redoes_the_fake_pinch_if_it_was_really_touching():
    ctrl, out, t = mouse_ctrl()
    touching = mix(NATURAL, PINCH_L, 0.85)
    ctrl.toggle_calibration()
    t = run(ctrl, NATURAL, t, 3.2)
    t = run(ctrl, touching, t, 3.2)                     # 假裝捏時其實已經碰到
    assert ctrl.calibration.step == INDEX
    run(ctrl, touching, t, 5.0)
    assert ctrl.calibration.step == READY and out.mouse == []


def test_calibration_blocks_every_gesture():
    out = FakeOutput()
    ctrl = Controller(out)
    ctrl.toggle_presenting()
    ctrl.toggle_calibration()
    t = 0.0
    for lm in (index_down(), hand(), OPEN, TWO, PINCH_L):
        t = run(ctrl, lm, t, 2.0)
    assert out.sent == [] and out.mouse == [] and not ctrl.mouse_mode


def test_calibration_rejects_measurements_it_cannot_separate():
    assert solve(relaxed=0.30, ready=0.28, index=0.25, middle=0.25, apart=0.6) is None   # 放鬆跟捏住差太少
    assert solve(relaxed=0.80, ready=0.40, index=0.15, middle=0.15, apart=0.2) is None   # 食指沒有分開
    good = solve(relaxed=0.60, ready=0.30, index=0.15, middle=0.18, apart=0.5)
    assert good.pinch == pytest.approx(0.24)            # 真的捏 0.18 和假裝捏 0.30 的中間
    assert good.pinch < 0.30 and 0.15 < good.apart < 0.5


def test_calibrate_button_and_drawing():
    ctrl, _, t = mouse_ctrl()
    w = config.CAMERA_WIDTH
    x1, y1, x2, y2 = ui.calib_rect(w)
    assert button_at((x1 + x2) // 2, (y1 + y2) // 2, w) == ui.CALIB
    ctrl.toggle_calibration()
    frame = app_module.cv2.merge([app_module.cv2.UMat(480, w, 0).get()] * 3)
    for active in (None, 0):
        ui.draw(frame, [NATURAL], active, HandLock(), ctrl, 30)
    calibrate(ctrl, t, (NATURAL, mix(NATURAL, PINCH_L, 0.7), PINCH_L, PINCH_R))
    ui.draw(frame, [NATURAL], 0, HandLock(), ctrl, 30)
    ctrl.reset_settings()
    assert (ctrl.mouse.pinch_on, ctrl.mouse.index_apart_min) == (config.PINCH_ON, config.INDEX_APART)


# ---- 自動記憶 -----------------------------------------------------------------
def test_settings_are_remembered(tmp_path):
    path = tmp_path / "AirDeck" / "settings.json"
    store = SettingsStore(path)
    assert store.load() == Settings()                       # 第一次：預設值
    mine = Settings(app="pdf", pointer_scale=1.2, pinch=0.22, index_apart=0.3, window_w=700, window_h=525)
    store.save(mine)
    assert SettingsStore(path).load() == mine
    store.save(Settings())                                  # Reset 後恢復預設，也要記住
    assert SettingsStore(path).load() == Settings()
    assert path.read_text(encoding="utf-8") == "{}"         # 預設值不存，以後改預設才會跟著變


def test_bad_settings_file_never_breaks_startup(tmp_path):
    path = tmp_path / "settings.json"
    for text in ("", "{oops", "[1, 2]", "null", "\x00\x01"):
        path.write_text(text, encoding="utf-8")
        assert SettingsStore(path).load() == Settings()
    path.write_text('{"app": "word", "pinch": "x", "pointer_scale": 99, "window_w": true, "window_h": 600, "z": 1}',
                    encoding="utf-8")
    assert SettingsStore(path).load() == Settings(window_h=600)   # 只留合理的值


def test_settings_that_cannot_be_written_do_not_crash(tmp_path):
    (tmp_path / "file").write_text("x")
    SettingsStore(tmp_path / "file" / "settings.json").save(Settings(pinch=0.2))


def test_settings_written_at_most_once_per_second(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.save(Settings(pinch=0.20), now=10.0)
    store.save(Settings(pinch=0.22), now=10.5)
    assert SettingsStore(store.path).load().pinch == 0.20
    store.save(Settings(pinch=0.22), now=11.1)
    assert SettingsStore(store.path).load().pinch == 0.22


# ---- 游標：紅框、平滑 ----------------------------------------------------------
def scaled(lm, k):
    """把手以手腕為中心放大 k 倍（模擬手靠近鏡頭）。"""
    w = lm[0]
    return [P(w.x + (p.x - w.x) * k, w.y + (p.y - w.y) * k) for p in lm]


def box_size(cursor):
    x1, y1, x2, y2 = cursor.box()
    return x2 - x1, y2 - y1


def test_box_grows_with_hand_size():
    near, far = mouse_ctrl()[0], mouse_ctrl()[0]
    run(near, scaled(NATURAL, 1.4), 1.0, 3.0)
    run(far, scaled(NATURAL, 0.7), 1.0, 3.0)
    assert box_size(near.cursor)[0] > box_size(far.cursor)[0] * 1.5
    for c in (near, far):
        x1, y1, x2, y2 = c.cursor.box()
        assert 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1


def test_box_frozen_while_pinching():
    ctrl, _, t = mouse_ctrl()
    t = run(ctrl, PINCH_L, t, 0.1)
    before = ctrl.cursor.box()
    run(ctrl, scaled(PINCH_L, 1.4), t, 0.5)   # 捏著時手看起來變大，紅框不跟著變
    assert ctrl.cursor.box() == before


@pytest.mark.parametrize("hand_size", [0.1, 0.15, 0.27, 0.45, 0.7])
def test_first_minus_press_always_shrinks_the_box(hand_size):
    """手離鏡頭很近、紅框已經最大時，按一下 - 也要看得出來。"""
    cursor = Cursor(FakeOutput())
    cursor.hand_size = hand_size
    w, h = box_size(cursor)
    cursor.change_scale(-1)
    assert box_size(cursor)[0] < w * 0.95 and box_size(cursor)[1] < h * 0.95


def test_adjust_buttons_work_by_clicking():
    """點按鈕就能調，不用預覽視窗有鍵盤焦點。"""
    preview = object.__new__(app_module.PreviewWindow)
    preview.ctrl = Controller(FakeOutput())
    preview.focus = SimpleNamespace(restore=lambda: None)
    preview._frame_w, preview._quit = config.CAMERA_WIDTH, False
    cursor, mouse = preview.ctrl.cursor, preview.ctrl.mouse
    rects = dict(ui.adjust_rects(config.CAMERA_WIDTH))

    def click(name):
        x1, y1, x2, y2 = rects[name]
        assert button_at((x1 + x2) // 2, (y1 + y2) // 2, config.CAMERA_WIDTH) == name
        preview._on_mouse(app_module.cv2.EVENT_LBUTTONDOWN, (x1 + x2) // 2, (y1 + y2) // 2, 0, None)

    click(ui.AREA_DOWN)
    assert cursor.scale == pytest.approx(config.POINTER_SCALE - config.POINTER_SCALE_STEP)
    click(ui.AREA_UP)
    assert cursor.scale == pytest.approx(config.POINTER_SCALE)
    click(ui.PINCH_DOWN)
    assert mouse.pinch_on == pytest.approx(config.PINCH_ON - config.PINCH_ON_STEP)
    click(ui.PINCH_UP)
    assert mouse.pinch_on == pytest.approx(config.PINCH_ON)


def test_reset_button_restores_defaults_without_leaving_mouse_mode():
    ctrl, out, t = mouse_ctrl()
    t = run(ctrl, ya_hand(), t, 0.3)
    t = run(ctrl, PINCH_L, t, 0.3)
    ctrl.cursor.change_scale(-3)
    ctrl.mouse.change_pinch(+3)
    preview = object.__new__(app_module.PreviewWindow)
    preview.ctrl, preview._frame_w, preview._quit = ctrl, config.CAMERA_WIDTH, False
    preview.focus = SimpleNamespace(restore=lambda: None)
    x1, y1, x2, y2 = ui.reset_rect(config.CAMERA_WIDTH)
    preview._on_mouse(app_module.cv2.EVENT_LBUTTONDOWN, (x1 + x2) // 2, (y1 + y2) // 2, 0, None)
    assert (ctrl.cursor.scale, ctrl.mouse.pinch_on) == (config.POINTER_SCALE, config.PINCH_ON)
    assert not ctrl.cursor.relative and ctrl.mouse_mode
    assert out.mouse == ["down", "up"]          # 捏著時按 Reset，左鍵不會卡住
    assert x2 < mouse_rect(config.CAMERA_WIDTH)[0]


def test_scale_keys_clamp():
    cursor = Cursor(FakeOutput())
    w = box_size(cursor)[0]
    cursor.change_scale(-1)
    assert cursor.scale == pytest.approx(config.POINTER_SCALE - config.POINTER_SCALE_STEP) and box_size(cursor)[0] < w
    for _ in range(30):
        cursor.change_scale(+1)
    assert cursor.scale == config.POINTER_SCALE_MAX


@pytest.mark.parametrize("held_at", [None, (0.0, 0.0), (1.0, 1.0), (0.2, 0.9)])
def test_cursor_reaches_every_corner(held_at):
    """手移到紅框四角，游標都要貼到螢幕角落；停住期間手移走（例如捲動），再從中間移過去也一樣。"""
    out = FakeOutput()
    cursor = Cursor(out)
    x1, y1, x2, y2 = cursor.box()

    def at(u, v):
        return x1 + (x2 - x1) * u, y1 + (y2 - y1) * v

    t, here = 0.0, (0.5, 0.5)
    cursor.move(*at(*here), t)
    if held_at:
        cursor.hold()
        here = held_at
    for corner in ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)):
        for goal in ((0.5, 0.5), corner):
            for i in range(1, 26):
                t += 1 / FPS
                k = min(i / 15, 1.0)
                cursor.move(*at(here[0] + (goal[0] - here[0]) * k, here[1] + (goal[1] - here[1]) * k), t)
            here = goal
        assert out.pos[-1] == corner


def test_cursor_does_not_creep_while_hand_is_still():
    rng = random.Random(3)
    cursor = Cursor(FakeOutput())
    cursor.move(0.5, 0.45, 0.0)
    cursor.hold()
    t = 0.0
    for i in range(FPS * 10):                 # 停住後手已經在別的地方，靜止 10 秒
        t += 1 / FPS
        cursor.move(0.6 + rng.gauss(0, 0.001), 0.5 + rng.gauss(0, 0.001), t)
    assert cursor.pos == pytest.approx((0.5, 0.5), abs=0.02)


def test_glider_moves_in_small_steps_and_finishes_on_demand():
    seen = [(0, 0)]
    glider = Glider(lambda: seen[-1], seen.append)
    glider.to(300, 0)
    time.sleep(0.15)
    xs = [x for x, _ in seen]
    assert xs[-1] == 300 and xs == sorted(xs) and len(xs) >= 4   # 分成好幾小步滑過去
    glider.to(900, 50)
    glider.finish()                                              # 點擊前立刻到達
    assert seen[-1] == (900, 50)
