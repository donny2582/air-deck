# 打包成 dist\AirDeck.exe（單一檔案，不需要 Python 環境）
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

uv sync
uv run pytest -q
uv run pyinstaller air-deck.spec --noconfirm --clean

Write-Host ""
Write-Host "完成：$PSScriptRoot\dist\AirDeck.exe"
