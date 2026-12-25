"""可調參數。調整手勢靈敏度只需要改這個檔案。"""

import sys
from pathlib import Path

# ---- 模型 -------------------------------------------------------------------
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
FROZEN = getattr(sys, "frozen", False)  # 是否在打包好的 exe 裡執行
if FROZEN:
    # exe：模型打包在 exe 裡（PyInstaller 解壓到 sys._MEIPASS）
    PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = PROJECT_ROOT / "models" / "hand_landmarker.task"

# ---- 攝影機 / 偵測 ----------------------------------------------------------
CAMERA_WIDTH, CAMERA_HEIGHT = 640, 480
CAMERA_ASPECT = CAMERA_WIDTH / CAMERA_HEIGHT
PREVIEW_WIDTH, PREVIEW_HEIGHT = 960, 720  # 預覽視窗一開始的大小（可以用滑鼠拖拉邊角調整）
MIN_DETECTION_CONFIDENCE = 0.6
MIN_PRESENCE_CONFIDENCE = 0.6
MIN_TRACKING_CONFIDENCE = 0.5

# ---- 手勢判斷 ---------------------------------------------------------------
STABLE_FRAMES = 5          # 靜態手勢需連續幾幀一致才算數
HOLD_SECONDS = 0.8         # 比讚 / 握拳 需維持多久才觸發
HOLD_MAX_MOVE = 0.06       # 「停住」時手掌允許的移動範圍（畫面比例）
ACTION_COOLDOWN = 1.2      # 同類動作的冷卻時間（秒）
POINT_HOLD_SECONDS = 0.5   # 食指朝上/朝下 停住多久換頁
POINT_VERTICAL_RATIO = 1.2 # 食指要夠「直」：垂直分量 / 水平分量
POINT_MIN_LEN = 0.5        # 食指根部到指尖的垂直長度 / 手掌大小
THUMB_UP_MIN = 0.5         # 比讚：拇指尖高於食指根部的距離 / 手掌大小
TWO_TOGETHER_MAX = 0.28    # 食指中指指尖距離 / 手掌大小 < 此值 = 併攏
TWO_SPREAD_MIN = 0.45      # 食指中指指尖距離 / 手掌大小 > 此值 = YA
OK_TOUCH_MAX = 0.35        # 比 OK：拇指尖與食指尖距離 / 手掌大小 < 此值

# ---- 揮手 -------------------------------------------------------------------
SWIPE_WINDOW = 0.5         # 揮手判定的時間窗（秒）
SWIPE_MIN_PALMS = 0.9      # 揮手最少水平位移 = 幾個手掌長（手離鏡頭遠近都適用）
SWIPE_MIN_DX = 0.07        # 揮手位移下限（畫面寬度比例），避免手抖誤觸
SWIPE_MAX_DX = 0.15        # 揮手位移上限：手很靠近鏡頭時也不用揮太大
SWIPE_MAX_DY_RATIO = 0.8   # 垂直位移 / 水平位移 的上限
SWIPE_OPEN_RATIO = 0.6     # 時間窗內至少多少比例的幀是「四指張開」（容忍動態模糊）
SWIPE_SAME_DIR_COOLDOWN = 0.5  # 同方向連續揮的間隔（可連續翻頁）
SWIPE_COOLDOWN = 1.2       # 反方向的冷卻，避免手收回來被當成反方向

# ---- 鎖定手 -----------------------------------------------------------------
LOCK_HOLD_SECONDS = 0.8    # 比 OK 要維持多久才鎖定
LOCK_MAX_JUMP = 0.22       # 幀與幀之間同一隻手最多移動多少（畫面比例）
LOCK_REACQUIRE_DIST = 0.30 # 短暫消失後，在多遠內重新出現仍算同一隻手
LOCK_LABEL_PENALTY = 0.20  # 左右手判斷不同時加的距離懲罰
LOCK_LOST_TIMEOUT = 3.0    # 鎖定的手消失超過幾秒就解除鎖定

# ---- 雷射筆 / 游標 ----------------------------------------------------------
# 感應範圍（預覽畫面的紅框）：手在框內移動就能涵蓋整個螢幕。
# 紅框大小跟著手掌大小變：手離鏡頭近（看起來大）框就大，遠就小，站多遠移動的距離都差不多
POINTER_PALMS = 4.5        # 紅框寬度 = 幾個手掌長（越小越靈敏、手移動越少）
POINTER_SCALE = 1.5        # 整體倍率（預覽視窗按 - / + 或 --pointer-scale 調整）
POINTER_SCALE_MIN, POINTER_SCALE_MAX, POINTER_SCALE_STEP = 0.5, 2.0, 0.1
POINTER_BOX_MIN, POINTER_BOX_MAX = 0.15, 0.9  # 紅框寬、高佔攝影機畫面的比例上下限
DEFAULT_HAND_SIZE = 0.15   # 還沒看到手時假設的手掌長（畫面高度比例）
HAND_SIZE_SMOOTH = 0.1     # 手掌大小的平滑係數（慢慢跟，手轉動時紅框才不會忽大忽小）
POINTER_CENTER_Y = 0.45    # 紅框中心的高度；略偏上，手往下移時手腕才不會出畫面
POINTER_OVERSHOOT = 0.05   # 手離紅框邊緣還有這個比例時，游標就到螢幕邊緣（邊角才好碰到）
PALM_WIDTH_RATIO = 0.7     # 手掌寬（食指根到小指根）/ 手掌長（手腕到中指根）的一般比例

# 平滑：慢的時候穩、快的時候跟手
CURSOR_MIN_CUTOFF = 1.2    # 手幾乎不動時的平滑（越小越不抖，但微調時比較慢）
CURSOR_BETA = 14.0         # 手動得越快、平滑減少得越多（越大越跟手，但比較抖）
CURSOR_SPEED_CUTOFF = 3.0  # 估計手速時的平滑
# 游標停住（點擊、捲動）後再移動時從原地接著走；跟手的差距在移動途中用加減速補回來
CURSOR_GAIN_MIN, CURSOR_GAIN_MAX = 0.5, 2.0  # 補差距時游標最慢、最快是手的幾倍
CURSOR_CATCH_UP_SPEED = 0.3  # 手速超過每秒幾個螢幕才完全補（慢慢微調時幾乎一比一）
GLIDE_SECONDS = 0.033      # 攝影機每秒只有約 30 幀：兩幀之間的游標移動用多久滑過去
GLIDE_HZ = 120             # 滑過去時每秒更新幾次

# ---- 滑鼠模式 ---------------------------------------------------------------
MOUSE_TOGGLE_SECONDS = 1.5 # 張開手掌停住多久切換滑鼠模式
SPREAD_ANGLE = 35          # 離開滑鼠模式：食指與小指張開的角度要大於幾度（放鬆的手不會）
PINCH_ON = 0.26            # 拇指尖與指尖的距離 / 手掌大小 < 此值 = 真的捏到（預覽視窗按 [ / ] 或 --pinch 調整）
PINCH_ON_MIN, PINCH_ON_MAX, PINCH_ON_STEP = 0.14, 0.44, 0.02
PINCH_OFF = 0.38           # 捏到後距離 > 此值才算放開（兩個門檻避免在邊界閃爍；調整 PINCH_ON 時一起移動）
PINCH_ARM = 0.35           # 手指張開到距離 > 此值，才可以再捏下一次（也一起移動）
PINCH_MARGIN = 0.25        # 食指、中指離拇指的距離差多少以上，才能馬上確定是哪一根
                           # （捏中指時食指常跟著彎，會短暫經過拇指旁邊；太小會多點一下左鍵）
INDEX_APART = 0.35         # 捏中指時，食指尖離拇指尖、中指尖都要 > 此值才算（否則當成左鍵，避免角度誤判）
INDEX_APART_MIN, INDEX_APART_MAX = 0.12, 0.45
PINCH_UNSURE_FRAMES = 3    # 分不出來時最多看幾幀
PINCH_REACH_ON = 0.9       # 捏的時候指尖要伸出指根多少（握拳時約 0.8，不算捏；手前傾時會變小，所以不能太嚴）
PINCH_REACH_OFF = 0.85      # 捏著時指尖縮到比這還裡面 = 握拳，算放開
# 準備捏（食指或中指微微彎向拇指）時游標放慢，方便對準。進度：0 = 平常放鬆的樣子，1 = 捏到
AIM_START, AIM_FULL = 0.15, 0.6  # 進度超過 AIM_START 開始放慢，到 AIM_FULL 時最慢
AIM_SPEED = 0.35           # 最慢時是平常速度的幾倍（越小越慢）
AIM_ADAPT_SECONDS = 8.0    # 多久適應新的放鬆手形（太短的話，彎著瞄準太久會自己變快）
YA_SPREAD = 0.35           # 比 YA 停住游標：食指尖與中指尖的距離 / 手掌大小 > 此值（像觸控板抬起手指）
YA_FRAMES = 3              # 連續幾幀是 YA 才算（捏合途中會有一瞬間像 YA）
YA_MIN_HOLD = 0.3          # YA 停住超過幾秒，收回時才鎖住點擊
YA_CLICK_LOCK_SECONDS = 1.0  # YA 收回後幾秒內不能點擊（收手時拇指會掃過指尖，很像捏了一下）
FIST_CLOSING = 0.15        # 無名指、小指在約 0.13 秒內縮這麼多 = 正在握拳，先不判定點擊
MOVE_START = 0.12          # 捏著移動幾個手掌長，才從點擊變成拖移 / 捲動
RELEASE_FRAMES_MOVING = 2  # 拖移 / 捲動中，連續幾幀放開才算放開
SETTLE_SECONDS = 0.35      # 放開後游標最多停住多久（方便點兩下；手一移動就恢復）
REWIND_SECONDS = 0.1       # 捏下去時，游標回到幾秒前的位置（抵消捏的動作帶來的偏移）
REWIND_MAX = 0.02          # 偏移超過螢幕多少比例就不修正（手正在移動）
LOST_GRACE = 0.3           # 手短暫沒偵測到，幾秒內當作沒事
SCROLL_PALMS = 0.15        # 捏著上下移動幾個手掌長捲動一格
SCROLL_UNIT = 0.25         # 每次最少送出幾格（小於 1 才平順）

# ---- 手勢校正 ---------------------------------------------------------------
CALIB_PREPARE_SECONDS = 1.0  # 每一步先給多久看提示、換手形
CALIB_SECONDS = 2.0        # 正確的手形要維持多久
CALIB_MIN_SAMPLES = 15     # 至少要量到幾幀
CALIB_MIN_RELAXED = 0.35   # 放鬆時指尖離拇指至少多遠，太近就請使用者再張開
CALIB_MIN_READY = 0.06     # 假裝捏要比真的捏到遠多少，才分得清楚
CALIB_STUCK_SECONDS = 3.0  # 真的捏了卻跟假裝捏一樣近，幾秒後請使用者重做假裝捏
CALIB_MIN_APART = 0.10     # 捏中指時，食指要比捏食指時離開多少才分得清楚
CALIB_RESULT_SECONDS = 2.5 # 完成畫面顯示多久

# ---- 放映狀態 ---------------------------------------------------------------
PRESENTING_CHECK_INTERVAL = 0.2  # 多久偵測一次是否在放映（秒）
