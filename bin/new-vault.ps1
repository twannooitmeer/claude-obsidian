# new-vault.ps1: create an empty folder for a new vault, and say what to do next.
#
#   powershell -ExecutionPolicy Bypass -File bin\new-vault.ps1 [-Path <folder>]
#
# Default folder: $HOME\Vault. It creates the folder and nothing in it: the
# /wiki skill scaffolds the vault itself, after asking what the vault is for.
# It never runs `git init`; /wiki asks about git. Works in Windows PowerShell
# 5.1 and PowerShell 7. Keep this file ASCII: PowerShell 5.1 reads a file
# without a byte order mark in the system code page.

param(
    [string]$Path = (Join-Path $HOME "Vault")
)

if ((Test-Path -LiteralPath $Path) -and -not (Test-Path -LiteralPath $Path -PathType Container)) {
    Write-Error "$Path exists and is not a folder."
    exit 1
}

$existing = Test-Path -LiteralPath $Path -PathType Container
if ($existing -and (Get-ChildItem -LiteralPath $Path -Force | Select-Object -First 1)) {
    Write-Host "$Path already exists and is not empty; nothing was changed."
    if ((Test-Path -LiteralPath (Join-Path $Path "wiki")) -or (Test-Path -LiteralPath (Join-Path $Path ".obsidian"))) {
        Write-Host "It looks like a vault already. Open it in Obsidian with 'Open folder as vault'."
    }
} elseif ($existing) {
    Write-Host "Using the empty folder $Path"
} else {
    try {
        New-Item -ItemType Directory -Force -Path $Path -ErrorAction Stop | Out-Null
    } catch {
        Write-Error "Could not create ${Path}: $_"
        exit 1
    }
    Write-Host "Created $Path"
}

$abs = (Resolve-Path -LiteralPath $Path).ProviderPath

# A .git folder inside a cloud-synced folder: the sync client and git both
# rewrite files under .git, and the repository tends to break.
$synced = $false
foreach ($root in @($env:OneDrive, $env:OneDriveCommercial, $env:OneDriveConsumer)) {
    if ($root -and $abs.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) { $synced = $true }
}
if ($abs -match "OneDrive|Dropbox|Google Drive|iCloud|pCloud|Nextcloud") { $synced = $true }
if ($synced) {
    Write-Host ""
    Write-Host "Note: this folder is inside a cloud-synced folder." -ForegroundColor Yellow
    Write-Host "  That works without git: the sync service keeps the history."
    Write-Host "  Do not put a .git folder here; sync and git together tend to corrupt it."
    Write-Host "  When /wiki asks about git, say no. For git history, keep the vault outside the synced folder."
    if ($abs -match "OneDrive") {
        Write-Host "  Right-click the folder and choose 'Always keep on this device', so OneDrive keeps every note local."
    }
    if (Test-Path -LiteralPath (Join-Path $abs ".git")) {
        Write-Host "  Warning: $abs\.git already exists." -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "Next:"
Write-Host "  1. Obsidian: choose 'Open folder as vault' and pick"
Write-Host "       $abs"
Write-Host "     Not 'Create new vault': that creates another folder inside the one you"
Write-Host "     pick, and Obsidian and Claude would then work in two different folders."
Write-Host "  2. In a terminal:"
Write-Host "       cd `"$abs`""
Write-Host "       claude"
Write-Host "     and type /wiki. It asks what the vault is for and scaffolds it (PARA by default)."
