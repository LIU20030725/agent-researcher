param(
    [switch]$VerifiedBuild,
    [switch]$CanvasBuild,
    [ValidateSet('.next', '.next-verify', '.next-codex027', '.next-native', '.next-canvas045', '.next-agent046', '.next-canvas047')]
    [string]$BuildDir,
    [string]$Backend,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
# Handle native failures explicitly, consistently across PowerShell versions.
$PSNativeCommandUseErrorActionPreference = $false
$frontendRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../frontend')).Path
$buildChoices = @($VerifiedBuild.IsPresent, $CanvasBuild.IsPresent, $PSBoundParameters.ContainsKey('BuildDir'))
if (@($buildChoices | Where-Object { $_ }).Count -gt 1) {
    throw 'VerifiedBuild、CanvasBuild 和 BuildDir 只能选择一个。'
}
$selectedBuild = if ($BuildDir) { $BuildDir } elseif ($CanvasBuild) { '.next-canvas045' } elseif ($VerifiedBuild) { '.next-verify' } else { '.next' }
if (-not $PSBoundParameters.ContainsKey('Backend')) {
    $Backend = if ($selectedBuild -in @('.next-canvas045', '.next-agent046', '.next-canvas047')) { 'http://127.0.0.1:8774' } else { 'http://127.0.0.1:8765' }
}
$backendUri = $null
if (-not [Uri]::TryCreate($Backend, [UriKind]::Absolute, [ref]$backendUri) -or
    $backendUri.Scheme -ne 'http' -or $backendUri.Host -notin @('127.0.0.1', 'localhost') -or
    $backendUri.UserInfo -or $backendUri.AbsolutePath -ne '/' -or $backendUri.Query -or $backendUri.Fragment) {
    throw 'Backend 必须是无凭据、路径或查询参数的本机 HTTP 地址。'
}
$Backend = $Backend.TrimEnd('/')
$buildDirectory = Join-Path $frontendRoot $selectedBuild
$buildIdPath = Join-Path $buildDirectory 'BUILD_ID'
if (-not (Test-Path -LiteralPath $buildIdPath -PathType Leaf)) {
    throw ('缺少 BUILD_ID：' + $buildDirectory + '。请先构建所选目录。')
}
$selectedBuildId = (Get-Content -LiteralPath $buildIdPath -Raw).Trim()
if (-not $selectedBuildId) { throw ('BUILD_ID 为空：' + $buildIdPath) }
Write-Host ('选定构建目录：' + $buildDirectory)
Write-Host ('选定 BUILD_ID：' + $selectedBuildId)
Write-Host ('选定后端：' + $Backend)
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

Write-Host '端口 3100 当前没有监听 PID。'
if ($CheckOnly) {
    Write-Host '只读检查结束；未启动服务，未改变环境变量。'
    exit 0
}

$env:RESEARCH_UI_DIST_DIR = $selectedBuild
$env:RESEARCH_UI_BACKEND = $Backend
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
