$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$OpenCodeHome = if ($env:OPENCODE_HOME) { $env:OPENCODE_HOME } else { Join-Path $env:USERPROFILE ".config\opencode" }

New-Item -ItemType Directory -Force -Path (Join-Path $OpenCodeHome "skills") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $OpenCodeHome "agents") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $OpenCodeHome "commands") | Out-Null

$SkillTarget = Join-Path $OpenCodeHome "skills\grade-jupyter-homework"
if (Test-Path $SkillTarget) {
  Remove-Item -Recurse -Force $SkillTarget
}
Copy-Item -Recurse -Force (Join-Path $Root "skills\grade-jupyter-homework") $SkillTarget
Copy-Item -Force (Join-Path $Root "agents\*.md") (Join-Path $OpenCodeHome "agents")
Copy-Item -Force (Join-Path $Root "commands\*.md") (Join-Path $OpenCodeHome "commands")

Write-Host "Installed grade-jupyter-homework to $OpenCodeHome"

