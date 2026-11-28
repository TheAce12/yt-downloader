@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller || exit /b 1
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "YT Downloader" --icon icon.ico --add-data "icon.ico;." yt_downloader_gui.py || exit /b 1
echo.
echo Built dist\YT Downloader.exe
