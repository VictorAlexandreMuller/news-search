# News Search — encerra o motor iniciado pelo atalho (abrir.ps1). Uso: parar.cmd
$pidFile = Join-Path $PSScriptRoot "backend\data\server.pid"
if (-not (Test-Path $pidFile)) { Write-Host "Nenhum motor iniciado pelo atalho."; exit 0 }
$id = [int](Get-Content $pidFile -Raw)
$proc = Get-Process -Id $id -ErrorAction SilentlyContinue
# só encerra se o processo ainda for o Python do projeto (o número pode ter sido reutilizado pelo Windows)
if ($proc -and $proc.Path -and $proc.Path -like (Join-Path $PSScriptRoot "backend\.venv\*")) {
    Stop-Process -Id $id -Force
    Write-Host "Motor encerrado."
} else {
    Write-Host "O motor já não estava em execução."
}
Remove-Item $pidFile -Force
