@echo off
REM ============================================================
REM SignPDF — Windows Build Script
REM ============================================================

REM Force change to the directory containing this batch file
pushd "%~dp0"

echo.
echo ============================================================
echo   SignPDF — Windows Build
echo ============================================================
echo.
echo   Project folder: %CD%
echo.

REM Verify we can see the project files
if not exist "run.py" (
    echo ERROR: run.py not found in %CD%
    echo Make sure this .bat file is in the SignPDF project root folder.
    pause
    exit /b 1
)

REM Check Python
python --version
if errorlevel 1 (
    echo ERROR: Python not found. Install Python 3.10+ and add to PATH.
    pause
    exit /b 1
)

REM ------------------------------------------------------------
REM Build inside a dedicated venv holding ONLY requirements-build.txt.
REM PyInstaller bundles whatever it can reach in the interpreter, so
REM building against a general-purpose Python produced an 8.6 GB bundle
REM (torch alone was 8.1 GB, reached via pymupdf.table -> pandas).
REM ------------------------------------------------------------
set "VENV=%USERPROFILE%\.venvs\signpdf-win"
set "PY=%VENV%\Scripts\python.exe"

if not exist "%PY%" (
    echo.
    echo Creating build venv: %VENV%
    python -m venv "%VENV%"
    if errorlevel 1 (
        echo ERROR: Could not create the virtual environment.
        pause
        exit /b 1
    )
    echo Installing requirements-build.txt ^(takes a few minutes^)...
    "%PY%" -m pip install --upgrade pip
    if exist "requirements-build.txt" (
        "%PY%" -m pip install -r requirements-build.txt
    ) else (
        echo WARNING: requirements-build.txt not found, installing core packages...
        "%PY%" -m pip install PySide6 PyMuPDF pyhanko python-pkcs11 cryptography Pillow keyring python-docx openpyxl reportlab certifi lxml pyinstaller
    )
    if errorlevel 1 (
        echo ERROR: Dependency installation failed.
        pause
        exit /b 1
    )
)
echo Build venv: %VENV%

REM Verify PyInstaller
"%PY%" -c "import PyInstaller; print('PyInstaller', PyInstaller.__version__)"
if errorlevel 1 (
    echo ERROR: PyInstaller not available!
    pause
    exit /b 1
)

REM Clean previous Windows build only.
REM NEVER touch dist\ or build\SignPDF — those belong to the macOS build and
REM their .framework symlinks cannot be deleted from Windows over SMB anyway.
echo.
echo Cleaning previous Windows build...
call :purge_dir "build\SignPDF-Windows"
if errorlevel 1 (
    echo ERROR: could not delete build\SignPDF-Windows.
    pause
    exit /b 1
)
call :purge_dir "dist_win"
if errorlevel 1 (
    echo ERROR: could not delete dist_win after 8 attempts.
    echo Close any SignPDF.exe started from inside dist_win, make sure no other
    echo build is running against the same folder, then re-run.
    pause
    exit /b 1
)

REM Build
echo.
echo Building SignPDF...
echo.
"%PY%" -m PyInstaller --clean --noconfirm SignPDF-Windows.spec

if errorlevel 1 (
    echo.
    echo ERROR: Build failed!
    pause
    exit /b 1
)

REM Verify
if not exist "dist_win\SignPDF\SignPDF.exe" (
    echo.
    echo ERROR: SignPDF.exe not found in dist_win\SignPDF\
    pause
    exit /b 1
)
echo.
echo ============================================================
echo   BUILD SUCCESSFUL!
echo.
echo   Output: %CD%\dist_win\SignPDF\SignPDF.exe
echo ============================================================
echo.

REM ------------------------------------------------------------
REM Installer. The exe on its own is not what gets shipped, so this
REM runs every time (build_windows.ps1 does the same).
REM ------------------------------------------------------------
echo Building installer...
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo ERROR: Inno Setup 6 not found, so NO installer was produced.
    echo Install it from https://jrsoftware.org/isinfo.php and re-run.
    pause
    exit /b 1
)
echo Using: %ISCC%
"%ISCC%" installer_windows.iss
if errorlevel 1 (
    echo ERROR: Installer build failed!
    pause
    exit /b 1
)
if not exist "dist_win\SignPDF-Setup-*.exe" (
    echo ERROR: ISCC reported success but no SignPDF-Setup-*.exe was produced.
    pause
    exit /b 1
)
echo.
echo ============================================================
echo   INSTALLER READY
echo.
for %%F in ("dist_win\SignPDF-Setup-*.exe") do echo   %CD%\dist_win\%%~nxF
echo ============================================================
echo.

popd
pause
exit /b 0

REM ============================================================
REM  Helpers
REM ============================================================

:purge_dir
REM %1 = folder to delete. One pass is not enough on the SMB share: rd
REM removes the files, but the directory entries linger for a moment and the
REM same command then reports "The directory is not empty". Nothing is
REM actually locked, so the next pass clears it. The old single retry was
REM what aborted the build with a misleading "files may be locked" message.
if not exist "%~1" exit /b 0
set _try=0
:purge_loop
set /a _try+=1
rmdir /s /q "%~1" >nul 2>&1
if not exist "%~1" exit /b 0
if %_try% GEQ 8 exit /b 1
if %_try%==4 goto :purge_move
ping -n 2 127.0.0.1 >nul
goto :purge_loop

:purge_move
REM Last resort: move it aside. The build needs the NAME free, not the disk
REM space. Do NOT bring back the robocopy /MIR trick that used to sit here:
REM /MIR copies the source root's ACL onto the destination, and a %TEMP%
REM folder's ACL is made of local SIDs that mean nothing on a network share.
REM It left dist_win impossible to list or rename and broke the Inno Setup
REM step with "I/O error 183".
set "_aside=%~1.old-%RANDOM%"
move "%~1" "%_aside%" >nul 2>&1
if not exist "%~1" (
    rmdir /s /q "%_aside%" >nul 2>&1
    exit /b 0
)
ping -n 2 127.0.0.1 >nul
goto :purge_loop
