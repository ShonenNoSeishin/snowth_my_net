# snowth_my_net, portable edition (Windows). Started by snowth-portable.cmd.
#
# The first start downloads uv (one program, checked against the SHA-256 below), a Python and the
# libraries of uv.lock (each checked against its hash there). Everything goes into .portable\ in
# this folder: no administrator rights, nothing installed on the computer, no network needed
# afterwards. Missions are encrypted files in missions\, exports go to exports\.
#
# snowth-portable.cmd --rollback puts back the version before the last update.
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

# What an update set aside comes back: asked for, or because the exchange was cut short.
$Update = Join-Path $Box 'update'
$Swapping = Join-Path $Update 'swapping'
$Previous = Join-Path $Update 'previous'
$Back = $args -contains '--rollback'
if ($Back -or (Test-Path -LiteralPath $Swapping)) {
    if (-not (Test-Path -LiteralPath $Swapping) -and
        -not (Test-Path -LiteralPath (Join-Path $Previous 'src'))) {
        Stop-Here 'there is no previous version'
    }
    Write-Host 'Putting the previous version back...'
    [IO.File]::WriteAllText($Swapping, '')
    foreach ($Item in @(Get-ChildItem -Force -LiteralPath $Previous -ErrorAction SilentlyContinue)) {
        $Place = Join-Path $Here $Item.Name
        if (Test-Path -LiteralPath $Place) { Remove-Item -Recurse -Force -LiteralPath $Place }
        Move-Item -LiteralPath $Item.FullName -Destination $Place
    }
    Remove-Item -Force -LiteralPath $Swapping
    Write-Host 'Done: start snowth-portable.cmd again.'
    exit 0
}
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

# One environment per uv.lock: going back to the previous version needs no network.
$Lock = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Here 'uv.lock')).Hash
$Venv = Join-Path $Box ('venv-' + $Lock.Substring(0, 12).ToLower())
$env:UV_PROJECT_ENVIRONMENT = $Venv
$Wanted = "$UvVersion $Python $Here $Lock"
$Ready = Join-Path $Venv 'ready'
$Exe = Join-Path $Venv 'Scripts\python.exe'
$Found = ''
if (Test-Path -LiteralPath $Ready) { $Found = [IO.File]::ReadAllText($Ready) }
if (-not (Test-Path -LiteralPath $Exe) -or $Found -ne $Wanted) {
    Write-Host 'Preparing Python and the libraries (once)...'
    & $Uv sync --quiet --project $Here --frozen --no-dev --no-install-project --python $Python
    if ($LASTEXITCODE -ne 0) { Stop-Here 'the preparation failed (it needs the network, once)' }
    Remove-Item -Recurse -Force -LiteralPath $env:UV_CACHE_DIR -ErrorAction SilentlyContinue
    [IO.File]::WriteAllText($Ready, $Wanted)
    $Keep = @($Venv)
    $OldLock = Join-Path $Previous 'uv.lock'
    if (Test-Path -LiteralPath $OldLock) {
        $OldHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $OldLock).Hash
        $Keep += Join-Path $Box ('venv-' + $OldHash.Substring(0, 12).ToLower())
    }
    Get-ChildItem -LiteralPath $Box -Directory -Filter 'venv*' |
        Where-Object { $Keep -notcontains $_.FullName } |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}

$Language = 'en'
if ((Get-UICulture).TwoLetterISOLanguageName -eq 'fr') { $Language = 'fr' }
$env:PYTHONPATH = Join-Path $Here 'src'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $Exe -m snowth_my_net portable --dir $Here --language $Language @args
exit $LASTEXITCODE
