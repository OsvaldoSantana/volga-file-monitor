$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$VenvDir = Join-Path $BackendDir "venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "=== Volga File Monitor ===" -ForegroundColor Cyan

if (-not (Test-Path $PythonExe)) {
    Write-Host "Criando ambiente virtual Python..." -ForegroundColor Yellow
    python -m venv $VenvDir
}

Write-Host "Verificando dependências Python..." -ForegroundColor Yellow
& $PythonExe -m pip install --quiet -r (Join-Path $BackendDir "requirements.txt")

$DistIndex = Join-Path $FrontendDir "dist\index.html"
if (-not (Test-Path $DistIndex)) {
    if (Test-Path (Join-Path $FrontendDir "package.json")) {
        Write-Host "Compilando interface Web..." -ForegroundColor Yellow
        Push-Location $FrontendDir
        if (-not (Test-Path "node_modules")) {
            npm install
        }
        npm run build
        Pop-Location
    }
}

Write-Host "Iniciando servidor em http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process "http://127.0.0.1:8000"
Push-Location $BackendDir
& $PythonExe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
