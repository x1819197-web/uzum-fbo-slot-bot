@echo off
REM Uzum FBO timeslot boti - .exe qurish
REM Natija: dist\uzum-bot.exe  (bitta fayl, dostingizga beriladi)

setlocal
cd /d "%~dp0"

python -m pip install --upgrade pip >nul
python -m pip install pyinstaller playwright >nul
if errorlevel 1 (
  echo [X] pyinstaller o'rnatilmadi
  exit /b 1
)

python -m PyInstaller --noconfirm --clean --onefile ^
  --name uzum-bot ^
  --add-data "config.example.json;." ^
  --collect-all playwright ^
  --hidden-import playwright ^
  --hidden-import requests ^
  bot.py

if exist "dist\uzum-bot.exe" (
  echo.
  echo [OK] dist\uzum-bot.exe tayyor
) else (
  echo [X] qurishda xatolik
  exit /b 1
)
endlocal
