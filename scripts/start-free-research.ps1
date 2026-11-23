param(
    [string]$BilibiliPython,
    [string]$PublicProxy
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot '.venv/Scripts/python.exe'
if (@(Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue).Count) {
    throw '端口 8765 已占用；未停止任何进程，也未切换配置。'
}
if ($BilibiliPython) {
    $signerPath = (Resolve-Path -LiteralPath $BilibiliPython).Path
    $version = & $signerPath -I -c "import importlib.metadata; print(importlib.metadata.version('bilibili-api-python'))"
    if ($LASTEXITCODE -ne 0 -or $version.Trim() -ne '17.4.2') { throw 'B站签名依赖必须为已安装的 17.4.2；未自动安装。' }
    $env:BILIBILI_RAW_PYTHON = $signerPath
}
if ($PublicProxy) {
    $proxyUri = [uri]$PublicProxy
    if ($proxyUri.Scheme -ne 'http' -or $proxyUri.Host -notin @('127.0.0.1','localhost') -or $proxyUri.UserInfo -or $proxyUri.AbsolutePath -ne '/' -or $proxyUri.Query -or $proxyUri.Fragment) {
        throw '这里只接受明确选择的既有本机 HTTP 代理；不新建代理、不接受凭据。'
    }
    $env:YOUTUBE_PUBLIC_PROXY = $PublicProxy
    $env:PATENTS_PUBLIC_PROXY = $PublicProxy
}
$env:PATENTS_PUBLIC_ENABLED = '1'
Write-Host '启用公开专利适配器；来源仍须在页面明确选择。配置成功不代表真实访问成功。'
Write-Host '不自动配置 X 登录、模型 API 或收费检索；网页保持既有配置。'
Push-Location -LiteralPath $projectRoot
try {
    & $pythonPath -m uvicorn research_service.app:app --host 127.0.0.1 --port 8765
    $serviceExit = $LASTEXITCODE
} finally { Pop-Location }
exit $serviceExit
