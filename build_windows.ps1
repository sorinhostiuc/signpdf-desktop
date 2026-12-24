# ============================================================
# SignPDF — Windows Build Script (PowerShell)
# Creates SignPDF.exe with all dependencies bundled,
# then optionally builds an Inno Setup installer.
# ============================================================
#
# Prerequisites:
#   1. Python 3.10+ installed and on PATH
#   2. (Optional) Inno Setup 6 installed for installer creation
#
# The build runs inside a dedicated virtual environment holding ONLY the
# packages from requirements.txt. This is not cosmetic: PyInstaller bundles
# whatever it finds reachable in the interpreter, and building against a
# general-purpose Python produced an 8.6 GB bundle (torch alone was 8.1 GB,
# reached through pymupdf.table -> pandas). The venv is created and populated
# automatically on first run.
#
# Usage:
#   .\build_windows.ps1               # Build exe + installer
#   .\build_windows.ps1 -NoInstaller  # Stop after the exe
#   .\build_windows.ps1 -RefreshVenv  # Recreate the venv from scratch
#   .\build_windows.ps1 -NoVenv       # Use the Python on PATH (not recommended)
# ============================================================

param(
    [switch]$Installer,
    [switch]$NoInstaller,
    [switch]$Clean,
    [switch]$RefreshVenv,
    [switch]$NoVenv,
    [string]$VenvPath = "$env:USERPROFILE\.venvs\signpdf-win"
)

$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  SignPDF — Windows Build" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

# ── Check prerequisites ──────────────────────────────────────────────────
Write-Host "Checking prerequisites..." -ForegroundColor Yellow

try {
    $pyver = python --version 2>&1
    Write-Host "  Python: $pyver" -ForegroundColor Green
} catch {
    Write-Host "  ERROR: Python not found. Install Python 3.10+ and add to PATH." -ForegroundColor Red
    exit 1
}

# ── Build interpreter: dedicated venv unless -NoVenv ─────────────────────
if ($NoVenv) {
    $py = "python"
    Write-Host "  Build venv: DISABLED (-NoVenv) — bundle may be very large" -ForegroundColor Yellow
} else {
    if ($RefreshVenv -and (Test-Path $VenvPath)) {
        Write-Host "  Removing existing venv: $VenvPath" -ForegroundColor Yellow
        Remove-Item -Recurse -Force $VenvPath
    }

    $py = Join-Path $VenvPath "Scripts\python.exe"

    if (-not (Test-Path $py)) {
        Write-Host "  Creating build venv: $VenvPath" -ForegroundColor Yellow
        python -m venv $VenvPath
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  ERROR: Could not create the virtual environment." -ForegroundColor Red
            exit 1
        }
        Write-Host "  Installing requirements.txt + pyinstaller (takes a few minutes)..." -ForegroundColor Yellow
        & $py -m pip install --upgrade pip --quiet
        & $py -m pip install -r requirements.txt pyinstaller
        if ($LASTEXITCODE -ne 0) {
            Write-Host "  ERROR: Dependency installation failed." -ForegroundColor Red
            exit 1
        }
    }
    Write-Host "  Build venv: $VenvPath" -ForegroundColor Green
}

try {
    $piVer = & $py -m PyInstaller --version 2>&1
    Write-Host "  PyInstaller: $piVer" -ForegroundColor Green
} catch {
    Write-Host "  Installing PyInstaller..." -ForegroundColor Yellow
    & $py -m pip install pyinstaller
}

# ── Clean ────────────────────────────────────────────────────────────────
# Only the Windows artefacts. NEVER touch dist/ or build/SignPDF — those
# belong to the macOS build and its .framework symlinks cannot be deleted
# from Windows over SMB anyway (WinError 5 / WinError 145).
function Remove-BuildTree {
    <#
        Delete a build folder that lives on the SMB share.

        Two reasons a single pass is not enough:

        1. `rd /s /q` removes the files, but over SMB the directory entries
           linger for a moment and the same command then fails with "The
           directory is not empty". Nothing is locked; the next pass clears
           it. This is what used to abort the build with a misleading
           "files may be locked" message.
        2. Remove-Item is worse, not better: it walks the tree file by file
           and gives up with "Access is denied" long before `rd` would.

        Last resort is a rename: the build needs the NAME free, not the disk
        space, and moving a folder aside costs one directory entry rewrite.

        Do NOT bring back the robocopy /MIR trick that used to sit here. /MIR
        copies the source root's ACL onto the destination root, and the ACL of
        a folder under %TEMP% is made of local SIDs that mean nothing on a
        network share. It left dist_win on the share impossible to list, to
        rename or to read the permissions of, and the Inno Setup step then
        died with "I/O error 183".
    #>
    param([Parameter(Mandatory)][string]$Path)

    if (-not (Test-Path $Path)) { return $true }
    $full = (Resolve-Path $Path).Path

    for ($attempt = 1; $attempt -le 8; $attempt++) {
        cmd /c "rd /s /q `"$full`"" 2>&1 | Out-Null
        if (-not (Test-Path $full)) { return $true }

        if ($attempt -eq 4) {
            $aside = "$full.old-" + [guid]::NewGuid().ToString('N').Substring(0, 8)
            cmd /c "move `"$full`" `"$aside`"" 2>&1 | Out-Null
            if (-not (Test-Path $full)) {
                # Best effort: the build can go ahead either way.
                cmd /c "rd /s /q `"$aside`"" 2>&1 | Out-Null
                return $true
            }
        }
        Start-Sleep -Milliseconds 400
    }
    return (-not (Test-Path $full))
}

Write-Host ""
Write-Host "Cleaning previous Windows build..." -ForegroundColor Yellow
foreach ($dir in @("build\SignPDF-Windows", "dist_win")) {
    if (-not (Remove-BuildTree $dir)) {
        $full = (Resolve-Path $dir).Path
        Write-Host "  ERROR: could not delete $dir after 8 attempts." -ForegroundColor Red
        # Name the culprit instead of guessing. A process running straight
        # out of the build folder is the only thing that can really hold it.
        $holders = Get-Process -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -and $_.Path.StartsWith($full, [StringComparison]::OrdinalIgnoreCase) }
        if ($holders) {
            Write-Host "  Held by:" -ForegroundColor Red
            $holders | ForEach-Object { Write-Host "    PID $($_.Id)  $($_.Path)" -ForegroundColor Red }
            Write-Host "  Close those, then re-run." -ForegroundColor Red
        } else {
            Write-Host "  No process is holding it. Another build is probably running against" -ForegroundColor Red
            Write-Host "  the same folder (a second build_windows.bat / .ps1). Wait for it to" -ForegroundColor Red
            Write-Host "  finish and re-run." -ForegroundColor Red
        }
        exit 1
    }
}

# ── Build ────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "Building SignPDF..." -ForegroundColor Yellow
Write-Host ""

& $py -m PyInstaller --clean --noconfirm SignPDF-Windows.spec

if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "ERROR: Build failed!" -ForegroundColor Red
    exit 1
}

# ── Verify ───────────────────────────────────────────────────────────────
$exePath = "dist_win\SignPDF\SignPDF.exe"
if (Test-Path $exePath) {
    $size = (Get-Item $exePath).Length
    $sizeMB = [math]::Round($size / 1MB, 1)
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "  BUILD SUCCESSFUL!" -ForegroundColor Green
    Write-Host ""
    Write-Host "  Output: $exePath"
    Write-Host "  Size:   $sizeMB MB"
    Write-Host "============================================================" -ForegroundColor Green
} else {
    Write-Host "ERROR: SignPDF.exe not found!" -ForegroundColor Red
    exit 1
}

# ── Build Inno Setup Installer ───────────────────────────────────────────
# Built by default: the exe on its own is not what gets shipped. Use
# -NoInstaller to stop after the exe. (-Installer is kept so old habits and
# shortcuts keep working, but it is no longer needed.)
if (-not $NoInstaller) {
    Write-Host ""
    Write-Host "Building installer..." -ForegroundColor Yellow

    # Find Inno Setup compiler
    $iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1

    if (-not $iscc) {
        Write-Host "  ERROR: Inno Setup 6 not found, so NO installer was produced." -ForegroundColor Red
        Write-Host "  Install it from https://jrsoftware.org/isinfo.php and re-run." -ForegroundColor Red
        exit 1
    } else {
        Write-Host "  Using: $iscc" -ForegroundColor Green
        & $iscc "installer_windows.iss"

        if ($LASTEXITCODE -ne 0) {
            Write-Host "  ERROR: Installer build failed!" -ForegroundColor Red
            exit 1
        }
        $installerPath = Get-ChildItem "dist_win\SignPDF-Setup-*.exe" -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (-not $installerPath) {
            # ISCC reported success but produced nothing: treat it as a
            # failure instead of ending on "Done!" with no installer.
            Write-Host "  ERROR: ISCC reported success but no SignPDF-Setup-*.exe was produced." -ForegroundColor Red
            exit 1
        }
        $iSize = [math]::Round($installerPath.Length / 1MB, 1)
        Write-Host ""
        Write-Host "============================================================" -ForegroundColor Green
        Write-Host "  INSTALLER READY" -ForegroundColor Green
        Write-Host ""
        Write-Host "  $($installerPath.FullName)"
        Write-Host "  Size: $iSize MB"
        Write-Host "============================================================" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "Done!" -ForegroundColor Cyan
