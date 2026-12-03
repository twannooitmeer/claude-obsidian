# check.ps1: are the prerequisites of obsidian-claude-wiki on this machine?
#
#   powershell -ExecutionPolicy Bypass -File bin\check.ps1
#
# Checks Claude Code, Git, Python 3.8 or later and Obsidian. Read-only: it
# installs, changes and creates nothing. Exit 0: ready. Exit 1: something is
# missing (each missing item says where to get it). Works in Windows
# PowerShell 5.1 and PowerShell 7. Keep this file ASCII: PowerShell 5.1 reads
# a file without a byte order mark in the system code page.

$missing = $false

function Ok($what) { Write-Host ("ok       " + $what) }
function Miss($what, $hint) {
    Write-Host ("MISSING  " + $what) -ForegroundColor Yellow
    Write-Host ("         " + $hint)
    $script:missing = $true
}

function Run-Version($exe, $argList) {
    try {
        $out = & $exe @argList 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return ($out | Select-Object -First 1).ToString().Trim() }
    } catch { }
    return $null
}

# Claude Code
$claude = Get-Command claude -ErrorAction SilentlyContinue
$localClaude = Join-Path $HOME ".local\bin\claude.exe"
if ($claude) {
    $v = Run-Version $claude.Source @("--version")
    Ok ("Claude Code: " + $(if ($v) { $v } else { $claude.Source }))
} elseif (Test-Path $localClaude) {
    Ok ("Claude Code: $localClaude (not on PATH; add its folder to PATH)")
} else {
    Miss "Claude Code" "Install: https://docs.claude.com/en/docs/claude-code/setup"
}

# Git
$git = Get-Command git -ErrorAction SilentlyContinue
if ($git) {
    Ok ("Git: " + (Run-Version $git.Source @("--version")))
} else {
    Miss "Git" "Install: https://git-scm.com/downloads (Git for Windows also brings Git Bash, which the skills use)"
}

# Python 3.8 or later. python.exe in WindowsApps can be the Microsoft Store
# stub, which prints no version, so every candidate is asked for one.
$pyFound = $null
$pyOld = $null
$candidates = @(@("py", @("-3")), @("python", @()), @("python3", @()))
foreach ($c in $candidates) {
    $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $argList = @($c[1]) + @("-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])")
    $v = Run-Version $cmd.Source $argList
    if (-not $v) { continue }
    $parts = $v.Split(".")
    if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 8) { $pyFound = "$($c[0]) $v"; break }
    $pyOld = "$($c[0]) $v"
}
if ($pyFound) {
    Ok ("Python: " + $pyFound)
} elseif ($pyOld) {
    Miss "Python 3.8 or later (found $pyOld)" "Install: https://www.python.org/downloads/"
} else {
    Miss "Python 3.8 or later" "Install: https://www.python.org/downloads/ (tick 'Add python.exe to PATH')"
}

# Obsidian
$obsidian = $null
$paths = @()
if ($env:LOCALAPPDATA) {
    $paths += (Join-Path $env:LOCALAPPDATA "Programs\Obsidian\Obsidian.exe")
    $paths += (Join-Path $env:LOCALAPPDATA "Obsidian\Obsidian.exe")
}
if ($env:ProgramFiles) { $paths += (Join-Path $env:ProgramFiles "Obsidian\Obsidian.exe") }
foreach ($p in $paths) { if (Test-Path $p) { $obsidian = $p; break } }
if ($obsidian) {
    Ok ("Obsidian: " + $obsidian)
} else {
    Miss "Obsidian" "Install: https://obsidian.md/download, or: winget install Obsidian.Obsidian"
}

Write-Host ""
if (-not $missing) {
    Write-Host "Ready. Next: bin\new-vault.ps1 <folder>, or open an existing vault folder and run claude there."
    exit 0
}
Write-Host "Not ready: install what is marked MISSING, then run this again."
exit 1
