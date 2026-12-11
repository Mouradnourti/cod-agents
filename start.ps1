# One-click start: runs the API on port 8000 and opens the dashboard when it is ready.
# Ctrl+C stops the server.
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "The virtual environment (.venv) was not found." -ForegroundColor Yellow
    Write-Host "Set it up once with:"
    Write-Host "  py -3.12 -m venv .venv"
    Write-Host "  .\.venv\Scripts\Activate.ps1"
    Write-Host "  pip install -r requirements.txt"
    Write-Host "Then run start.bat again."
    exit 1
}

$port = 8000
$server = Start-Process -FilePath $python -ArgumentList @("-m", "uvicorn", "app.main:app", "--port", "$port") `
    -WorkingDirectory $PSScriptRoot -NoNewWindow -PassThru

try {
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($server.HasExited) { break }
        try {
            $r = Invoke-WebRequest -Uri "http://localhost:$port/health" -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) {
        Write-Host "The server did not become healthy within 60 seconds. See the log above." -ForegroundColor Red
        exit 1
    }
    Write-Host "Dashboard: http://localhost:$port/dashboard/  (Ctrl+C to stop)" -ForegroundColor Green
    Start-Process "http://localhost:$port/dashboard/"
    $server.WaitForExit()
} finally {
    if ($server -and -not $server.HasExited) {
        Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    }
}
