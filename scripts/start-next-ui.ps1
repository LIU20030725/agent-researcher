param(
    [switch]$VerifiedBuild,
    [switch]$CanvasBuild,
    [ValidateSet('.next', '.next-verify', '.next-codex027', '.next-native', '.next-canvas045', '.next-agent046', '.next-canvas047', '.next-canvas048', '.next-canvas049', '.next-canvas050', '.next-canvas051', '.next-canvas052', '.next-canvas053', '.next-canvas054', '.next-canvas055', '.next-canvas056', '.next-canvas057', '.next-canvas058', '.next-canvas059', '.next-canvas060', '.next-canvas061', '.next-canvas062', '.next-canvas063', '.next-canvas064', '.next-canvas065', '.next-canvas066', '.next-canvas067', '.next-canvas068', '.next-canvas069', '.next-canvas070', '.next-canvas071', '.next-illustrated-023', '.next-depth-024-final', '.next-depth-024-release', '.next-parallel-025', '.next-parallel-025-mixed-r02', '.next-task-progress', '.next-progress-fallback')]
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
$selectedBuild = if ($BuildDir) { $BuildDir } elseif ($VerifiedBuild) { '.next-verify' } else { '.next-canvas071' }
if (-not $PSBoundParameters.ContainsKey('Backend')) {
    $Backend = if ($selectedBuild -in @('.next-canvas045', '.next-agent046', '.next-canvas047', '.next-canvas048', '.next-canvas049', '.next-canvas050', '.next-canvas051', '.next-canvas052', '.next-canvas053', '.next-canvas054', '.next-canvas055', '.next-canvas056', '.next-canvas057', '.next-canvas058', '.next-canvas059', '.next-canvas060', '.next-canvas061', '.next-canvas062', '.next-canvas063', '.next-canvas064', '.next-canvas065', '.next-canvas066', '.next-canvas067', '.next-canvas068', '.next-canvas069', '.next-canvas070', '.next-canvas071', '.next-illustrated-023', '.next-depth-024-final', '.next-depth-024-release', '.next-parallel-025', '.next-parallel-025-mixed-r02', '.next-task-progress', '.next-progress-fallback')) { 'http://127.0.0.1:8774' } else { 'http://127.0.0.1:8765' }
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
$runtimeManifestPath = Join-Path $buildDirectory ('static/' + $selectedBuildId + '/_buildManifest.js')
if (-not (Test-Path -LiteralPath $runtimeManifestPath -PathType Leaf)) { throw '所选构建缺少运行版本标识文件，请重新构建。' }
if ($selectedBuild -in @('.next-canvas048', '.next-canvas049', '.next-canvas050', '.next-canvas051', '.next-canvas052', '.next-canvas053', '.next-canvas054', '.next-canvas055', '.next-canvas056', '.next-canvas057', '.next-canvas058', '.next-canvas059', '.next-canvas060', '.next-canvas061', '.next-canvas062', '.next-canvas063', '.next-canvas064', '.next-canvas065', '.next-canvas066', '.next-canvas067', '.next-canvas068', '.next-canvas069', '.next-canvas070', '.next-canvas071', '.next-illustrated-023', '.next-depth-024-final', '.next-depth-024-release', '.next-parallel-025', '.next-parallel-025-mixed-r02', '.next-task-progress', '.next-progress-fallback')) {
    $appPaths = Get-Content -LiteralPath (Join-Path $buildDirectory 'server/app-paths-manifest.json') -Raw | ConvertFrom-Json
    if (-not $appPaths.PSObject.Properties['/(gr)/native/projects/[id]/page']) { throw '所选构建缺少项目画布路由，未启动。' }
}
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
    $runningMatches = $false
    try {
        $runningManifest = Invoke-WebRequest -UseBasicParsing -Uri ('http://127.0.0.1:3100/_next/static/' + $selectedBuildId + '/_buildManifest.js') -TimeoutSec 5
        $expectedManifest = Get-Content -LiteralPath $runtimeManifestPath -Raw
        if ($runningManifest.StatusCode -eq 200 -and $runningManifest.Content.Trim() -eq $expectedManifest.Trim()) {
            $runningMatches = $true
            Write-Host '运行版本检查：当前服务已加载所选构建，无需再次启动。'
        } else { Write-Host '运行版本检查：当前服务与所选构建不一致，请切换旧前端。' }
    } catch { Write-Host '运行版本检查：无法确认当前服务已加载所选构建；可能是旧版本或其他服务。' }
    if ($CheckOnly) {
        Write-Host '只读检查结束；未启动、停止或切换任何服务。'
        if ($runningMatches) { exit 0 }
        exit 1
    }
    if (-not $runningMatches) { Write-Host '请先确认上述 PID 属于你要停止的旧前端，在其终端按 Ctrl+C；确认端口释放后重新运行本脚本。不会自动终止任何进程。' }
    exit 1
}

Write-Host '端口 3100 当前没有监听 PID。'
try {
    $health = Invoke-RestMethod -Uri ($Backend + '/health') -TimeoutSec 5
    if ($health.status -ne 'ok') { throw '后端健康状态不是 ok。' }
} catch { throw ('所选调研后端未就绪：' + $Backend + '。未启动前端，也不会自动启动或替换后台服务。') }
Write-Host '调研后端健康检查通过。'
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
