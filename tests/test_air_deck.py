"""不需要攝影機的單元測試：手勢判斷、按鍵設定、控制器狀態機、預覽按鈕。"""

from types import SimpleNamespace

import pytest

from air_deck import config
from air_deck.apps import PROFILES
from air_deck.controller import Controller
from air_deck.gestures import Gesture, classify, is_ok_sign
from air_deck.ui import QUIT, button_at, button_rects, quit_rect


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


class FakeOutput:
    def __init__(self):
        self.sent: list[tuple[str, ...]] = []

    def send(self, keys):
        self.sent.append(keys)

    def move_mouse(self, nx, ny):
        pass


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
    lm = hand(middle=True, ring=True, pinky=True)
    lm[4] = lm[8] = P(0.47, 0.6)
    assert is_ok_sign(lm)
    assert not is_ok_sign(hand())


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
