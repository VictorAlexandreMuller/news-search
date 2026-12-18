# News Search — abre a pesquisa: inicia o motor local em segundo plano (se ainda não estiver no ar) e abre o
# navegador em http://127.0.0.1:<porta>. É o que o atalho da área de trabalho executa.
param([int]$Porta = 8000, [switch]$SemNavegador)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
$data = Join-Path $backend "data"
$url = "http://127.0.0.1:$Porta"
# ambiente previsível: variáveis de outro Python não interferem no motor
foreach ($v in @("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")) { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }

function Aviso($msg) {
    (New-Object -ComObject WScript.Shell).Popup($msg, 0, "News Search", 48) | Out-Null
    Write-Host $msg
}
function NoAr {
    try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$url/api/health").StatusCode -eq 200 } catch { $false }
}

if (-not (NoAr)) {
    if (-not (Test-Path $venvPy)) { Aviso "O News Search ainda não foi instalado neste computador. Rode instalar.cmd primeiro."; exit 1 }
    New-Item -ItemType Directory -Force $data | Out-Null
    $p = Start-Process -FilePath $venvPy -WorkingDirectory $backend -WindowStyle Hidden -PassThru `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Porta") `
        -RedirectStandardOutput (Join-Path $data "server.log") -RedirectStandardError (Join-Path $data "server-erros.log")
    Set-Content -Path (Join-Path $data "server.pid") -Value $p.Id -Encoding ascii
    $ok = $false
    for ($i = 0; $i -lt 120; $i++) {
        Start-Sleep -Milliseconds 500
        if (NoAr) { $ok = $true; break }
        if ($p.HasExited) { break }
    }
    if (-not $ok) {
        Aviso "O motor não iniciou. Veja o registro em:`n$(Join-Path $data 'server-erros.log')"
        exit 1
    }
}
if (-not $SemNavegador) { Start-Process $url }
