<#
.SYNOPSIS
    Sets up the Windows Control MCP (desktop-control) virtual environment,
    dependencies, and Antigravity global mcp_config.json registration.
.PARAMETER SkipConfig
    Create/update .venv and install dependencies without modifying
    ~/.gemini/config/mcp_config.json.
.PARAMETER ConfigPath
    Optional custom path to mcp_config.json (defaults to ~/.gemini/config/mcp_config.json).
#>
[CmdletBinding()]
param(
    [switch]$SkipConfig,
    [string]$ConfigPath = (Join-Path $env:USERPROFILE ".gemini\config\mcp_config.json")
)

$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $RepoDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$ServerScript = Join-Path $RepoDir "server.py"
$Requirements = Join-Path $RepoDir "requirements.txt"

Write-Host "=== Windows Control MCP Setup ===" -ForegroundColor Cyan
Write-Host "Repository: $RepoDir"

# 1. Locate Python 3.10+
$BasePython = $null
foreach ($candidate in @("python", "py")) {
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($cmd) {
        if ($candidate -eq "py") {
            $ver = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.10") {
                $BasePython = @("py", "-3")
                break
            }
        } else {
            $ver = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and [version]$ver -ge [version]"3.10") {
                $BasePython = @("python")
                break
            }
        }
    }
}

if (-not $BasePython) {
    throw "Python 3.10+ is required and was not found on PATH."
}

# 2. Create virtual environment if missing
if (-not (Test-Path $VenvPython)) {
    Write-Host "[1/4] Creating virtual environment at $VenvDir..." -ForegroundColor Yellow
    if ($BasePython.Count -eq 2) {
        & $BasePython[0] $BasePython[1] -m venv $VenvDir
    } else {
        & $BasePython[0] -m venv $VenvDir
    }
    if ($LASTEXITCODE -ne 0) { throw "Failed to create virtual environment." }
} else {
    Write-Host "[1/4] Virtual environment already exists." -ForegroundColor Green
}

# 3. Install dependencies
Write-Host "[2/4] Installing dependencies from requirements.txt..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip --quiet
if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip." }
& $VenvPython -m pip install -r $Requirements --quiet
if ($LASTEXITCODE -ne 0) { throw "Failed to install requirements." }

# 4. Smoke test imports (including tkinter for floating HUD)
Write-Host "[3/4] Verifying server, HUD, and tkinter imports..." -ForegroundColor Yellow
& $VenvPython -c "import sys, tkinter; sys.path.insert(0, r'$RepoDir'); import server, guard_hud; print('Imports OK')"
if ($LASTEXITCODE -ne 0) { throw "Import verification failed." }

# 5. Register in mcp_config.json (preserving any existing servers)
$ServerEntry = [ordered]@{
    command = $VenvPython
    args    = @($ServerScript)
}

if ($SkipConfig) {
    Write-Host "[4/4] Skipped mcp_config.json update (-SkipConfig)." -ForegroundColor Cyan
    $Preview = [ordered]@{ mcpServers = [ordered]@{ "desktop-control" = $ServerEntry } }
    Write-Host ($Preview | ConvertTo-Json -Depth 5)
} else {
    Write-Host "[4/4] Updating $ConfigPath..." -ForegroundColor Yellow
    $ConfigDir = Split-Path -Parent $ConfigPath
    if (-not (Test-Path $ConfigDir)) {
        New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
    }

    $ConfigObj = $null
    if (Test-Path $ConfigPath) {
        $Raw = Get-Content -Path $ConfigPath -Raw -Encoding UTF8
        if ($Raw.Trim().Length -gt 0) {
            $ConfigObj = $Raw | ConvertFrom-Json
        }
    }
    if (-not $ConfigObj) {
        $ConfigObj = [PSCustomObject]@{}
    }
    if (-not ($ConfigObj.PSObject.Properties.Name -contains "mcpServers") -or -not $ConfigObj.mcpServers) {
        $ConfigObj | Add-Member -NotePropertyName "mcpServers" -NotePropertyValue ([PSCustomObject]@{}) -Force
    }

    $EntryObj = [PSCustomObject]$ServerEntry
    $ConfigObj.mcpServers | Add-Member -NotePropertyName "desktop-control" -NotePropertyValue $EntryObj -Force

    $JsonText = $ConfigObj | ConvertTo-Json -Depth 10
    [System.IO.File]::WriteAllText($ConfigPath, $JsonText + "`n", (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Registered 'desktop-control' in $ConfigPath" -ForegroundColor Green
}

Write-Host ""
Write-Host "Setup complete!" -ForegroundColor Green
Write-Host "Next step: In Antigravity IDE, open 'Manage MCP Servers' and click Refresh." -ForegroundColor Cyan
Write-Host "Hotkeys while agent is active: Ctrl+Alt+U (Unlock) | Ctrl+Alt+L (Re-lock) | Ctrl+Alt+Space (Toggle)"
