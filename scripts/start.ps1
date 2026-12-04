# Thin launcher: runs the shared Python logic with uv-managed Python 3.12. Usage: .\scripts\start.ps1 [args]
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "[ERR] uv is required: https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
}
& uv run --project "$root" --frozen --python 3.12 python (Join-Path $PSScriptRoot "start.py") @args
exit $LASTEXITCODE