# Thin launcher: runs the shared Python logic with uv-managed Python 3.12. Usage: .\scripts\bootstrap.ps1 [args]
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "[ERR] uv is required: https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
}
& uv run --no-project --python 3.12 python (Join-Path $PSScriptRoot "bootstrap.py") @args
exit $LASTEXITCODE