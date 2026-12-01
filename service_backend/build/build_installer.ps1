param(
    [string]$PythonExe = 'python.exe',
    [string]$PnpmExe = 'pnpm.cmd',
    [string]$NsisExe
)

$ErrorActionPreference = 'Stop'
$backendRoot = Split-Path -Parent $PSScriptRoot
$coreRoot = Join-Path $backendRoot 'service_core'
$dist = Join-Path $backendRoot 'dist'
$installerName = 'Time-Tip-Service-Setup.exe'
$python = (Get-Command $PythonExe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) {
    throw "The .NET Framework x64 C# compiler was not found: $csc"
}

if (-not $NsisExe) {
    $nsisCommand = Get-Command makensis.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($nsisCommand) {
        $NsisExe = $nsisCommand.Source
    } else {
        $NsisExe = @(
            "$env:ProgramFiles\NSIS\makensis.exe"
            "${env:ProgramFiles(x86)}\NSIS\makensis.exe"
            "$env:ProgramFiles\NSIS\NSIS2.51\Bin\makensis.exe"
        ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    }
}
if (-not $NsisExe) { throw 'makensis.exe was not found. Install NSIS or specify -NsisExe.' }
$nsis = (Get-Command $NsisExe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source

function Invoke-BuildTool {
    param([string]$Step, [string]$Executable, [string[]]$Arguments)

    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Step failed, exit code $LASTEXITCODE." }
}

$workRoot = (New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot '.work')).FullName
$stage = (New-Item -ItemType Directory -Path (Join-Path $workRoot ([Guid]::NewGuid().ToString('N')))).FullName
try {
    Invoke-BuildTool 'Windows x64 Python check' $python @('-c', "import sysconfig; assert sysconfig.get_platform() == 'win-amd64', 'Windows x64 Python is required'")

    & (Join-Path $PSScriptRoot 'build_web.ps1') -PnpmExe $PnpmExe -StagingDirectory $stage

    $venv = Join-Path $stage 'venv'
    Invoke-BuildTool 'Python build environment' $python @('-m', 'venv', $venv)
    $buildPython = Join-Path $venv 'Scripts\python.exe'
    Invoke-BuildTool 'Python dependencies' $buildPython @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', (Join-Path $coreRoot 'requirements.txt'))

    Invoke-BuildTool 'Core packaging' $buildPython @(
        '-m', 'PyInstaller', '--noconfirm', '--onedir', '--name', 'TimeTipCore',
        '--paths', $backendRoot, '--distpath', $stage,
        '--workpath', (Join-Path $stage 'pyinstaller'), '--specpath', $stage,
        (Join-Path $coreRoot 'run_core_bootstrap.py')
    )

    Invoke-BuildTool 'Windows service compilation' $csc @(
        '/nologo', '/target:exe', '/platform:x64', '/optimize+', '/reference:System.ServiceProcess.dll',
        ('/out:' + (Join-Path $stage 'TimeTipService.exe')), (Join-Path $coreRoot 'windows_service.cs')
    )

    Invoke-BuildTool 'NSIS installer' $nsis @("/DSTAGE_DIR=$stage", (Join-Path $PSScriptRoot 'installer.nsi'))
    New-Item -ItemType Directory -Force -Path $dist | Out-Null
    Move-Item -LiteralPath (Join-Path $stage $installerName) -Destination (Join-Path $dist $installerName) -Force
    Write-Host "Installer: $(Join-Path $dist $installerName)"
} finally {
    $resolvedStage = (Resolve-Path -LiteralPath $stage).ProviderPath
    $resolvedWorkRoot = (Resolve-Path -LiteralPath $workRoot).ProviderPath.TrimEnd('\')
    if ((Split-Path -Parent $resolvedStage) -eq $resolvedWorkRoot) {
        Remove-Item -LiteralPath $resolvedStage -Recurse -Force
    }
}
