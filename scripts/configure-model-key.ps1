param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$secretPath = Join-Path $projectRoot 'work/model-gateway-key.dpapi'
if ($CheckOnly) {
    Write-Host ('本机加密凭据已保存：' + (Test-Path -LiteralPath $secretPath -PathType Leaf))
    exit 0
}
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw '此入口仅支持 Windows 当前用户加密存储。' }
Write-Host '仅配置 https://token.x2robot.com:13033 的模型 API Key。不会调用模型，不会展示密钥。'
$secureKey = Read-Host '请粘贴网关 API Key（输入隐藏，不是 Codex 登录密码）' -AsSecureString
try {
    if ($secureKey.Length -eq 0) { throw '未输入密钥，未保存。' }
    $null = New-Item -ItemType Directory -Path (Split-Path -Parent $secretPath) -Force
    ConvertFrom-SecureString -SecureString $secureKey | Set-Content -LiteralPath $secretPath -Encoding utf8
    Write-Host '已用 Windows 当前用户加密保存到项目 work 目录（不进入 Git）。'
    Write-Host '没有发送任何模型请求。可以回到聊天告知“密钥已配置”。'
} finally { $secureKey.Dispose() }
