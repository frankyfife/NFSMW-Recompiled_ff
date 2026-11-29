@echo off
rem Builds tools/replay (nfsmw_replay.exe) against the installed ReXGlue SDK.
setlocal EnableDelayedExpansion
set "REPO=%~dp0..\.."
call "%REPO%\tools\_entorno_vs.bat" >nul
if not exist "%TEMP%\claude" mkdir "%TEMP%\claude"
cd /d "%REPO%\tools\replay"
if not exist out\build.ninja (
  cmake -S . -B out -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ "-DCMAKE_PREFIX_PATH=%REPO%\..\rexglue-sdk\out\install\win-amd64" > "%TEMP%\claude\replay_configure.log" 2>&1
  echo CONFIGURE_EXIT !ERRORLEVEL!
)
cmake --build out > "%TEMP%\claude\replay_build.log" 2>&1
set "RESULT=%ERRORLEVEL%"
echo BUILD_EXIT %RESULT%
exit /b %RESULT%
