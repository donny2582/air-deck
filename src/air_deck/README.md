# air_deck 程式說明

這個資料夾是 Air Deck 的程式本體。根目錄的 `main.py` 只負責啟動，實際的工作都在這裡。

## 整體流程

每一幀（約 1/30 秒）依序經過：

```
攝影機畫面
  │  app.py  HandTracker.read()        讀一幀、鏡像、交給 MediaPipe 找手
  ▼
21 個手部關節（可能有好幾隻手）
  │  hand_lock.py  HandLock.update()   挑出「被鎖定的那隻手」
  ▼
一隻手的關節
  │  gestures.py  classify()           判斷是什麼手勢（比讚、握拳、食指朝上…）
  │  controller.py  Controller.update() 決定要不要觸發動作（停住夠久？揮手？）
  ▼
動作（上一頁、開始放映、開雷射筆…）
  │  apps.py  AppProfile               依目前版本（PPT / Slides / PDF）查出按鍵
  │  output.py  KeyboardMouse.send()   真的按下按鍵 / 移動滑鼠
  ▼
預覽視窗
     ui.py  draw()                     畫骨架、狀態文字、版本按鈕
```

模組之間的依賴是單向的，底層不知道上層存在：

```
config ← gestures ← hand_lock
       ← winapi ← apps ← controller ← ui ← app
         output ─────────────────────────↗
```

---

## 各檔案

### `__init__.py`
套件說明與版本號 `__version__`。

### `__main__.py`
讓 `python -m air_deck` 可以啟動，內容只有呼叫 `app.main()`。

### `config.py` — 可調參數
**只想調整靈敏度時，只要改這個檔案。** 全部都是常數，沒有任何邏輯。

| 分類 | 參數 | 作用 |
|---|---|---|
| 模型 | `MODEL_URL`、`MODEL_PATH`、`FROZEN` | 手部模型的下載網址與存放位置（專案根目錄的 `models/`；打包成 exe 時 `FROZEN` 為 True，改讀包在 exe 裡的模型） |
| 攝影機 | `CAMERA_WIDTH/HEIGHT`、`MIN_*_CONFIDENCE` | 解析度、MediaPipe 偵測門檻 |
| 手勢 | `STABLE_FRAMES` | 同一手勢要連續幾幀才算數（防抖動） |
| | `HOLD_SECONDS`、`POINT_HOLD_SECONDS` | 比讚 / 握拳、食指朝上下要停住多久 |
| | `HOLD_MAX_MOVE` | 「停住」時手可以晃動的範圍 |
| | `ACTION_COOLDOWN` | 同一個動作兩次之間的最短間隔 |
| | `THUMB_UP_MIN`、`OK_TOUCH_MAX`、`TWO_TOGETHER_MAX`、`TWO_SPREAD_MIN`、`POINT_*` | 各手勢的判斷門檻 |
| 揮手 | `SWIPE_*` | 揮多遠、多快才算、反方向冷卻時間 |
| 鎖定手 | `LOCK_*` | 比 OK 多久鎖定、追蹤距離、消失多久解除 |
| 雷射筆 | `POINTER_MARGIN`、`POINTER_SMOOTH` | 手的活動範圍對應全螢幕、游標平滑度 |
| 放映 | `PRESENTING_CHECK_INTERVAL` | 多久偵測一次 PowerPoint 是否在放映 |

### `gestures.py` — 手勢判斷
把 MediaPipe 的 21 個關節變成手勢名稱。**只做數學計算**，不碰攝影機、鍵盤、視窗，所以最容易測試。

關節編號：0 是手腕；1–4 拇指；5–8 食指；9–12 中指；13–16 無名指；17–20 小指。座標是畫面比例 0~1，y 往下變大。

| 名稱 | 功能 |
|---|---|
| `Gesture` | 所有手勢的列舉：`NONE`、`OPEN`、`FIST`、`THUMBS_UP`、`INDEX_UP`、`INDEX_DOWN`、`TWO_TOGETHER`（兩指併攏）、`YA`（兩指張開） |
| `dist(a, b)` | 兩個關節的距離 |
| `palm_size(lm)` | 手腕到中指根部的距離，當作「一個手掌長」，讓判斷不受手離鏡頭遠近影響 |
| `palm_center(lm)` | 手掌中心座標，用來判斷手有沒有移動 |
| `finger_states(lm)` | 五根手指各自是否伸直（指尖比中間關節離手腕遠就算伸直） |
| `four_fingers_open(lm)` | 四指（不含拇指）都伸直，揮手用 |
| `classify(lm)` | **主要函式**：回傳這一幀是哪個 `Gesture` |
| `is_ok_sign(lm)` | 是否比 OK 👌（拇指尖碰食指尖，其他三指伸直），鎖定手用 |

### `hand_lock.py` — 鎖定一隻手
畫面裡可能有好幾隻手（例如台下觀眾），這裡負責只跟著「比過 OK 的那隻」。

| 名稱 | 功能 |
|---|---|
| `HandLock(enabled)` | `enabled=False`（`--no-lock`）時直接用第一隻手 |
| `update(hands, labels, now)` | **每幀呼叫**，回傳要控制的那隻手在 `hands` 裡的編號，沒有就回傳 `None` |
| `_check_ok_sign()` | 有手比 OK 停住 `LOCK_HOLD_SECONDS` 秒 → 鎖定它（或換成它） |
| `_follow()` | 已鎖定時，找離上次位置最近的手；左右手不同會加距離懲罰；消失太久就解除 |
| `ok_progress(now)` | 比 OK 的進度 0~1，預覽畫面畫進度條用 |
| `just_switched` | 這一幀剛換手，主迴圈會據此清掉舊手的手勢狀態 |

### `apps.py` — 各簡報軟體的按鍵
| 名稱 | 功能 |
|---|---|
| `AppProfile` | 一個版本的設定：代號、名稱、按鈕文字，以及 `start` / `end` / `prev` / `next` / `pointer_on` / `pointer_off` 六組按鍵，和 `detect_presenting`（能不能自動偵測放映） |
| `PROFILES` | 目前的三個版本，**順序就是預覽視窗按鈕和 1 / 2 / 3 鍵的順序** |
| `DEFAULT_APP` | 預設版本（`ppt`） |

| 版本 | 開始 | 結束 | 上 / 下一頁 | 雷射筆 開 / 關 | 自動偵測放映 |
|---|---|---|---|---|---|
| `ppt` PowerPoint | F5 | Esc | ↑ / ↓ | Ctrl+L / Ctrl+A | 有 |
| `slides` Google 簡報 | Ctrl+F5 | Esc | ↑ / ↓ | L / L | 無 |
| `pdf` 瀏覽器 PDF | F11 | F11 | PageUp / PageDown | 不送按鍵 | 無 |

按鍵名稱用 pyautogui 的寫法；tuple 有多個就是組合鍵，空的 `()` 代表不送按鍵。

### `controller.py` — 手勢 → 動作（核心狀態機）
決定「現在這個手勢要不要觸發動作」。它不直接碰鍵盤，而是透過傳進來的 `output` 送按鍵，所以測試時可以換成假的輸出。

**兩種模式**
- **編輯**：只認「比讚停住 → 開始放映」，其他手勢都不理，避免編輯時誤觸。
- **放映中**：食指朝上下、揮手換頁；握拳結束；兩指併攏開雷射筆、YA 關雷射筆。

**放映狀態怎麼決定**：PowerPoint 會自動偵測放映視窗；另外自己記一個 `manual_presenting`（比讚 → True、握拳 → False、按 `s` 切換）。兩者任一為真就算放映中。

| 名稱 | 功能 |
|---|---|
| `Controller(output, app, swap_swipe, swipe_scale)` | 建立控制器 |
| `update(lm, now)` | **每幀呼叫的主邏輯**；`lm` 為 `None` 代表沒看到手 |
| `_update_stable(g)` | 同手勢連續 `STABLE_FRAMES` 幀才更新 `stable`，防止抖動 |
| `track_hold(...)` | 某手勢在原地停住夠久就回傳 True，每比一次只觸發一次 |
| `hold_progress(now)` | 停住的進度 0~1，預覽畫面畫進度條用 |
| `detect_swipe(now)` | 看最近 `SWIPE_WINDOW` 秒的手掌軌跡，判斷有沒有左右揮手 |
| `fire(name, keys)` | 觸發動作：檢查冷卻、印出訊息、送按鍵 |
| `turn_page(PREV / NEXT)` | 換頁（不受同類冷卻限制，可以連續翻） |
| `set_pointer(on)` | 開 / 關雷射筆 |
| `move_pointer(x, y)` | 雷射筆模式下，用指尖位置帶動滑鼠（含平滑） |
| `refresh_presenting(now)` | 每 `PRESENTING_CHECK_INTERVAL` 秒更新一次放映狀態 |
| `set_app(app)` | 切換版本；雷射筆開著會先用舊版本的按鍵關掉 |
| `toggle_presenting()` / `toggle_pause()` | 預覽視窗的 `s` 鍵、空白鍵 |
| `reset_hand()` | 手消失或換手時，清掉手勢狀態 |
| `profile` | 目前版本的 `AppProfile` |

### `output.py` — 送按鍵、移動滑鼠
| 名稱 | 功能 |
|---|---|
| `KeyboardMouse(dry_run)` | 用 pyautogui 送按鍵、pynput 移動滑鼠；`--dry-run` 時什麼都不送 |
| `send(keys)` | 一個鍵就 `press`，多個就當組合鍵 `hotkey` |
| `move_mouse(nx, ny)` | 依螢幕比例 0~1 移動游標 |

### `winapi.py` — Windows 專用功能
在其他作業系統上呼叫不會出錯，只是什麼都不做。

| 名稱 | 功能 |
|---|---|
| `set_dpi_aware()` | 讓游標座標對應實際解析度，不受 Windows 顯示縮放影響 |
| `powerpoint_presenting()` | 找 PowerPoint 放映視窗（class `screenClass`）判斷是否在放映 |
| `FocusKeeper` | 記住上一個「不是預覽視窗」的前景視窗；點了預覽視窗的按鈕後，用 `restore()` 把焦點還給簡報，按鍵才送得過去 |

### `model.py` — 手部模型
`ensure_model()`：模型不存在就從 `config.MODEL_URL` 下載到 `models/`，回傳檔案路徑。

### `ui.py` — 預覽視窗畫面
OpenCV 的字型不支援中文，所以畫面上只有英文，中文訊息印在終端機。

| 名稱 | 功能 |
|---|---|
| `WINDOW_TITLE` | 預覽視窗標題 `Air Deck` |
| `button_rects(w)` | 右上角版本按鈕的位置，依 `PROFILES` 自動排列 |
| `quit_rect(w)` | 紅色 `Quit` 結束按鈕的位置（版本按鈕下面一排、靠右） |
| `button_at(x, y, w)` | 滑鼠點到哪個按鈕：版本按鈕回傳版本代號，`Quit` 回傳 `QUIT` |
| `draw_buttons()` | 畫按鈕：目前的版本是綠色，`Quit` 是紅色 |
| `draw_hand()` | 畫手部骨架：被鎖定的手是橘色，其他是灰色 |
| `draw()` | **每幀呼叫**：畫按鈕、骨架、左上狀態文字、左下停住進度、右下鎖定狀態、雷射筆紅框、`ACTION!` 提示 |

### `app.py` — 程式進入點與主迴圈
| 名稱 | 功能 |
|---|---|
| `parse_args()` | 命令列參數：`--app`、`--camera`、`--swap-swipe`、`--swipe-sensitivity`、`--dry-run`、`--no-preview`、`--no-lock`、`--max-hands` |
| `HandTracker` | 開攝影機與 MediaPipe；`read()` 回傳（畫面、每隻手的關節、左右手） |
| `PreviewWindow` | 預覽視窗：顯示畫面、處理滑鼠點按鈕（版本切換、`Quit` 結束）、鍵盤（`1`/`2`/`3` 切版本、`s` 切模式、空白鍵暫停、`q`/`Esc` 離開），並維持視窗浮在最上層 |
| `print_help()` | 啟動時在終端機印出操作說明 |
| `main()` | 把上面全部串起來的主迴圈 |

---

## 常見修改

| 想做的事 | 要改的地方 |
|---|---|
| 調整靈敏度、停住時間、揮手距離 | `config.py` |
| 改某個版本的按鍵 | `apps.py` 的 `PROFILES` |
| 支援新的簡報軟體 | `apps.py` 的 `PROFILES` 加一筆 `AppProfile`（按鈕與數字鍵會自動增加） |
| 新增一種手勢 | `gestures.py`：加進 `Gesture`、在 `classify()` 判斷；`controller.py`：在 `update()` 決定它做什麼 |
| 改預覽畫面 | `ui.py` |
| 加命令列參數 | `app.py` 的 `parse_args()`，再傳給需要的物件 |

改完跑測試（不需要攝影機）：

```powershell
uv run pytest
```
