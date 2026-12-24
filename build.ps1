param(
    [string]$Python = "python",
    [string]$BuildVenv = "",
    [string]$DistDir = ""
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $BuildVenv) {
    $BuildVenv = Join-Path $ProjectDir ".build-venv"
}
if (-not $DistDir) {
    $DistDir = Join-Path (Split-Path -Parent $ProjectDir) "release"
}
$BuildPython = Join-Path $BuildVenv "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $BuildPython)) {
    Write-Host "Creating isolated build environment..."
    & $Python -m venv $BuildVenv
    if ($LASTEXITCODE -ne 0) { throw "Could not create build environment." }
}

Write-Host "Installing build dependencies..."
& $BuildPython -m pip install --disable-pip-version-check --no-input -r (Join-Path $ProjectDir "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install build dependencies." }

$WorkDir = Join-Path $env:TEMP "public-audio-downloader-pyinstaller"
New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
Push-Location $ProjectDir
try {
    & $BuildPython -m PyInstaller --noconfirm --clean --distpath $DistDir --workpath $WorkDir (Join-Path $ProjectDir "PublicAudioDownloader.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
} finally {
    Pop-Location
}

$Executable = Join-Path $DistDir "PublicAudioDownloader.exe"
if (-not (Test-Path -LiteralPath $Executable)) {
    throw "Build finished without the expected executable."
}
$File = Get-Item -LiteralPath $Executable
Write-Host ("Built: {0} ({1:N1} MB)" -f $File.FullName, ($File.Length / 1MB))