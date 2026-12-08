param([string]$Python = "python")
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
& $Python -m PyInstaller --noconfirm --onefile --windowed --name "局部录屏_2.1" --manifest (Join-Path $PSScriptRoot "app.manifest") --icon (Join-Path $PSScriptRoot "recorder.ico") --version-file (Join-Path $PSScriptRoot "version_info.txt") --collect-all imageio_ffmpeg --collect-all pyaudiowpatch --distpath (Join-Path $projectRoot "交付") --workpath (Join-Path $projectRoot "build") --specpath $PSScriptRoot (Join-Path $PSScriptRoot "region_recorder.py")
if ($LASTEXITCODE -ne 0) { throw "应用打包失败" }
