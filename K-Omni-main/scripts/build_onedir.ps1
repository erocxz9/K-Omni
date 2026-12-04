$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RepoDir

uv run --with pyinstaller pyinstaller `
  --noconfirm --clean --onedir `
  --name omni `
  --add-data "core/gateway/litellm_config.yaml;core/gateway" `
  --add-data "skills;skills" `
  omni_app.py

Compress-Archive -Path "dist\omni\*" -DestinationPath "dist\omni-win64.zip" -Force
Write-Host "Built dist\omni-win64.zip"
