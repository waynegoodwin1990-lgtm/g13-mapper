@echo off
rem Builds G13.exe from the scripts in this folder
cd /d "%~dp0"
py -m pip install --upgrade pyinstaller hidapi pystray pillow || goto :failed
py -m PyInstaller --noconfirm --windowed --onedir --name G13 g13_gui.py || goto :failed
if exist g13_config.json copy /y g13_config.json dist\G13\ >nul
if exist g13_sheet_place.json copy /y g13_sheet_place.json dist\G13\ >nul
if exist g13_photo.png copy /y g13_photo.png dist\G13\ >nul
if exist g13_layout.json copy /y g13_layout.json dist\G13\ >nul
if exist g13_sets xcopy /e /i /y g13_sets dist\G13\g13_sets >nul
echo.
echo Done. Your app is in the dist\G13 folder.
pause
exit /b
:failed
echo.
echo The build failed. Copy the messages above and send them for help.
pause
