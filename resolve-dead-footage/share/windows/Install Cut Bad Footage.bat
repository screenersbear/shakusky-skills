@echo off
rem Installs "Cut Bad Footage from Timeline" into DaVinci Resolve's Workspace > Scripts menu.
rem Safe to run again to update; an existing settings.txt is kept.
setlocal
set "TOOL=%APPDATA%\Dead Footage Tools"
set "SCRIPTS=%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility"

if not exist "%~dp0files\deadfootage.exe" goto notunzipped
if not exist "%TOOL%" mkdir "%TOOL%"
if not exist "%SCRIPTS%" mkdir "%SCRIPTS%"
copy /y "%~dp0files\deadfootage.exe" "%TOOL%\" >nul || goto failed
copy /y "%~dp0files\ffmpeg.exe" "%TOOL%\" >nul || goto failed
if not exist "%TOOL%\settings.txt" copy "%~dp0files\settings.txt" "%TOOL%\" >nul
copy /y "%~dp0files\Cut Bad Footage from Timeline.lua" "%SCRIPTS%\" >nul || goto failed

rem Downloaded files are marked as coming from the internet; clear that so Resolve can run them.
powershell -NoProfile -Command "Get-ChildItem -LiteralPath (Join-Path $env:APPDATA 'Dead Footage Tools') | Unblock-File" >nul 2>&1

echo.
echo Installed. In DaVinci Resolve: Workspace ^> Scripts ^> Cut Bad Footage from Timeline
echo (restart Resolve first if it's open).
echo.
pause
exit /b 0

:notunzipped
echo.
echo Please unzip the folder first (right-click the zip ^> Extract All),
echo then double-click this installer inside the unzipped folder.
echo.
pause
exit /b 1

:failed
echo.
echo Something went wrong copying the files. Close DaVinci Resolve and try again.
echo.
pause
exit /b 1
