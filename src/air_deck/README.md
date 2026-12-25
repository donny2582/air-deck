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
  │  mouse_mode.py  MouseMode.update() 滑鼠模式開著時改由這裡處理（點擊、拖移、捲動）
  │  cursor.py  Cursor.move()          手的位置 → 螢幕位置（紅框、平滑）
  ▼
動作（上一頁、開始放映、開雷射筆、左鍵點擊…）
  │  apps.py  AppProfile               依目前版本（PPT / Slides / PDF）查出按鍵
  │  output.py  KeyboardMouse.send()   真的按下按鍵 / 移動滑鼠
  ▼
預覽視窗
     ui.py  draw()                     畫骨架、狀態文字、版本按鈕
```

模組之間的依賴是單向的，底層不知道上層存在：

```
config ← gestures ← hand_lock
                  ← cursor ← mouse_mode ↘
       ← winapi ← apps ←──── controller ← ui ← app
         output ──────────────────────────────↗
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
| 預覽視窗 | `PREVIEW_WIDTH/HEIGHT` | 預覽視窗一開始的大小（之後可以拖拉調整） |
| 手勢 | `STABLE_FRAMES` | 同一手勢要連續幾幀才算數（防抖動） |
| | `HOLD_SECONDS`、`POINT_HOLD_SECONDS` | 比讚 / 握拳、食指朝上下要停住多久 |
| | `HOLD_MAX_MOVE` | 「停住」時手可以晃動的範圍 |
| | `ACTION_COOLDOWN` | 同一個動作兩次之間的最短間隔 |
| | `THUMB_UP_MIN`、`OK_TOUCH_MAX`、`TWO_TOGETHER_MAX`、`TWO_SPREAD_MIN`、`POINT_*` | 各手勢的判斷門檻 |
| 揮手 | `SWIPE_*` | 揮多遠、多快才算、反方向冷卻時間 |
| 鎖定手 | `LOCK_*` | 比 OK 多久鎖定、追蹤距離、消失多久解除 |
| 紅框（雷射筆 / 滑鼠模式共用） | `POINTER_PALMS`、`POINTER_SCALE*` | 紅框寬度 = 手掌長 × `POINTER_PALMS` × 倍率；倍率可用 `-` / `+`、`--pointer-scale` 調整，有上下限 |
| | `POINTER_BOX_MIN/MAX`、`POINTER_CENTER_Y` | 紅框寬高的上下限、紅框中心高度（略偏上，手往下時手腕不出畫面） |
| | `DEFAULT_HAND_SIZE`、`HAND_SIZE_SMOOTH`、`PALM_WIDTH_RATIO` | 還沒看到手時假設的手掌大小、手掌大小的平滑係數、手掌寬換算成長度的比例 |
| | `POINTER_OVERSHOOT` | 手離紅框邊緣多近時，游標就到螢幕邊緣 |
| 游標平滑 | `CURSOR_MIN_CUTOFF` | 手幾乎不動時多穩（越小越不抖，微調時越慢） |
| | `CURSOR_BETA`、`CURSOR_SPEED_CUTOFF` | 手動得快時多跟手（越大越跟手，越抖） |
| | `CURSOR_GAIN_*`、`CURSOR_CATCH_UP_SPEED` | 停住後再移動時，用多大的加減速補回手與游標的差距 |
| | `GLIDE_SECONDS`、`GLIDE_HZ` | 攝影機兩幀之間，游標滑過去的時間與每秒更新次數 |
| 滑鼠模式 | `MOUSE_TOGGLE_SECONDS`、`SPREAD_ANGLE` | 張開手掌停住多久切換；離開時食指與小指要撐開幾度 |
| | `PINCH_ON`、`PINCH_OFF` | 拇指尖與指尖多近算捏到、多遠算放開（兩個門檻避免閃爍連點）；`[` / `]`、`--pinch` 調整時三個門檻一起移動 |
| | `PINCH_ARM` | 手指要張開到多遠，才可以再捏下一次 |
| | `PINCH_MARGIN`、`PINCH_UNSURE_FRAMES` | 食指、中指距離差多少才能馬上確定是哪根；不確定時最多看幾幀 |
| | `INDEX_APART` | 捏中指時食指要離拇指、中指多遠才算 |
| | `PINCH_REACH_ON/OFF` | 指尖要伸出指根多少（跟握拳區分） |
| | `AIM_START`、`AIM_FULL`、`AIM_SPEED`、`AIM_ADAPT_SECONDS` | 準備捏時游標放慢：手指彎多少開始慢、多少最慢、最慢幾倍速、多久適應放鬆的手形 |
| | `YA_FRAMES`、`YA_MIN_HOLD` | YA 要連續幾幀才算、停住多久以上收回時才鎖住點擊 |
| | `YA_CLICK_LOCK_SECONDS` | 收回 YA 後幾秒內不能點擊（防止收手時誤觸） |
| | `YA_SPREAD`、`FIST_CLOSING` | 比 YA 停住游標時兩指要張開多少；手指縮多快算正在握起來（先不判定點擊） |
| | `MOVE_START` | 捏著移動多少才從點擊變成拖移 / 捲動 |
| | `RELEASE_FRAMES_MOVING`、`LOST_GRACE` | 拖移中要連續幾幀放開才算放開、手沒偵測到幾秒內當作沒事 |
| | `REWIND_SECONDS`、`REWIND_MAX`、`SETTLE_SECONDS` | 捏下去時修正偏移、放開後停一下（點得準、點兩下在同一點） |
| | `SCROLL_PALMS`、`SCROLL_UNIT` | 捏著移動多少捲一格、每次最少送幾格 |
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
| `real_dist(a, b)` | 校正畫面寬高比的距離（單位 = 畫面高度）；下面幾個都用它 |
| `hand_scale(lm)` | 手掌大小：手掌長與手掌寬取大的，手前傾或側轉時比較穩 |
| `knuckles(lm)` | 四個指根的平均位置，代表「手在哪裡」，滑鼠模式的游標跟著它 |
| `touch_ratio(lm, tip)` | 拇指尖到食指尖（8）/ 中指尖（12）的距離 / 手掌大小，判斷有沒有捏到 |
| `index_apart(lm)` | 食指尖離拇指尖、中指尖多遠（取近的） |
| `finger_reach(lm, tip)` | 指尖伸出指根多少：捏合時 > 1，握拳時 < 1 |
| `is_ya(lm, holding)` | 食指、中指伸直張開，其他彎著；滑鼠模式停住游標用 |
| `fingers_spread(lm)` | 五指是否用力撐開（離開滑鼠模式用），放鬆張開不算 |

### `hand_lock.py` — 鎖定一隻手
畫面裡可能有好幾隻手（例如台下觀眾），這裡負責只跟著「比過 OK 的那隻」。

| 名稱 | 功能 |
|---|---|
| `HandLock(enabled)` | `enabled=False`（`--no-lock`）時直接用第一隻手 |
| `update(hands, labels, now)` | **每幀呼叫**，回傳要控制的那隻手在 `hands` 裡的編號，沒有就回傳 `None` |
| `_check_ok_sign()` | 有手比 OK 停住 `LOCK_HOLD_SECONDS` 秒 → 鎖定它（或換成它） |
| `_follow()` | 已鎖定時，找離上次位置最近的手；左右手不同會加距離懲罰；消失太久就解除 |
| `ok_progress(now)` | 比 OK 的進度 0~1，預覽畫面畫進度條用；已經鎖定的手固定是 0 |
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

**判斷順序**（前面的成立就不往下看，所以不同模式的手勢不會同時作用）
1. **張開手掌停住 1.5 秒**：切換滑鼠模式，任何時候都有效。滑鼠模式中手放鬆張開很自然，所以離開時要五指撐開（`fingers_spread`）。
2. **滑鼠模式中**：整隻手交給 `MouseMode` 處理，下面的簡報手勢全部不看。
3. **編輯**：只認「比讚停住 → 開始放映」，其他手勢都不理，避免編輯時誤觸。
4. **放映中**：食指朝上下、揮手換頁；握拳結束；兩指併攏開雷射筆、YA 關雷射筆。

**放映狀態怎麼決定**：PowerPoint 會自動偵測放映視窗；另外自己記一個 `manual_presenting`（比讚 → True、握拳 → False、按 `s` 切換）。兩者任一為真就算放映中。

| 名稱 | 功能 |
|---|---|
| `Controller(output, app, swap_swipe, swipe_scale, pointer_scale)` | 建立控制器 |
| `update(lm, now)` | **每幀呼叫的主邏輯**；`lm` 為 `None` 代表沒看到手 |
| `_update_stable(g)` | 同手勢連續 `STABLE_FRAMES` 幀才更新 `stable`，防止抖動 |
| `track_hold(...)` | 某手勢在原地停住夠久就回傳 True，每比一次只觸發一次 |
| `hold_progress(now)` | 停住的進度 0~1，預覽畫面畫進度條用 |
| `detect_swipe(now)` | 看最近 `SWIPE_WINDOW` 秒的手掌軌跡，判斷有沒有左右揮手 |
| `fire(name, keys)` | 觸發動作：檢查冷卻、印出訊息、送按鍵 |
| `turn_page(PREV / NEXT)` | 換頁（不受同類冷卻限制，可以連續翻） |
| `set_pointer(on)` | 開 / 關雷射筆 |
| `refresh_presenting(now)` | 每 `PRESENTING_CHECK_INTERVAL` 秒更新一次放映狀態 |
| `set_app(app)` | 切換版本；雷射筆開著會先用舊版本的按鍵關掉 |
| `set_mouse_mode(on)` | 開 / 關滑鼠模式；開啟時先關雷射筆、清掉揮手軌跡，關閉時放開按住的左鍵 |
| `toggle_presenting()` / `toggle_pause()` | 預覽視窗的 `s` 鍵、空白鍵（暫停時也會放開左鍵） |
| `reset_hand()` | 手消失或換手時，清掉手勢狀態並放開左鍵（滑鼠模式中短暫不見時先不清，見 `tolerate_lost`） |
| `reset_settings()` | `Reset` 按鈕 / `r` 鍵：紅框、捏合鬆緊回預設，游標重新對準紅框 |
| `shutdown()` | 程式結束前呼叫，確保沒有按住的滑鼠鍵 |
| `mouse_mode` / `mouse` / `cursor` | 是否在滑鼠模式、`MouseMode` 物件、`Cursor` 物件（雷射筆與滑鼠模式共用） |
| `profile` | 目前版本的 `AppProfile` |

### `output.py` — 送按鍵、移動滑鼠
| 名稱 | 功能 |
|---|---|
| `KeyboardMouse(dry_run)` | 用 pyautogui 送按鍵、pynput 移動滑鼠；`--dry-run` 時什麼都不送 |
| `send(keys)` | 一個鍵就 `press`，多個就當組合鍵 `hotkey` |
| `move_mouse(nx, ny)` | 依螢幕比例 0~1 移動游標（由 `Glider` 平順滑過去） |
| `click(button)` | 點一下左鍵 / 右鍵（`"left"` / `"right"`） |
| `mouse_down()` / `mouse_up()` | 按下 / 放開左鍵 |
| `scroll(steps)` | 捲動滾輪，正數往上、負數往下；可以不到一格 |
| `Glider` | 背景執行緒：在攝影機兩幀之間每秒更新 `GLIDE_HZ` 次游標。`to()` 設定目標、`finish()` 立刻到達（按滑鼠鍵之前呼叫）。到達後就停，不會搶真的滑鼠 |

### `cursor.py` — 游標
把手的位置變成平順、不跳動的螢幕位置，雷射筆和滑鼠模式共用。

| 名稱 | 功能 |
|---|---|
| `Cursor.box()` | 紅框位置：大小 = 手掌大小 × `POINTER_PALMS` × 倍率，高度照螢幕比例 |
| `change_scale(step)` | 預覽視窗 `-` / `+`：調整紅框倍率 |
| `update_hand_size(lm)` | 每幀慢慢跟上手掌大小；捏著時 `Controller` 不會呼叫，紅框才不會突然變 |
| `move(x, y, now, speed)` | 手移到這裡，游標跟著走；`speed` < 1 時放慢 |
| `hold()` | 游標停住；下一次 `move()` 從原地接著走，不會跳 |
| `rewind(now)` | 回到手指開始捏之前的位置並停住（只修正小偏移） |
| `reset()` | 重新開始，下一次 `move()` 直接到手對應的位置 |
| `OneEuro` | One Euro 濾波：慢的時候穩、快的時候跟手 |

**停住後為什麼還到得了邊角**：捲動時手會移動、游標不動，兩者就有差距。之後移動時，`_advance()` 讓「游標離螢幕邊緣的距離」和「手離紅框邊緣的距離」同時走完，差距會在移動途中自然消失；手幾乎不動時不補，所以游標不會自己飄。

### `mouse_mode.py` — 滑鼠模式
滑鼠模式開著時，`Controller` 把每一幀的手交給這裡。只有兩種捏合，捏著移動就是第二種功能：

| | 捏一下放開 | 捏著移動 |
|---|---|---|
| 拇指 + 食指 | 左鍵 | 拖移 |
| 拇指 + 中指 | 右鍵 | 上下 = 捲動 |

比 YA 時游標停住（`holding`），放開後從原地接著走，之後 `Cursor.relative` 為 True：一比一移動，不再補手與游標的差距。

一次捏合的流程：

```
張開（armed） → 捏到 → 移動超過 MOVE_START？ ─ 否 → 放開 = 點擊
                 │                            └ 是 → 拖移 / 捲動 → 放開 = 結束
                 └ 食指：這時就按下左鍵；中指：等放開或移動才知道
```

| 名稱 | 功能 |
|---|---|
| `MouseMode(output, cursor)` | `cursor` 是 `Controller` 建立的 `Cursor` |
| `update(lm, leaving, now)` | **每幀呼叫**；`leaving` = 五指正撐開準備離開，游標停住 |
| `_update_speed(lm, dt)` | 食指或中指比平常放鬆時更靠近拇指（準備捏）就放慢游標 |
| `_pick_finger(lm)` | 剛捏到哪根手指。要先張開過才算；兩根都很近時多看幾幀，選比較近的 |
| `change_pinch(step)` | 預覽視窗 `[` / `]`：調整要捏多緊才算 |
| `_confirm(finger)` | 捏中指時確認食指有分開；食指也貼著拇指就改成左鍵 |
| `_on_press()` / `_on_hold()` / `_on_release()` | 捏下去、捏著、放開時做的事 |
| `tolerate_lost(now)` | 手剛不見（`LOST_GRACE` 內）回傳 True，先維持原狀，拖移才不會斷 |
| `release()` | 左鍵按著就放開，並清掉狀態；手不見、關模式、暫停、結束時都會呼叫 |
| `pinching` / `finger` / `state` | 是否捏著、捏著哪根手指、目前狀態 `MOVE` / `HOLD` / `WAIT` / `AIM` / `LEFT` / `DRAG` / `RIGHT` / `SCROLL` |
| `last_action_t` | 上次動作的時間，預覽畫面顯示 `ACTION!` 用 |

### `calibration.py` — 手勢校正
| 名稱 | 功能 |
|---|---|
| `Calibration.update(lm, now)` | 校正中每幀呼叫：放鬆 → 假裝捏 → 捏食指 → 捏中指 → 完成；手形不對就重新計時 |
| `title` / `hint` / `progress` | 預覽畫面顯示的提示、哪裡不對、進度 |
| `solve(...)` | 由量到的距離算出 `Result(pinch, apart)`；分不清楚時回傳 None，會請使用者重做 |

校正由 `Controller.toggle_calibration()` 開始 / 取消，期間 `update()` 不處理任何手勢。參數是 `config.py` 的 `CALIB_*`。

### `settings.py` — 自動記憶
| 名稱 | 功能 |
|---|---|
| `Settings` | 會記住的值：版本、紅框倍率、捏合鬆緊、食指分開距離、預覽視窗大小。要多記一個值就加一個欄位，並在 `_valid()` 檢查範圍、在 `app.py` 的 `current_settings()` 填入 |
| `SettingsStore.load()` | 讀取上次的設定；檔案壞掉或值不合理就用預設值 |
| `SettingsStore.save(current, now)` | 有改變才寫檔，每秒最多一次；跟預設值一樣的不存 |
| `default_path()` | `%APPDATA%\AirDeck\settings.json`，環境變數 `AIR_DECK_SETTINGS` 可以改（測試用） |

### `winapi.py` — Windows 專用功能
在其他作業系統上呼叫不會出錯，只是什麼都不做。

| 名稱 | 功能 |
|---|---|
| `set_dpi_aware()` | 讓游標座標對應實際解析度，不受 Windows 顯示縮放影響 |
| `powerpoint_presenting()` | 找 PowerPoint 放映視窗（class `screenClass`）判斷是否在放映 |
| `disable_ime()` | 關掉 Air Deck 視窗的中文輸入法，否則快捷鍵會被注音等輸入法攔走 |
| `FocusKeeper` | 記住上一個「不是預覽視窗」的前景視窗；點了預覽視窗的按鈕後，用 `restore()` 把焦點還給簡報，按鍵才送得過去 |

### `model.py` — 手部模型
`ensure_model()`：模型不存在就從 `config.MODEL_URL` 下載到 `models/`，回傳檔案路徑。

### `ui.py` — 預覽視窗畫面
OpenCV 的字型不支援中文，所以除了校正畫面（用 Pillow 畫）以外都是英文，中文訊息印在終端機。

| 名稱 | 功能 |
|---|---|
| `WINDOW_TITLE` | 預覽視窗標題 `Air Deck` |
| `button_rects(w)` | 右上角版本按鈕的位置，依 `PROFILES` 自動排列 |
| `quit_rect(w)` | 紅色 `Quit` 結束按鈕的位置（版本按鈕下面一排、靠右） |
| `mouse_rect(w)` | `Mouse` 滑鼠模式按鈕的位置（`Quit` 左邊） |
| `reset_rect(w)` | `Reset` 恢復預設按鈕的位置（`Mouse` 左邊） |
| `calib_rect(w)`、`draw_calibration()` | `Calib` 按鈕的位置、校正畫面 |
| `put_chinese()` | 用微軟正黑體在畫面上畫中文 |
| `adjust_rects(w)` | `Area`（紅框大小）、`Pinch`（捏合鬆緊）的 - / + 按鈕位置 |
| `button_at(x, y, w)` | 滑鼠點到哪個按鈕：版本按鈕回傳版本代號，另外有 `MOUSE`、`QUIT` |
| `draw_buttons()` | 畫按鈕：目前的版本是綠色，`Mouse` 開啟時是藍色，`Quit` 是紅色 |
| `draw_hand()` | 畫手部骨架：被鎖定的手是橘色，其他是灰色 |
| `draw_pinch()` | 滑鼠模式捏到時在指尖畫圓點：食指藍色、中指橘色 |
| `draw()` | **每幀呼叫**：畫按鈕、骨架、左上狀態文字（滑鼠模式時顯示 `MOUSE (MOVE/HOLD/WAIT/AIM/LEFT/DRAG/RIGHT/SCROLL)`）、左下停住進度、右下鎖定狀態、雷射筆 / 滑鼠模式紅框（跟著手的大小變，`FPS` 後面顯示倍率 `Area x1.5`）、`ACTION!` 提示 |

### `app.py` — 程式進入點與主迴圈
| 名稱 | 功能 |
|---|---|
| `parse_args()` | 命令列參數：`--app`、`--camera`、`--swap-swipe`、`--swipe-sensitivity`、`--dry-run`、`--no-preview`、`--no-lock`、`--max-hands`、`--pointer-scale`、`--pinch` |
| `HandTracker` | 開攝影機與 MediaPipe；`read()` 回傳（畫面、每隻手的關節、左右手） |
| `PreviewWindow` | 預覽視窗（可拖拉調整大小，OpenCV 會把點擊座標換算回原畫面）：顯示畫面、處理滑鼠點按鈕（版本切換、`Mouse`、`Quit` 結束）、鍵盤（`1`/`2`/`3` 切版本、`m` 滑鼠模式、`-`/`+` 紅框倍率、`[`/`]` 捏合鬆緊、`s` 切模式、空白鍵暫停、`q`/`Esc` 離開），並維持視窗浮在最上層 |
| `print_help()` | 啟動時在終端機印出操作說明 |
| `main()` | 把上面全部串起來的主迴圈；結束時呼叫 `ctrl.shutdown()` 放開滑鼠鍵 |

---

## 常見修改

| 想做的事 | 要改的地方 |
|---|---|
| 調整靈敏度、停住時間、揮手距離 | `config.py` |
| 改某個版本的按鍵 | `apps.py` 的 `PROFILES` |
| 支援新的簡報軟體 | `apps.py` 的 `PROFILES` 加一筆 `AppProfile`（按鈕與數字鍵會自動增加） |
| 新增一種手勢 | `gestures.py`：加進 `Gesture`、在 `classify()` 判斷；`controller.py`：在 `update()` 決定它做什麼（注意判斷順序，避免跟滑鼠模式或其他手勢衝突） |
| 調整滑鼠模式的手感 | `config.py` 的滑鼠模式區塊（捏合）與平滑區塊（游標）；行為在 `mouse_mode.py`、`cursor.py` |
| 改預覽畫面 | `ui.py` |
| 加命令列參數 | `app.py` 的 `parse_args()`，再傳給需要的物件 |

改完跑測試（不需要攝影機）：

```powershell
uv run pytest
```
