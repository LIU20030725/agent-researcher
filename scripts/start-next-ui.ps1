$ErrorActionPreference = 'Stop'
$frontendRoot = Join-Path $PSScriptRoot '../frontend'
if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot '.next/BUILD_ID'))) {
    throw 'Build the UI first: npm run build --prefix frontend'
}
$env:RESEARCH_UI_BACKEND = 'http://127.0.0.1:8765'
$env:RESEARCH_UI_ALLOW_WRITES = '1'
Push-Location -LiteralPath $frontendRoot
try {
    npm run start
} finally {
    Pop-Location
}
