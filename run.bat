@echo off
setlocal
cd /d "%~dp0"

set "SCRIPT=%~dp0bg_clicker.py"

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%SCRIPT%"
    exit /b 0
)

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw "%SCRIPT%"
    exit /b 0
)

if exist "C:\msys64\ucrt64\bin\pythonw.exe" (
    start "" "C:\msys64\ucrt64\bin\pythonw.exe" "%SCRIPT%"
    exit /b 0
)

where python >nul 2>&1
if %errorlevel%==0 (
    start "" python "%SCRIPT%"
    exit /b 0
)

echo [ERROR] Khong tim thay pythonw / python tren he thong.
echo Vui long cai dat Python 3 va them vao PATH, sau do thu lai.
pause
exit /b 1
