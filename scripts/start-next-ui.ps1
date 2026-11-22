param([switch]$VerifiedBuild)
$ErrorActionPreference = 'Stop'
$frontendRoot = Join-Path $PSScriptRoot '../frontend'
$selectedBuild = if ($VerifiedBuild) { '.next-verify' } else { '.next' }
$env:RESEARCH_UI_DIST_DIR = $selectedBuild
if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot ($selectedBuild + '/BUILD_ID')))) {
    throw ('Missing BUILD_ID in ' + $selectedBuild + '. Build the selected directory before starting.')
}
$env:RESEARCH_UI_BACKEND = 'http://127.0.0.1:8765'
$env:RESEARCH_UI_ALLOW_WRITES = '1'
Push-Location -LiteralPath $frontendRoot
try {
    npm run start
} finally {
    Pop-Location
}
