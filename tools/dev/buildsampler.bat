@echo off
setlocal
set "REPO=%~dp0..\.."
call "%REPO%\tools\_entorno_vs.bat" >nul
if not exist "%TEMP%\claude" mkdir "%TEMP%\claude"
cd /d "%REPO%\tools\cpuprof"
clang++ -O2 -std=c++20 sampler.cpp -o "%TEMP%\claude\sampler.exe" -ldbghelp 2>&1
echo EXIT %ERRORLEVEL%
