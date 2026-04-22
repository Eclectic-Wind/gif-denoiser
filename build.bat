@echo off
setlocal enabledelayedexpansion

echo ============================================
echo   GIF Denoiser  ^|  Build standalone .exe
echo ============================================
echo.

:: ── Check Python ────────────────────────────────────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Install from https://python.org and try again.
    pause & exit /b 1
)

:: ── Install / upgrade all dependencies ──────────────────────────────────────
echo [1/4] Installing dependencies...
python -m pip install --upgrade pip --quiet
python -m pip install Pillow numpy scipy opencv-python-headless pyinstaller --quiet
if errorlevel 1 (
    echo ERROR: pip install failed.
    pause & exit /b 1
)

:: ── Generate icon ────────────────────────────────────────────────────────────
echo [2/4] Generating icon...
python create_icon.py
if errorlevel 1 (
    echo WARNING: Icon generation failed, building without icon.
    set ICON_FLAG=
) else (
    set ICON_FLAG=--icon=icon.ico
)

:: ── PyInstaller ──────────────────────────────────────────────────────────────
echo [3/4] Building executable (this takes ~30-60s)...
python -m PyInstaller ^
    --onefile ^
    --windowed ^
    --name "GIF Denoiser" ^
    %ICON_FLAG% ^
    --hidden-import=PIL._tkinter_finder ^
    --collect-all=cv2 ^
    gif_denoiser.py

if errorlevel 1 (
    echo ERROR: PyInstaller build failed. See above for details.
    pause & exit /b 1
)

:: ── Clean up build artefacts ─────────────────────────────────────────────────
echo [4/4] Cleaning up...
rmdir /s /q build 2>nul
del "GIF Denoiser.spec" 2>nul

echo.
echo ============================================
echo   Done!  dist\GIF Denoiser.exe is ready.
echo ============================================
echo.
pause
