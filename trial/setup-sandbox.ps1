# Creates a throwaway sandbox project for trying Claude Code agent view with the robots in ../robots.
# Usage (PowerShell, from the agent_visualization folder):
#   .\trial\setup-sandbox.ps1                      # creates C:\work\sandbox-app
#   .\trial\setup-sandbox.ps1 -Target D:\tmp\sbx   # somewhere else
# It refuses to touch a folder that already exists, and it never starts a Claude session.
param(
    [string]$Target = "C:\work\sandbox-app"
)
$ErrorActionPreference = "Stop"

$here   = Split-Path -Parent $MyInvocation.MyCommand.Path
$seed   = Join-Path $here "sandbox-seed"
$robots = Join-Path (Split-Path -Parent $here) "robots"

if (Test-Path -LiteralPath $Target) {
    Write-Error "$Target already exists. Pick another -Target or delete it yourself first."
}
foreach ($cmd in @("git", "claude", "python")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Warning "'$cmd' was not found on PATH. The trial needs it."
    }
}

New-Item -ItemType Directory -Path $Target | Out-Null
Copy-Item -Path (Join-Path $seed "*") -Destination $Target

$agents = Join-Path $Target ".claude\agents"
New-Item -ItemType Directory -Path $agents -Force | Out-Null
Get-ChildItem -Path $robots -Filter "*.md" |
    Where-Object { $_.Name -ne "README.md" } |
    Copy-Item -Destination $agents

Push-Location $Target
try {
    git init -q
    git add -A
    git -c user.name="sandbox" -c user.email="sandbox@example.invalid" commit -q -m "Seed sandbox with two planted bugs"
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Sandbox ready: $Target"
Write-Host "Robots: $((Get-ChildItem $agents -Filter *.md).Name -join ', ')"
Write-Host ""
Write-Host "Next (see trial\cheatsheet.md):"
Write-Host "  cd $Target"
Write-Host "  python -m unittest        # expect 2 of 4 tests to fail"
Write-Host "  claude agents             # open agent view"
