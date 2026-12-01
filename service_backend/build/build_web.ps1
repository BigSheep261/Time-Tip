param(
    [string]$PnpmExe = 'pnpm.cmd',
    [switch]$SkipDependencies,
    [string]$StagingDirectory
)

$ErrorActionPreference = 'Stop'
$backendRoot = Split-Path -Parent $PSScriptRoot
$webRoot = Join-Path $backendRoot 'backend_web'
$pnpm = (Get-Command $PnpmExe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source

if ($StagingDirectory) {
    $outDir = Join-Path (Get-Item -LiteralPath $StagingDirectory).FullName 'backend_web'
    if (Test-Path -LiteralPath $outDir) { throw "Web staging output already exists: $outDir" }
    $viteArgs = @('--outDir', $outDir)
} else {
    $outDir = Join-Path $backendRoot 'dist\backend_web'
    $viteArgs = @('--outDir', $outDir, '--emptyOutDir')
}

Push-Location -LiteralPath $webRoot
try {
    if (-not $SkipDependencies) {
        & $pnpm install --frozen-lockfile
        if ($LASTEXITCODE -ne 0) { throw "Web dependency installation failed, exit code $LASTEXITCODE." }
    }

    & $pnpm run build @viteArgs
    if ($LASTEXITCODE -ne 0) { throw "Web build failed, exit code $LASTEXITCODE." }
    if (-not (Test-Path -LiteralPath (Join-Path $outDir 'index.html') -PathType Leaf)) {
        throw "Web output is missing index.html: $outDir"
    }

    Write-Host "Web output: $outDir"
} finally {
    Pop-Location
}
