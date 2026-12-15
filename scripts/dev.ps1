$ErrorActionPreference = "Stop"

Write-Host "Starting LedgerLoop backend (FastAPI) and frontend (Vite)..." -ForegroundColor Cyan

$backend = Start-Process -FilePath "uv" -ArgumentList "run", "uvicorn", "app.main:app", "--reload", "--port", "8000" -WorkingDirectory "$PSScriptRoot\..\backend" -PassThru
$frontend = Start-Process -FilePath "npm" -ArgumentList "run", "dev" -WorkingDirectory "$PSScriptRoot\..\frontend" -PassThru

Write-Host "Backend PID: $($backend.Id) | Frontend PID: $($frontend.Id)" -ForegroundColor Green
Write-Host "Backend:  http://localhost:8000/api/v1/health"
Write-Host "Frontend: http://localhost:5173"
Write-Host "Press Ctrl+C to stop both processes."

try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    if (!$backend.HasExited) { Stop-Process -Id $backend.Id -Force }
    if (!$frontend.HasExited) { Stop-Process -Id $frontend.Id -Force }
}
