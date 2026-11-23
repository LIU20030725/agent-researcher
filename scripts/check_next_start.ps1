# Controlled child PowerShell checks: npm and listener discovery are always replaced.
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot 'start-next-ui.ps1'
$tokens = $null; $parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile($target, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw ($parseErrors | Out-String) }
$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('next-start-check-' + [guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path (Join-Path $testRoot 'scripts') -Force)
foreach ($dir in @('.next', '.next-verify')) {
    [void](New-Item -ItemType Directory -Path (Join-Path $testRoot ('frontend/' + $dir)) -Force)
    Set-Content -LiteralPath (Join-Path $testRoot ('frontend/' + $dir + '/BUILD_ID')) -Value ('fixture-' + $dir) -Encoding utf8
}
Copy-Item -LiteralPath $target -Destination (Join-Path $testRoot 'scripts/start-next-ui.ps1')
$cases = @(
    @{ Name='occupied'; Occupied=$true; NativeCode=0; Verified=$true; Expected=1 },
    @{ Name='native-failure'; Occupied=$false; NativeCode=23; Verified=$true; Expected=23 },
    @{ Name='default-success'; Occupied=$false; NativeCode=0; Verified=$false; Expected=0 }
)
$results = @()
foreach ($case in $cases) {
    $listener = if ($case.Occupied) { '[pscustomobject]@{LocalPort=3100;OwningProcess=45678}' } else { '$null' }
    $switch = if ($case.Verified) { '-VerifiedBuild' } else { '' }
    $wrapper = @"
function Get-NetTCPConnection { param(`$State,`$ErrorAction) $listener }
function Get-Process { param(`$Id,`$ErrorAction) [pscustomobject]@{ProcessName='fixture-node'} }
function npm { Write-Output ('MOCK_NPM_ONLY:' + `$env:RESEARCH_UI_DIST_DIR); `$global:LASTEXITCODE=$($case.NativeCode) }
& (Join-Path `$PSScriptRoot 'scripts/start-next-ui.ps1') $switch
exit `$LASTEXITCODE
"@
    $wrapperPath = Join-Path $testRoot ($case.Name + '.ps1')
    Set-Content -LiteralPath $wrapperPath -Value $wrapper -Encoding utf8BOM
    $output = & (Join-Path $PSHOME 'pwsh.exe') -NoProfile -File $wrapperPath 2>&1 | Out-String
    $actual = $LASTEXITCODE
    if ($actual -ne $case.Expected) { throw ($case.Name + ' exit mismatch: ' + $actual + ' ' + $output) }
    if ($output -notmatch 'fixture-\.next') { throw 'Missing selected BUILD_ID' }
    if ($case.Occupied) {
        if ($output -notmatch '45678' -or $output -notmatch 'Ctrl\+C' -or $output -match 'MOCK_NPM_ONLY') { throw 'Occupied diagnostic/start guard failed' }
    } else {
        $expectedDir = if ($case.Verified) { '.next-verify' } else { '.next' }
        if (-not $output.Contains('MOCK_NPM_ONLY:' + $expectedDir)) { throw 'Wrong selected build' }
    }
    $results += [pscustomobject]@{case=$case.Name;exit_code=$actual;passed=$true}
}
$results | ConvertTo-Json
Write-Host 'Syntax and 3 controlled launch-script cases passed. No real npm, listener query, service start, or process stop.'
