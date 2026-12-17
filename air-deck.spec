# PyInstaller 打包設定：產生單一檔案 dist/AirDeck.exe（不需要安裝 Python）
# 打包指令：.\build_exe.ps1   （或 uv run pyinstaller air-deck.spec --noconfirm）
# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)
sys.path.insert(0, str(ROOT / "src"))
from air_deck.model import ensure_model  # noqa: E402

# 手部模型一起包進 exe，第一次執行不用再下載
model = ensure_model()

# mediapipe 的原生函式庫與資料檔、pynput 動態載入的 Windows 後端
mp_datas, mp_binaries, mp_hidden = collect_all("mediapipe")

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT / "src")],
    binaries=mp_binaries,
    datas=mp_datas + [(str(model), "models")],
    hiddenimports=mp_hidden + collect_submodules("pynput") + collect_submodules("air_deck"),
    excludes=["pytest", "IPython", "jupyter"],  # matplotlib 不能排除：mediapipe 載入時就會用到
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AirDeck",
    console=True,  # 保留終端機視窗，可以看到手勢與動作的中文訊息
    upx=False,
)
