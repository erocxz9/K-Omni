$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Url = "http://127.0.0.1:8090"

$Listening = Test-NetConnection -ComputerName 127.0.0.1 -Port 8090 -InformationLevel Quiet -WarningAction SilentlyContinue
if (-not $Listening) {
    Start-Process -FilePath "uv" -ArgumentList "run", "uvicorn", "dashboard.app:app", "--host", "127.0.0.1", "--port", "8090" -WorkingDirectory $RepoDir -WindowStyle Hidden
    Start-Sleep -Seconds 2
}
Start-Process $Url
Write-Host "OMNI Control Plane available at $Url"
