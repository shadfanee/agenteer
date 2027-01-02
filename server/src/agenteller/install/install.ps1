# Installs Agenteller's connector for the current user, links this computer and starts the connector in the background.
#
# Everything goes into one folder: %LOCALAPPDATA%\agenteller-connector
# The command at the end removes it again. Nothing here needs an administrator.
& {
  param($code)

  $from = 'https://@ADDRESS@/_connector'
  $pin = 'sha256//@PIN@'
  $uvAddress = 'https://github.com/astral-sh/uv/releases/download/0.14.0'

  # Settings of uv, only until the end of this script.
  $settings = @('UV_NO_CONFIG', 'UV_CACHE_DIR', 'UV_PYTHON_INSTALL_DIR', 'UV_LINK_MODE')
  $before = @{}
  foreach ($name in $settings) { $before[$name] = [Environment]::GetEnvironmentVariable($name) }

  function Test-Worked($problem) { if ($LASTEXITCODE -ne 0) { throw $problem } }

  # From Agenteller. It makes its own certificate, so its key is checked instead.
  function Get-Own($name, $file) {
    curl.exe -fsSk --pinnedpubkey $pin -o $file "$from/$name"
    Test-Worked "Agenteller didn't give out $name. If the code has expired, make a new one."
  }

  $temporary = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid())
  try {
    $ErrorActionPreference = 'Stop'
    if (-not $code) { throw 'The code is missing. Copy the whole line.' }
    if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {
      $kind = 'aarch64-pc-windows-msvc'; $sum = '8499027486706f43a068b484e8ff22cc2eafe84d9207da46de848832544ff404'
    } else {
      $kind = 'x86_64-pc-windows-msvc'; $sum = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'
    }
    $folder = Join-Path $env:LOCALAPPDATA 'agenteller-connector'
    $python = Join-Path $folder 'venv\Scripts\python.exe'
    New-Item -ItemType Directory -Force $temporary, $folder | Out-Null

    Write-Host 'Downloading the connector...'
    Get-Own 'connector.whl' (Join-Path $temporary '@WHEEL@')
    Get-Own 'requirements.txt' (Join-Path $temporary 'requirements.txt')
    $archive = Join-Path $temporary 'uv.zip'
    curl.exe -fsSL -o $archive "$uvAddress/uv-$kind.zip"
    Test-Worked "The installer couldn't be downloaded from GitHub."
    # Without PowerShell's own commands for this, because those can't always be found.
    $hash = [Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($archive))
    if ([BitConverter]::ToString($hash).Replace('-', '') -ne $sum) { throw "The installer wasn't the expected file, so nothing was installed." }
    & "$env:SystemRoot\System32\tar.exe" -xf $archive -C $temporary
    Test-Worked "The installer couldn't be unpacked."
    $uv = Join-Path $temporary 'uv.exe'

    # Its own Python and packages, apart from the ones on this computer. The packages are checked against their checksums.
    $env:UV_NO_CONFIG = '1'
    $env:UV_CACHE_DIR = Join-Path $temporary 'cache'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $folder 'python'
    $env:UV_LINK_MODE = 'copy'
    if (Test-Path $python) { & $python -m agenteller_connector stop | Out-Null }
    & $uv venv --quiet --clear --managed-python --python 3.12 (Join-Path $folder 'venv')
    Test-Worked "Python couldn't be set up."
    & $uv pip install --quiet --python $python --only-binary :all: --require-hashes -r (Join-Path $temporary 'requirements.txt')
    Test-Worked "The connector's packages couldn't be installed."
    & $uv pip install --quiet --python $python --no-deps (Join-Path $temporary '@WHEEL@')
    Test-Worked "The connector couldn't be installed."

    & $python -m agenteller_connector link $code
    Test-Worked "This computer wasn't linked."
    Write-Host 'Done. Go back to Agenteller to choose an agent. You can close this window.'
    Write-Host "To remove it later: & '$(Join-Path $folder 'venv\Scripts\agenteller-connector.exe')' uninstall"
  } catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
  } finally {
    foreach ($name in $settings) { [Environment]::SetEnvironmentVariable($name, $before[$name]) }
    Remove-Item -Recurse -Force $temporary -ErrorAction SilentlyContinue
  }
} $code
