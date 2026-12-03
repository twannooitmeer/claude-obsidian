<#
.SYNOPSIS
  Set up an existing vault on this device: report what differs, and register the device.

.DESCRIPTION
  Windows PowerShell 5.1 or PowerShell 7. Needs Python 3.8 or later; Git Bash is not required
  to run this script. It adds no git remote, installs no Obsidian plugin and copies no secret.
  For a NEW vault use bin/new-vault.ps1 instead.

  The same subcommands as setup-device.sh: check, status, register, register-machine,
  restore-profile and wizard (see scripts\device-setup.py --help). A bare call is the read-only
  report, or the interactive walk when .vault-meta/device-setup.json says "default_command": "wizard".

.EXAMPLE
  .\bin\setup-device.ps1
  .\bin\setup-device.ps1 --root C:\Users\you\Vault
  .\bin\setup-device.ps1 register --label "Work laptop" --path client-files="C:/Users/you/CloudDrive/Client Files"
#>
$ErrorActionPreference = 'Stop'
$script = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts\device-setup.py'

$py = $null
foreach ($cand in @(@('python3'), @('python'), @('py', '-3'))) {
    if (-not (Get-Command $cand[0] -ErrorAction SilentlyContinue)) { continue }
    $extra = @($cand | Select-Object -Skip 1)
    $ErrorActionPreference = 'Continue'   # a Store stub writes to stderr; that must not stop the loop
    try { & $cand[0] @extra -c 'import sys; sys.exit(sys.version_info < (3, 8))' *> $null } catch { continue }
    if ($LASTEXITCODE -eq 0) { $py = $cand; break }
}
if (-not $py) {
    Write-Error 'Python 3.8 or later was not found. Install it from https://www.python.org/downloads/ and run this again.'
    exit 1
}
if (-not (Test-Path $script)) { Write-Error 'scripts\device-setup.py not found next to bin\.'; exit 1 }

$extra = @($py | Select-Object -Skip 1)
& $py[0] @extra $script @args
exit $LASTEXITCODE
