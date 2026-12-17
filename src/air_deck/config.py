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
POINTER_MARGIN = 0.18      # 畫面邊緣保留，讓手不用伸到最邊邊就能到螢幕角落
POINTER_SMOOTH = 0.35      # 游標平滑係數（越小越穩但越慢）

# ---- 放映狀態 ---------------------------------------------------------------
PRESENTING_CHECK_INTERVAL = 0.2  # 多久偵測一次是否在放映（秒）
