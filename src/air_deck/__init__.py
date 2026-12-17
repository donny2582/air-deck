"""Air Deck：用 Webcam 手勢控制 PowerPoint / Google 簡報 / PDF 投影片。

模組分工：
  config.py      可調參數（靈敏度、門檻）、模型位置
  gestures.py    從 21 個手部關節判斷手勢（純函式，不碰攝影機或鍵盤）
  hand_lock.py   比 OK 鎖定一隻手、之後持續追蹤同一隻手
  apps.py        PowerPoint / Google 簡報 / PDF 各自的按鍵設定
  controller.py  手勢 -> 動作的狀態機（停住、揮手、雷射筆、放映/編輯模式）
  output.py      實際送出按鍵與移動滑鼠（--dry-run 時只印出來）
  winapi.py      Windows 專用：偵測 PowerPoint 放映、把焦點還給簡報視窗
  model.py       下載 / 找到 MediaPipe 手部模型
  ui.py          預覽視窗的畫面與按鈕
  app.py         命令列參數與主迴圈（攝影機 -> 偵測 -> 控制 -> 畫面）
"""

__version__ = "0.2.0"
