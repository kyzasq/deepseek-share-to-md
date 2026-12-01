@echo off
title DeepSeek to Markdown
cd /d "%~dp0"

echo.
echo  ================================
echo   DeepSeek Share to Markdown
echo  ================================
echo.

set "PY="

where python >nul 2>&1
if not errorlevel 1 (
    set "PY=python"
    goto run
)

where python3 >nul 2>&1
if not errorlevel 1 (
    set "PY=python3"
    goto run
)

where py >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3"
    goto run
)

echo  [ERROR] Python not found.
echo.
echo  Install Python from https://www.python.org/downloads/
echo  Check the box: Add python.exe to PATH
echo.
pause
exit /b 1

:run
echo  Using:
%PY% --version
echo.
echo  Starting GUI...
echo.

%PY% share_to_md_gui.py
if errorlevel 1 goto fail
goto end

:fail
echo.
echo  ================================
echo   Program exited with an error
echo  ================================
echo.
echo  Common fixes:
echo   1. Reinstall Python and enable tcl/tk
echo   2. Need Python 3.9 or newer
echo   3. Run from cmd to see full error:
echo        python share_to_md_gui.py
echo.
pause

:end
