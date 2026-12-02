[CmdletBinding()]
param(
    [string]$Output = (Join-Path $env:LOCALAPPDATA 'AgentResearcher/MediaCrawlerRuntime'),
    [string]$Python = '3.12',
    [string]$SourceCheckout,
    [switch]$Offline,
    [switch]$Register
)

$ErrorActionPreference = 'Stop'
$revision = '6b1f1693af27026be53044c6f091859c158e7c7b'
$reference = 'RESEARCH_MEDIACRAWLER_CONFIG'
$target = [IO.Path]::GetFullPath($Output)
$config = Join-Path $target 'mediacrawler-config.json'
$checkout = Join-Path $target 'checkout'
$git = (Get-Command git -CommandType Application).Source
$uv = (Get-Command uv -CommandType Application).Source

function Invoke-Tool([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ('Command failed (' + $LASTEXITCODE + '): ' + [IO.Path]::GetFileName($Executable))
    }
}

if (Test-Path -LiteralPath $target) { throw 'Choose a new output directory. Existing files are preserved.' }
if ($Offline -and -not $SourceCheckout) { throw 'Offline setup requires -SourceCheckout and a prepared uv cache.' }
if ($SourceCheckout) { $SourceCheckout = (Resolve-Path -LiteralPath $SourceCheckout).Path }
if ($Register) {
    $registered = [Environment]::GetEnvironmentVariable($reference, 'User')
    if ($registered -and $registered -ne $config) {
        throw 'An existing user configuration is registered. Prepare without -Register to preserve it.'
    }
}

New-Item -ItemType Directory -Path $target | Out-Null
if ($SourceCheckout) {
    Invoke-Tool $git @('clone', '--no-checkout', '--no-hardlinks', '--', $SourceCheckout, $checkout)
    Invoke-Tool $git @('-C', $checkout, 'checkout', '--detach', $revision)
} else {
    Invoke-Tool $git @('init', $checkout)
    Invoke-Tool $git @('-C', $checkout, 'remote', 'add', 'origin', 'https://github.com/NanmiCoder/MediaCrawler.git')
    Invoke-Tool $git @('-C', $checkout, 'fetch', '--depth', '1', 'origin', $revision)
    Invoke-Tool $git @('-C', $checkout, 'checkout', '--detach', $revision)
}

$sync = @('sync', '--directory', $checkout, '--locked', '--no-dev', '--no-python-downloads', '--python', $Python)
if ($Offline) { $sync += '--offline' }
Invoke-Tool $uv $sync
$interpreter = Join-Path $checkout '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $interpreter -PathType Leaf)) { throw 'MediaCrawler environment was not created.' }
Invoke-Tool $git @('-C', $checkout, 'diff-index', '--quiet', 'HEAD')

$settings = [ordered]@{enabled = $true; checkout = $checkout; python = $interpreter; commit = $revision; sessions = @{}}
[IO.File]::WriteAllText($config, ($settings | ConvertTo-Json -Depth 4), [Text.UTF8Encoding]::new($false))
if ($Register) { [Environment]::SetEnvironmentVariable($reference, $config, 'User') }
Write-Output $config
