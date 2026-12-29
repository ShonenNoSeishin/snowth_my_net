# snowth_my_net, portable edition (Windows). Started by snowth-portable.cmd.
#
# The first start downloads uv (one program, checked against the SHA-256 below), a Python and the
# libraries of uv.lock (each checked against its hash there). Everything goes into .portable\ in
# this folder: no administrator rights, nothing installed on the computer, no network needed
# afterwards. Missions are encrypted files in missions\, exports go to exports\.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Here = $PSScriptRoot
$Box = Join-Path $Here '.portable'
$UvVersion = '0.12.15'
$Python = '3.13'

function Stop-Here([string]$Message) {
    Write-Host "snowth-portable: $Message" -ForegroundColor Red
    exit 1
}

if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {
    $Target = 'aarch64-pc-windows-msvc'
    $Sha = 'a37c8e96cb1260488c8510b64c848533a3a82a2fdf9e905de7c2700ceebf6437'
} elseif ([Environment]::Is64BitOperatingSystem) {
    $Target = 'x86_64-pc-windows-msvc'
    $Sha = '477bd99a84e34891f2bd4c9152ddeb74e971accccbc59c0f0301f11f08a32d46'
} else {
    Stop-Here '64-bit Windows is needed'
}

New-Item -ItemType Directory -Force -Path $Box | Out-Null
$UvDir = Join-Path $Box "uv-$UvVersion-$Target"
$Uv = Join-Path $UvDir 'uv.exe'
if (-not (Test-Path -LiteralPath $Uv)) {
    Write-Host "Downloading uv $UvVersion..."
    $Pack = Join-Path $Box 'uv.zip'
    $Url = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-$Target.zip"
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Pack
    } catch {
        Stop-Here "download failed: $Url ($($_.Exception.Message))"
    }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $Pack).Hash -ne $Sha) {
        Remove-Item -Force -LiteralPath $Pack
        Stop-Here 'the download is not the expected file (SHA-256): nothing was run'
    }
    Expand-Archive -LiteralPath $Pack -DestinationPath $UvDir -Force
    Remove-Item -Force -LiteralPath $Pack
}

# All of uv's files stay in the folder, and no setting of this computer changes what it fetches.
$env:UV_NO_CONFIG = '1'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_LINK_MODE = 'copy'
$env:UV_CACHE_DIR = Join-Path $Box 'cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Box 'python'
$env:UV_PYTHON_BIN_DIR = Join-Path $Box 'bin'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $Box 'venv'

$Lock = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Here 'uv.lock')).Hash
$Wanted = "$UvVersion $Python $Here $Lock"
$Ready = Join-Path $Box 'ready'
$Exe = Join-Path $Box 'venv\Scripts\python.exe'
$Found = ''
if (Test-Path -LiteralPath $Ready) { $Found = [IO.File]::ReadAllText($Ready) }
if (-not (Test-Path -LiteralPath $Exe) -or $Found -ne $Wanted) {
    Write-Host 'Preparing Python and the libraries (once)...'
    & $Uv sync --quiet --project $Here --frozen --no-dev --no-install-project --python $Python
    if ($LASTEXITCODE -ne 0) { Stop-Here 'the preparation failed (it needs the network, once)' }
    Remove-Item -Recurse -Force -LiteralPath $env:UV_CACHE_DIR -ErrorAction SilentlyContinue
    [IO.File]::WriteAllText($Ready, $Wanted)
}

$Language = 'en'
if ((Get-UICulture).TwoLetterISOLanguageName -eq 'fr') { $Language = 'fr' }
$env:PYTHONPATH = Join-Path $Here 'src'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Exe -m snowth_my_net portable --dir $Here --language $Language @args
exit $LASTEXITCODE
