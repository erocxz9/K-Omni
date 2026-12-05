$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
# Starts OMNI from source through scripts/start.py, which creates the per-launch token and serves only the
# token-protected agent API (SEC-01). The legacy control plane is no longer started.
Set-Location $RepoDir
& uv run --python 3.12 python scripts/start.py @args
