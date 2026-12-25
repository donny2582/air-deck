# Air Deck — 手勢控制 PowerPoint / Google 簡報 / PDF

用 Webcam（OpenCV）+ MediaPipe Hand Landmarker 偵測手勢，再用 pyautogui / pynput 對 PowerPoint、Google 簡報或瀏覽器裡的 PDF 送出按鍵與滑鼠移動。

## 下載（不需要 Python）

**[⬇ 下載 AirDeck.exe（最新版）](https://github.com/donny2582/air-deck/releases/latest/download/AirDeck.exe)**　·　[所有版本](https://github.com/donny2582/air-deck/releases)

下載後雙擊就能執行（Windows，約 130 MB）。第一次執行若跳出「Windows 已保護您的電腦」，按「其他資訊」→「仍要執行」。注意事項見下方[打包成 exe](#打包成-exe不需要-python-也能用)。

## 從原始碼安裝與執行

```powershell
uv sync
uv run main.py
```

也可以用 `uv run air-deck` 或 `uv run python -m air_deck` 啟動，三種方式相同。

第一次執行會自動下載手部模型到 `models/hand_landmarker.task`。
啟動後**點一下簡報視窗**（PowerPoint，或開著 Google 簡報 / PDF 的瀏覽器），讓按鍵送到簡報而不是預覽視窗。

## 切換 PowerPoint / Google 簡報 / PDF

預覽視窗右上角有 `PPT`、`Slides`、`PDF` 三個按鈕，綠色的是目前的版本，點一下就切換；點完會自動把焦點還給剛才的簡報視窗。
也可以在預覽視窗按 `1`（PowerPoint）/ `2`（Google 簡報）/ `3`（PDF），或啟動時指定：`uv run main.py --app slides`（或 `--app pdf`）。

## 打包成 exe（不需要 Python 也能用）

```powershell
.\build_exe.ps1
```

會先跑測試，再用 PyInstaller 產生單一檔案 `dist\AirDeck.exe`（約 130 MB，手部模型已經包在裡面）。
把這個 exe 複製到任何 Windows 電腦，雙擊就能執行，不用安裝 Python 或 uv。

- 參數跟原本一樣，例如在 PowerShell 執行 `.\AirDeck.exe --app slides`；也可以建立捷徑，在「目標」後面加參數。
- 雙擊後會開一個黑色終端機視窗顯示中文訊息，關掉它程式也會結束。
- 每次啟動要先解壓縮，會等幾秒才出現預覽視窗。
- exe 沒有數位簽章，第一次執行 Windows 可能跳出「Windows 已保護您的電腦」，按「其他資訊」→「仍要執行」。少數防毒軟體也可能誤判 PyInstaller 打包的程式。
- 打包設定在 `air-deck.spec`。

## 先鎖定你的手

程式會同時偵測多隻手（預設 2 隻），但只聽「被鎖定的那隻手」：

1. 對鏡頭比 **OK 👌**（拇指尖碰食指尖，其他三指伸直），停住約 1 秒。
2. 預覽畫面右下角出現 `LOCKED`，被鎖定的手畫成橘色骨架，其他手是灰色。
3. 想換手：用另一隻手比 OK 停住即可。
4. 鎖定的手離開畫面超過 3 秒會自動解除，要再比一次 OK。

不想用鎖定功能：`uv run main.py --no-lock`（直接用畫面中的第一隻手）。

## 手勢

| 手勢 | 動作 | PowerPoint | Google 簡報 | PDF（Edge / Chrome） |
|---|---|---|---|---|
| ☝️ 食指朝上、停住約 0.5 秒 | 上一頁 | ↑ | ↑ | PageUp |
| 👇 食指朝下、停住約 0.5 秒 | 下一頁 | ↓ | ↓ | PageDown |
| 手掌向右揮（備用） | 上一頁 | ↑ | ↑ | PageUp |
| 手掌向左揮（備用） | 下一頁 | ↓ | ↓ | PageDown |
| 比讚 👍、停住約 0.8 秒 | 開始放映 | F5 | Ctrl+F5 | F11（全螢幕） |
| 握拳、停住約 0.8 秒 | 結束放映 | Esc | Esc | F11 |
| 食指＋中指併攏 | 開啟雷射筆，指尖移動 = 游標移動 | Ctrl+L | L | 不送按鍵，只移動游標 |
| 比 YA（兩指張開） | 關閉雷射筆 | Ctrl+A | L | 不送按鍵 |

**手勢依放映狀態分開，不會互相誤判**（PowerPoint 版本會自動偵測是否正在放映；Google 簡報 / PDF 版本由比讚 / 握拳 / `s` 鍵記住狀態，所以請用比讚開始放映，或放映後在預覽視窗按 `s`）：

- 未放映（編輯畫面）：只認「比讚停住 → F5」，揮手、握拳、雷射筆都不作用。
- 放映中：食指換頁、揮手換頁、握拳結束、雷射筆有效；比讚不會再按 F5。

預覽視窗左上角的 `Mode` 會顯示目前狀態。預覽視窗可以用滑鼠拖拉邊角調整大小（預設 960×720，可在 `config.py` 的 `PREVIEW_WIDTH` / `PREVIEW_HEIGHT` 修改），按鈕位置會跟著縮放。

預覽視窗：點右上角紅色 `Quit` 按鈕或按 `q` / `Esc` 離開，空白鍵暫停/恢復，`s` 切換放映/編輯模式，`1` / `2` / `3` 切換版本，`m` 或 `Mouse` 按鈕切換滑鼠模式，`-` / `+` 調整紅框（感應範圍）倍率，`[` / `]` 調整捏合鬆緊。`Reset` 按鈕（`Mouse` 左邊）或 `r` 鍵把紅框、捏合鬆緊恢復預設，並讓游標重新對準紅框。**鍵盤按鍵要先點一下預覽視窗才有效**（點按鈕後焦點會還給簡報）；右上角的按鈕隨時都能點。中文輸入法不用切換，Air Deck 的視窗會自動關掉輸入法。

## 滑鼠模式

用手操作滑鼠：點連結、按影片播放鍵、拖移、捲動網頁。放映中、編輯中都能用。

**開啟**：張開手掌停住約 1.5 秒，或按預覽視窗的 `Mouse` 按鈕 / `m` 鍵。開啟時 `Mouse` 按鈕變藍色，`Mode` 顯示 `MOUSE`。
開啟後游標沒動，通常是還沒鎖定手：看到 `Make OK sign to start` 時，比 OK 👌 停住約 1 秒就能開始。
**離開**：五指**用力撐開**停住約 1.5 秒，或再按一次按鈕 / `m` 鍵。

手保持放鬆就好，只有兩種「捏合」。捏著再移動就是第二種功能，中間不用換手形：

| | 捏一下放開 | 捏著移動 |
|---|---|---|
| 拇指 + **食指** | **左鍵**（快速捏兩下 = 點兩下） | **拖移**（移動視窗、選取文字） |
| 拇指 + **中指** | **右鍵** | 上下移動 = **捲動**（手往上 = 往上捲） |

沒有捏的時候，手移動就是移動游標，手指張開、微彎都可以。

**✌️ 比 YA = 游標停住**，像觸控板抬起手指：游標到不了想要的位置時，比 YA、把手移回舒服的地方、再放鬆張開，游標就從原地接著走，可以重複很多次。用過之後，手與游標固定一比一移動；重新進入滑鼠模式或手離開畫面後，才恢復成對應紅框的位置。收回 YA 後 **1 秒內不能點擊**（左上角顯示 `WAIT`），避免收手時拇指掃過指尖被當成捏合；這段時間游標照樣能移動。秒數是 `config.py` 的 `YA_CLICK_LOCK_SECONDS`。（簡報模式的 YA 仍是關雷射筆，兩邊不會同時作用。）

**操作訣竅**

- 食指捏合就等於滑鼠左鍵：捏下去立刻按、放開立刻放。
- 捏的時候其他三指伸直或彎著都行，照自己舒服的方式。
- 捏中指（右鍵 / 捲動）時，**食指要離開拇指和中指**。食指也貼著拇指時一律當成左鍵，避免角度造成誤判。
- 每次捏之前手指要先張開。握拳後慢慢張開、或剛比完 OK 還沒鬆手，都不會誤點。
- **準備捏的時候游標會放慢**：食指或中指微微彎向拇指，游標就變慢（最慢約平常的 1/3，不會完全停住），方便對準；手指張開就恢復。左上角會顯示 `MOUSE (AIM)`。想更慢就把 `config.py` 的 `AIM_SPEED` 調小，想更早開始放慢就把 `AIM_START` / `AIM_FULL` 調小。
- 捏下去時游標會停住；手移動約 1 公分以上才開始拖移 / 捲動，所以手有點晃也點得準。
- 捏到時預覽畫面的指尖會出現圓點：藍色 = 食指（左鍵）、橘色 = 中指（右鍵 / 捲動）。左上角 `Mode` 也會顯示 `MOUSE (MOVE / HOLD / WAIT / AIM / LEFT / DRAG / RIGHT / SCROLL)`。
- **準備捏只會放慢，手指真的碰到才點擊**。還沒碰到就點擊：點右上角 `Pinch` 的 `-`（要捏更緊）；碰到了卻沒反應：點 `+`（放鬆一點）。左上角會顯示目前的值。

**感應範圍（紅框）跟著手的大小變**：手離鏡頭近、看起來大，紅框就大；離得遠、看起來小，紅框就小，所以站多遠手移動的距離都差不多。手移到紅框邊緣，游標就會貼到螢幕邊緣。覺得要移動太多或太少，點右上角 `Area` 的 `-`（紅框變小、更靈敏）/ `+`（紅框變大），或啟動時加 `--pointer-scale 1.2`。左上角會顯示目前倍率 `Area x1.5`。雷射筆也用同一個紅框。

**怎麼讓游標順**

- 手停著時平滑比較重（不抖），手一動平滑就變輕（不拖）。
- 攝影機每秒只有約 30 張畫面，中間的游標移動會補成每秒 120 次。燈光太暗時攝影機會自動降低張數，亮一點比較順。
- 點擊或捲動後再移動，游標從原地接著走，不會跳到別的地方。

**怎麼避免跟其他手勢衝突**

- **滑鼠模式開著時，簡報手勢全部停用**：換頁、揮手、握拳結束、雷射筆都不會作用，也不會送出任何簡報按鍵；關掉後才恢復。
- **開啟時會先關掉雷射筆**，兩者不會同時移動游標。
- **跟 OK（鎖定手）很像也沒關係**：已經鎖定的手再比 OK 不會有任何影響，別人的手比 OK 才會換手。
- **放鬆張開的手不會離開滑鼠模式**，要五指用力撐開才算。
- **拖移不會中途斷掉**：手動太快、短暫沒偵測到（0.3 秒內）會當作還捏著。
- **不會卡住左鍵**：手離開畫面、關掉滑鼠模式、按空白鍵暫停、握拳、或結束程式，都會自動放開左鍵。

## 自動記憶

不用做任何設定，關掉再打開就會沿用上次的：紅框大小（`Area`）、捏合鬆緊（`Pinch`）、PPT / Slides / PDF 版本、預覽視窗大小。調整後約 1 秒內就會存好。

- `Reset` 把 `Area` 和 `Pinch` 恢復預設，並一起記住。
- 滑鼠模式開或關、鎖定的手不會記住，每次打開都從簡報模式開始。
- 存在 `%APPDATA%\AirDeck\settings.json`，只在你的電腦裡，沒有攝影機畫面。想全部重來就刪掉這個檔案。
- 啟動時用參數指定的（例如 `--pinch 0.22`）優先，之後也會記住。

## 參數

- `--app slides` / `--app pdf`：一開始就用 Google 簡報 / PDF 版本（預設 `ppt`）
- `--swap-swipe`：對調左右揮手方向
- `--swipe-sensitivity 1.5`：揮手更靈敏（數字越大越容易觸發）
- `--dry-run`：只辨識、不送按鍵（先練習手勢用）
- `--camera 1`：換攝影機
- `--no-preview`：不開預覽視窗
- `--no-lock`：不用比 OK 鎖定
- `--max-hands 4`：同時偵測的手數（台下觀眾多時可調高，但會稍微變慢）
- `--pinch 0.26`：滑鼠模式手指多近才算捏到，越小要捏越緊（預覽視窗按 `[` / `]` 也能即時調）
- `--pointer-scale 1.2`：雷射筆 / 滑鼠模式紅框的倍率，越小手移動越少（第一次是 1.5，之後沿用上次；預覽視窗按 `-` / `+` 也能即時調）

靈敏度（揮手距離、停住時間、比讚門檻 `THUMB_UP_MIN`、OK 門檻 `OK_TOUCH_MAX`、鎖定追蹤 `LOCK_*`、兩指距離門檻、游標平滑度與紅框大小、滑鼠模式的點擊 / 拖移 / 捲動門檻、預覽視窗大小）都在 [`src/air_deck/config.py`](src/air_deck/config.py)。

## 專案結構

```
main.py                 # 啟動用（uv run main.py），只是轉呼叫 air_deck.app.main
air-deck.spec           # PyInstaller 打包設定（產生 dist/AirDeck.exe）
build_exe.ps1           # 打包腳本：跑測試 → 打包 exe
src/air_deck/
  config.py             # 可調參數：靈敏度、門檻、攝影機解析度、模型位置
  gestures.py           # 從 21 個手部關節判斷手勢（純計算）
  hand_lock.py          # 比 OK 鎖定一隻手、持續追蹤
  apps.py               # PowerPoint / Google 簡報 / PDF 的按鍵設定
  controller.py         # 手勢 -> 動作的狀態機（停住、揮手、雷射筆、放映/編輯、切換滑鼠模式）
  mouse_mode.py         # 滑鼠模式：食指捏合（左鍵 / 拖移）、中指捏合（右鍵 / 捲動）
  settings.py           # 自動記憶：存、讀上次的設定
  cursor.py             # 游標：紅框換算、平滑、停住後不跳動（雷射筆也用）
  output.py             # 實際送按鍵、移動滑鼠（--dry-run 時不送）
  winapi.py             # Windows 專用：偵測 PowerPoint 放映、把焦點還給簡報
  model.py              # 下載 MediaPipe 手部模型
  ui.py                 # 預覽視窗的畫面與按鈕
  app.py                # 命令列參數與主迴圈
tests/                  # 不需要攝影機的單元測試
  test_air_deck.py      # 用假的手部關節、假的鍵盤、假的時間檢查：
                        #   手勢判斷（張開 / 握拳 / 比讚 / 食指朝上下 / OK）
                        #   三個版本的按鍵設定
                        #   比讚開始、食指換頁、揮手換頁、握拳結束（PPT / Slides / PDF 各跑一次）
                        #   編輯模式不會誤觸換頁、切換版本時先關雷射筆
                        #   滑鼠模式：捏合點擊 / 拖移 / 捲動（含關節雜訊、短暫沒偵測到手）、
                        #   開啟時簡報手勢全部停用、握拳與 OK 不誤點、任何情況都會放開左鍵
                        #   游標：紅框跟著手的大小變、到得了四個角落、停住後不跳動也不會自己飄
                        #   預覽視窗按鈕（版本切換、Mouse、Quit）的位置與點擊
```

常見修改要動的地方：

- **調靈敏度**：只改 `config.py`。
- **支援新的簡報軟體**：在 `apps.py` 的 `PROFILES` 加一筆 `AppProfile`，預覽視窗會自動多一個按鈕、多一個數字鍵。
- **新增手勢**：在 `gestures.py` 的 `classify()` 判斷，在 `controller.py` 的 `update()` 決定它做什麼。

跑測試：

```powershell
uv run pytest
```

## 小提醒

- 比讚時拇指要明顯朝上；如果常被認成握拳（預覽畫面顯示 `FIST`），把 `THUMB_UP_MIN` 調小。
- 食指換頁每比一次只翻一頁；要再翻就把手放下或握拳，再比一次。雷射筆開著時食指不會換頁。
- 揮手只要四指張開就算（拇指不用張），揮約一個手掌長的距離即可；同方向可以連續揮，揮完 1.2 秒內的反方向動作（手收回來）會被忽略。
- 雷射筆 / 滑鼠模式下，手只要在預覽畫面的紅框內移動就能涵蓋整個螢幕；紅框跟著手的大小變，可以按 `-` / `+` 微調。
- 如果終端機有印出 `手勢 ...` 但模式一直是「編輯」，在預覽視窗按 `s` 切到放映模式。
- 為了避開 MediaPipe 在新版 Python 上的相容性問題，專案固定用 Python 3.12（見 `.python-version`）。
- PDF：瀏覽器內建閱讀器的 PageUp / PageDown 是捲一個畫面高，先把縮放設成「符合頁面」，換頁才會剛好一次一頁。

## 發布新版本（上傳 Release）

以下以 `v0.3.0` 為例。發布後 repo 是公開的，任何人都能下載，**發布前先自己用 `dist\AirDeck.exe` 實際跑一次**。

### 1. 準備程式

把版本號改成新版：`pyproject.toml` 的 `version = "0.3.0"`、`src/air_deck/__init__.py` 的 `__version__ = "0.3.0"`，然後 commit 並推上 GitHub：

```powershell
git add -A
git commit -m "Release v0.3.0"
git push origin main
```

### 2. 打包 exe

```powershell
.\build_exe.ps1
```

會先跑測試，通過才產生 `dist\AirDeck.exe`；測試失敗要先修好。

### 3. 打 tag

tag 是在這次 commit 上貼一個「v0.3.0」的標籤：

```powershell
git tag -a v0.3.0 -m "Air Deck v0.3.0"
git push origin v0.3.0
```

### 4. 建立 Release 並上傳 exe

**方法 A：用指令（需要先 `gh auth login`）**

```powershell
gh release create v0.3.0 dist\AirDeck.exe --title "Air Deck v0.3.0" --notes "這版更新了什麼"
```

說明比較長時，先寫在 `notes.md`，把 `--notes "..."` 換成 `--notes-file notes.md`。

**方法 B：用 GitHub 網頁**

1. 打開 [Releases](https://github.com/donny2582/air-deck/releases)，按右上角 **Draft a new release**。
2. **Choose a tag** 選 `v0.3.0`（還沒 push tag 的話，也可以在這裡直接輸入新 tag 建立）。
3. 填 **Release title**（例如 `Air Deck v0.3.0`）和更新說明。
4. 把 `dist\AirDeck.exe` 拖進 **Attach binaries** 區塊，等上傳完成。
5. 確認勾選 **Set as the latest release**，按 **Publish release**。

### 5. 檢查

```powershell
gh release view v0.3.0
```

附件 `AirDeck.exe` 的狀態要是 `uploaded`。README 最上面的「下載最新版」連結會自動指到新版，不用修改。

### 常見狀況

| 狀況 | 處理方式 |
|---|---|
| 想先存草稿、晚點再公開 | `gh release create` 加 `--draft`；網頁上按 **Save draft** |
| 只想讓少數人先測試 | 加 `--prerelease` 標成預覽版，不會變成「最新版」 |
| 上傳錯 exe 想換掉 | `gh release upload v0.3.0 dist\AirDeck.exe --clobber`（覆蓋同名檔案） |
| tag 打錯想重打 | `git tag -d v0.3.0` 再 `git push origin --delete v0.3.0`；若已建 Release，先在網頁刪掉它 |
