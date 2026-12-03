$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot 'work/parallel-v025-mixed-r02-venv/Scripts/python.exe'
$uiScript = Join-Path $PSScriptRoot 'start-next-ui.ps1'
$uiBuild = '.next-parallel-025-mixed-r02'
$logRoot = Join-Path $projectRoot 'state'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$env:RESEARCH_DB = Join-Path $projectRoot 'state/canvas-045-live.sqlite3'
$env:RESEARCH_SERVICE_URL = 'http://127.0.0.1:8774'
$env:RESEARCH_UI_ORIGIN = 'http://127.0.0.1:3100'
if (-not $env:RESEARCH_X_PROXY -and -not [Environment]::GetEnvironmentVariable('RESEARCH_X_PROXY', 'User')) {
    # Existing local proxy verified for X on 2026-12-02; explicit overrides win.
    $env:RESEARCH_X_PROXY = 'http://127.0.0.1:4780'
}
foreach ($setting in @('RESEARCH_MEDIACRAWLER_CONFIG', 'RESEARCH_YOUTUBE_PROXY', 'RESEARCH_X_PROXY', 'RESEARCH_X_ACCOUNTS_DB')) {
    $userValue = [Environment]::GetEnvironmentVariable($setting, 'User')
    if ($userValue -and -not [Environment]::GetEnvironmentVariable($setting, 'Process')) {
        [Environment]::SetEnvironmentVariable($setting, $userValue, 'Process')
    }
}

function Test-Backend {
    try {
        & $pythonPath -c "import sys; from research_service.launcher import healthy; sys.exit(0 if healthy('http://127.0.0.1:8774') else 1)" 2>$null
        return $LASTEXITCODE -eq 0
    }
    catch { return $false }
}
function Test-Frontend {
    try {
        $buildDir = Join-Path $projectRoot ('frontend/' + $uiBuild)
        $buildId = (Get-Content -LiteralPath (Join-Path $buildDir 'BUILD_ID') -Raw).Trim()
        $manifest = 'static/' + $buildId + '/_buildManifest.js'
        $expected = Get-Content -LiteralPath (Join-Path $buildDir $manifest) -Raw
        $actual = Invoke-WebRequest ('http://127.0.0.1:3100/_next/' + $manifest) -UseBasicParsing -TimeoutSec 2
        return $actual.StatusCode -eq 200 -and $actual.Content.Trim() -eq $expected.Trim()
    }
    catch { return $false }
}
function Assert-PortFree([int]$Port) {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $Port is occupied but the service is not ready. No existing process was stopped."
    }
}
try {
    if (-not (Test-Path -LiteralPath $pythonPath)) { throw "Python not found: $pythonPath" }
    Set-Location -LiteralPath $projectRoot
    if (-not (Test-Backend)) {
        Assert-PortFree 8774
        Write-Host 'Starting Agent Researcher backend...'
        $env:RESEARCH_DB = Join-Path $projectRoot 'state/canvas-045-live.sqlite3'
        $env:RESEARCH_UI_ORIGIN = 'http://127.0.0.1:3100'
        $backendProcess = Start-Process -FilePath $pythonPath -ArgumentList @('-m','uvicorn','research_service.app:app','--host','127.0.0.1','--port','8774') -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput "$logRoot/launcher-$stamp-backend.out.log" -RedirectStandardError "$logRoot/launcher-$stamp-backend.err.log" -PassThru
        $deadline = (Get-Date).AddSeconds(60)
        while (-not (Test-Backend)) {
            if ($backendProcess.HasExited -or (Get-Date) -gt $deadline) { throw "Backend did not start. See $logRoot/launcher-$stamp-backend.err.log" }
            Start-Sleep -Seconds 1
        }
    }
    Write-Host 'Backend ready.'
    if (-not (Test-Frontend)) {
        Assert-PortFree 3100
        Write-Host 'Starting Agent Researcher interface...'
        $uiProcess = Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile','-File',('"' + $uiScript + '"'),'-BuildDir',$uiBuild,'-Backend','http://127.0.0.1:8774') -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput "$logRoot/launcher-$stamp-ui.out.log" -RedirectStandardError "$logRoot/launcher-$stamp-ui.err.log" -PassThru
        $deadline = (Get-Date).AddSeconds(60)
        while (-not (Test-Frontend)) {
            if ($uiProcess.HasExited -or (Get-Date) -gt $deadline) { throw "Interface did not start. See $logRoot/launcher-$stamp-ui.err.log and .out.log" }
            Start-Sleep -Seconds 1
        }
    }
    Write-Host 'Ready: http://127.0.0.1:3100'
    Start-Process 'http://127.0.0.1:3100'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Read-Host 'Press Enter to close'
    exit 1
}
