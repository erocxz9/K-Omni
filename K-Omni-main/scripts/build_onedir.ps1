# Thin launcher: builds the OMNI desktop app (dist\omni\omni.exe + zip). Logic lives in build_app.py.
$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RepoDir
uv run --frozen --python 3.12 python scripts/build_app.py @args
