@echo off
rem Builds and installs the SDK (..\rexglue-sdk), then the game. The exit codes
rem are cmake's (they were findstr's), and the game step runs in app\, where
rem the CMake presets are (it ran at the repository root and always failed
rem with "Could not read presets"). Logs in %TEMP%\claude.
setlocal
set "REPO=%~dp0..\.."
call "%REPO%\tools\_entorno_vs.bat" >nul
if not exist "%TEMP%\claude" mkdir "%TEMP%\claude"
cd /d "%REPO%\..\rexglue-sdk"
cmake --build out/build/win-amd64 --config Release --target install > "%TEMP%\claude\sdk_build.log" 2>&1
set "RESULT=%ERRORLEVEL%"
findstr /i /c:"error:" /c:"FAILED" /c:"Linking" "%TEMP%\claude\sdk_build.log"
echo SDK_EXIT %RESULT%
if not "%RESULT%"=="0" exit /b %RESULT%
call "%~dp0gamebuild.bat"
