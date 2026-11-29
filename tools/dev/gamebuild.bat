@echo off
rem Builds the game (app\) against the installed SDK. GAME_EXIT is cmake's exit
rem code (it was findstr's: 0 whenever a line matched, even on errors). The
rem full output is in %TEMP%\claude\game_build.log.
setlocal
set "REPO=%~dp0..\.."
call "%REPO%\tools\_entorno_vs.bat" >nul
if not exist "%TEMP%\claude" mkdir "%TEMP%\claude"
cd /d "%REPO%\app"
cmake --build --preset win-amd64-release > "%TEMP%\claude\game_build.log" 2>&1
set "RESULT=%ERRORLEVEL%"
findstr /i /c:"error:" /c:"FAILED" /c:"Linking" "%TEMP%\claude\game_build.log"
echo GAME_EXIT %RESULT%
exit /b %RESULT%
