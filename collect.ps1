# Coleta incremental opcional (alimenta o arquivo local de notícias). Pode ser agendada no Agendador de Tarefas.
Set-Location (Join-Path $PSScriptRoot "backend")
$env:PYTHONPATH = "."
$env:PYTHONIOENCODING = "utf-8"
& .\.venv\Scripts\python.exe -m tools.collect --days 2
