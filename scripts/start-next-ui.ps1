param([switch]$VerifiedBuild)
$ErrorActionPreference = 'Stop'
# Handle native failures explicitly, consistently across PowerShell versions.
$PSNativeCommandUseErrorActionPreference = $false
$frontendRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../frontend')).Path
$selectedBuild = if ($VerifiedBuild) { '.next-verify' } else { '.next' }
$buildDirectory = Join-Path $frontendRoot $selectedBuild
$buildIdPath = Join-Path $buildDirectory 'BUILD_ID'
if (-not (Test-Path -LiteralPath $buildIdPath -PathType Leaf)) {
    throw ('缺少 BUILD_ID：' + $buildDirectory + '。请先构建所选目录。')
}
$selectedBuildId = (Get-Content -LiteralPath $buildIdPath -Raw).Trim()
if (-not $selectedBuildId) { throw ('BUILD_ID 为空：' + $buildIdPath) }
Write-Host ('选定构建目录：' + $buildDirectory)
Write-Host ('选定 BUILD_ID：' + $selectedBuildId)
Write-Host '目标地址：http://127.0.0.1:3100（此处仅为启动计划，尚未确认服务启动）'

$listeners = @(Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object { $_.LocalPort -eq 3100 })
if ($listeners.Count -gt 0) {
    Write-Host '端口 3100 已被占用，本次没有启动或切换前端。'
    foreach ($ownerId in @($listeners.OwningProcess | Sort-Object -Unique)) {
        $owner = Get-Process -Id $ownerId -ErrorAction SilentlyContinue
        $ownerName = if ($owner) { $owner.ProcessName } else { '进程已退出或不可查询' }
        Write-Host ('占用 PID：' + $ownerId + '；进程名：' + $ownerName)
    }
    Write-Host '请先确认上述 PID 属于你要停止的旧前端，在其终端按 Ctrl+C；确认端口释放后重新运行本脚本。不会自动终止任何进程。'
    exit 1
}

$env:RESEARCH_UI_DIST_DIR = $selectedBuild
$env:RESEARCH_UI_BACKEND = 'http://127.0.0.1:8765'
$env:RESEARCH_UI_ALLOW_WRITES = '1'
Push-Location -LiteralPath $frontendRoot
try {
    npm run start
    $nextExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($nextExitCode -ne 0) {
    Write-Host ('前端启动/运行失败，npm 退出码：' + $nextExitCode + '。不能据此认为已经切换到所选构建。')
}
exit $nextExitCode
