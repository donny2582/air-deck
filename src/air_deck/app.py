"""命令列參數與主迴圈：攝影機 -> 手部偵測 -> 鎖定手 -> 控制器 -> 預覽視窗。"""

from __future__ import annotations

import argparse
import sys
import time

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from air_deck import config, ui
from air_deck.apps import DEFAULT_APP, PROFILES
from air_deck.controller import Controller
from air_deck.hand_lock import HandLock
from air_deck.model import ensure_model
from air_deck.output import KeyboardMouse
from air_deck.settings import Settings, SettingsStore
from air_deck.winapi import IS_WINDOWS, FocusKeeper, disable_ime, set_dpi_aware


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    app_help = "、".join(f"{p.id} = {p.name}" for p in PROFILES.values())
    parser = argparse.ArgumentParser(description="用手勢控制 PowerPoint / Google 簡報 / PDF")
    parser.add_argument("--app", choices=list(PROFILES), default=None,
                        help=f"一開始用哪個版本（預設沿用上次，第一次是 {DEFAULT_APP}）：{app_help}")
    parser.add_argument("--camera", type=int, default=0, help="Webcam 編號（預設 0）")
    parser.add_argument("--swap-swipe", action="store_true", help="對調左右揮手的方向")
    parser.add_argument("--swipe-sensitivity", type=float, default=1.0,
                        help="揮手靈敏度倍率，越大越容易觸發（例如 1.5）")
    parser.add_argument("--dry-run", action="store_true", help="只辨識不送出按鍵（測試用）")
    parser.add_argument("--no-preview", action="store_true", help="不顯示預覽視窗")
    parser.add_argument("--no-lock", action="store_true", help="不需要比 OK 鎖定，直接用畫面中的第一隻手")
    parser.add_argument("--max-hands", type=int, default=2, help="同時偵測幾隻手（預設 2）")
    parser.add_argument("--pointer-scale", type=float, default=None,
                        help="雷射筆 / 滑鼠模式感應範圍（紅框）的倍率，越小手移動越少"
                             f"（預設沿用上次，第一次是 {config.POINTER_SCALE}，也可在預覽視窗按 - / +）")
    parser.add_argument("--pinch", type=float, default=None,
                        help=f"滑鼠模式手指多近才算捏到，越小要捏越緊（預設沿用上次，第一次是 {config.PINCH_ON}，也可在預覽視窗按 [ / ]）")
    return parser.parse_args(argv)


class HandTracker:
    """開攝影機 + MediaPipe Hand Landmarker，每次 read() 回傳一幀與偵測到的手。"""

    def __init__(self, camera: int, num_hands: int):
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(ensure_model())),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=num_hands,
            min_hand_detection_confidence=config.MIN_DETECTION_CONFIDENCE,
            min_hand_presence_confidence=config.MIN_PRESENCE_CONFIDENCE,
            min_tracking_confidence=config.MIN_TRACKING_CONFIDENCE,
        )
        self.cap = cv2.VideoCapture(camera, cv2.CAP_DSHOW if IS_WINDOWS else cv2.CAP_ANY)
        if not self.cap.isOpened():
            sys.exit(f"無法開啟攝影機 {camera}")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)
        self.landmarker = vision.HandLandmarker.create_from_options(options)
        self._start = time.monotonic()
        self._last_ts = -1

    def read(self):
        """回傳 (鏡像後的畫面, 每隻手的關節, 每隻手的左右)；攝影機讀不到時回傳 None。"""
        ok, frame = self.cap.read()
        if not ok:
            return None
        frame = cv2.flip(frame, 1)  # 鏡像，讓畫面像照鏡子
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        ts = max(int((time.monotonic() - self._start) * 1000), self._last_ts + 1)  # VIDEO 模式時間戳要遞增
        self._last_ts = ts
        result = self.landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
        hands = result.hand_landmarks or []
        labels = [h[0].category_name if h else None for h in (result.handedness or [])]
        labels += [None] * (len(hands) - len(labels))
        return frame, hands, labels

    def close(self) -> None:
        self.landmarker.close()
        self.cap.release()


class PreviewWindow:
    """預覽視窗：顯示畫面、處理按鈕與鍵盤。"""

    def __init__(self, ctrl: Controller, size: tuple[int, int] = (config.PREVIEW_WIDTH, config.PREVIEW_HEIGHT)):
        self.ctrl = ctrl
        self.focus = FocusKeeper(ui.WINDOW_TITLE)
        self._frame_w = config.CAMERA_WIDTH
        self._topmost_set = False
        self._quit = False  # 點了 Quit 按鈕
        disable_ime()  # 中文輸入法會攔走快捷鍵
        # WINDOW_NORMAL：可以用滑鼠拖拉邊角調整大小；按鈕點擊座標 OpenCV 會換算回畫面座標
        cv2.namedWindow(ui.WINDOW_TITLE, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(ui.WINDOW_TITLE, *size)
        self._size = size
        cv2.setMouseCallback(ui.WINDOW_TITLE, self._on_mouse)

    def size(self) -> tuple[int, int]:
        """目前視窗大小；縮到最小時回傳縮小前的大小。"""
        try:
            _, _, w, h = cv2.getWindowImageRect(ui.WINDOW_TITLE)
        except cv2.error:  # 視窗已經關掉
            w = h = 0
        if w >= 200 and h >= 200:
            self._size = (w, h)
        return self._size

    def _switch_app(self, app: str) -> None:
        self.ctrl.set_app(app)
        self.focus.restore()  # 把焦點還給簡報，按鍵才送得過去

    def _on_mouse(self, event, x, y, flags, param) -> None:
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        name = ui.button_at(x, y, self._frame_w)
        if name == ui.QUIT:
            self._quit = True
        elif name == ui.MOUSE:
            self.ctrl.set_mouse_mode(not self.ctrl.mouse_mode)
            self.focus.restore()
        elif name == ui.RESET:
            self.ctrl.reset_settings()
            self.focus.restore()
        elif name == ui.CALIB:
            self.ctrl.toggle_calibration()
            self.focus.restore()
        elif name in (ui.AREA_DOWN, ui.AREA_UP):
            self.ctrl.cursor.change_scale(-1 if name == ui.AREA_DOWN else 1)
            self.focus.restore()
        elif name in (ui.PINCH_DOWN, ui.PINCH_UP):
            self.ctrl.mouse.change_pinch(-1 if name == ui.PINCH_DOWN else 1)
            self.focus.restore()
        elif name:
            self._switch_app(name)

    def show(self, frame, hands, active, lock: HandLock, fps: float) -> bool:
        """畫出這一幀並處理按鍵；回傳 False 表示使用者要離開。"""
        self.focus.track()
        self._frame_w = frame.shape[1]
        ui.draw(frame, hands, active, lock, self.ctrl, fps)
        cv2.imshow(ui.WINDOW_TITLE, frame)
        if not self._topmost_set:
            # 讓預覽視窗浮在全螢幕放映上面，放映時也看得到狀態
            cv2.setWindowProperty(ui.WINDOW_TITLE, cv2.WND_PROP_TOPMOST, 1)
            self._topmost_set = True
        keep_running = self._handle_key(cv2.waitKey(1) & 0xFF)  # waitKey 期間才會處理滑鼠點擊
        return keep_running and not self._quit

    def _handle_key(self, key: int) -> bool:
        apps = list(PROFILES)
        if key in (ord("q"), 27):
            return False
        if ord("1") <= key < ord("1") + len(apps):
            self._switch_app(apps[key - ord("1")])
        elif key == ord("-"):
            self.ctrl.cursor.change_scale(-1)
        elif key in (ord("+"), ord("=")):
            self.ctrl.cursor.change_scale(+1)
        elif key == ord("["):
            self.ctrl.mouse.change_pinch(-1)
        elif key == ord("]"):
            self.ctrl.mouse.change_pinch(+1)
        elif key == ord("m"):
            self.ctrl.set_mouse_mode(not self.ctrl.mouse_mode)
            self.focus.restore()
        elif key == ord("r"):
            self.ctrl.reset_settings()
        elif key == ord("c"):
            self.ctrl.toggle_calibration()
        elif key == ord("s"):
            self.ctrl.toggle_presenting()
        elif key == ord(" "):
            self.ctrl.toggle_pause()
        return True


def print_help(ctrl: Controller, lock: HandLock, preview: bool) -> None:
    if lock.enabled:
        print("請先對鏡頭比 OK 👌 約 1 秒，鎖定要用來控制的手。之後換手也是比 OK。")
    print(f"Air Deck 啟動（{ctrl.profile.name} 版本）。請點一下簡報視窗讓它取得焦點。")
    if preview:
        buttons = " / ".join(p.button for p in PROFILES.values())
        keys = " / ".join(str(i + 1) for i in range(len(PROFILES)))
        print(f"預覽視窗：點右上角 {buttons} 按鈕或按 {keys} 切換版本，點 Quit 或按 q/Esc 離開，"
              "空白鍵 暫停/恢復，s 切換放映/編輯模式，m 或 Mouse 按鈕切換滑鼠模式。")
        print("滑鼠模式也可以用手勢切換：張開手掌停住約 1.5 秒（離開時五指要撐開）。"
              "拇指捏食指 = 左鍵，捏著移動 = 拖移；拇指捏中指 = 右鍵，捏著上下移動 = 捲動；比 YA = 游標停住，可以把手移回來。"
              "右上角 Area - / + 微調感應範圍（紅框），Pinch - / + 調整要捏多緊才算點擊，Reset（或 r）恢復預設，Calib（或 c）依你的手校正捏合。")
    else:
        print("按 Ctrl+C 離開。")


def current_settings(ctrl: Controller, size: tuple[int, int]) -> Settings:
    return Settings(app=ctrl.app, pointer_scale=ctrl.cursor.scale, pinch=ctrl.mouse.pinch_on,
                    index_apart=ctrl.mouse.index_apart_min,
                    window_w=size[0], window_h=size[1])


def main(argv: list[str] | None = None) -> None:
    # 輸出導到檔案時，中文 Windows 預設編碼（cp950）印不出 👌 之類的字，統一用 UTF-8
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    args = parse_args(argv)
    set_dpi_aware()
    store = SettingsStore()
    saved = store.load()  # 上次的設定；命令列有指定的以命令列為準

    ctrl = Controller(KeyboardMouse(dry_run=args.dry_run), app=args.app or saved.app,
                      swap_swipe=args.swap_swipe, swipe_scale=args.swipe_sensitivity,
                      pointer_scale=saved.pointer_scale if args.pointer_scale is None else args.pointer_scale,
                      pinch_on=saved.pinch if args.pinch is None else args.pinch,
                      index_apart=saved.index_apart)
    lock = HandLock(enabled=not args.no_lock)
    tracker = HandTracker(args.camera, num_hands=1 if args.no_lock else max(args.max_hands, 1))
    preview = None if args.no_preview else PreviewWindow(ctrl, (saved.window_w, saved.window_h))
    size = (saved.window_w, saved.window_h)
    print_help(ctrl, lock, preview is not None)

    fps, prev, last_hint = 0.0, time.time(), 0.0
    try:
        while (read := tracker.read()) is not None:
            frame, hands, labels = read
            now = time.time()

            active = lock.update(hands, labels, now)
            if hands and lock.enabled and not lock.locked and now - last_hint > 5:
                print("看到手了，但還沒鎖定：請比 OK 👌 停住約 1 秒")
                last_hint = now
            if lock.just_switched:
                ctrl.reset_hand()  # 換手時清掉上一隻手的手勢狀態
            ctrl.update(hands[active] if active is not None else None, now)

            fps = 0.9 * fps + 0.1 * (1 / max(now - prev, 1e-6))
            prev = now
            if preview and not preview.show(frame, hands, active, lock, fps):
                break
            size = preview.size() if preview else size
            store.save(current_settings(ctrl, size), now)
    except KeyboardInterrupt:
        pass
    finally:
        store.save(current_settings(ctrl, size))
        ctrl.shutdown()  # 拖移中結束程式時放開左鍵
        tracker.close()
        cv2.destroyAllWindows()
