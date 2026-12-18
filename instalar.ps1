# News Search — instalador (duplo clique em instalar.cmd). Pode ser repetido: retoma de onde parou e não
# baixa de novo o que já está instalado e íntegro.
#   1. Python compatível (3.11–3.13, 64 bits): usa um existente; senão baixa a distribuição OFICIAL portátil do
#      CPython publicada pela Python Software Foundation no nuget.org (listada em docs.python.org > Using Python on
#      Windows), confere o SHA-512 publicado pelo nuget.org e a assinatura digital (Authenticode) da PSF nos binários
#      e a extrai numa pasta própria do usuário. Sem administrador, sem instalador MSI, sem PATH, sem registro e sem
#      associações: nenhuma outra versão do Python é alterada. Para remover: apagar a pasta.
#   2. Ambiente virtual (backend\.venv)          3. Dependências (pip)
#   4. Modelos de tradução (índice oficial Argos) 5. Modelo de classificação (fastembed)
#   6. Atalho "News Search" na área de trabalho
#   7. Verificação final: ambiente, dependências, modelos e conexão segura (TLS) usada pelo atualizador
# Nada aqui altera políticas de segurança do Windows de forma permanente nem exige administrador.
param(
    [switch]$SemAtalho,
    [string]$PastaAtalho = [Environment]::GetFolderPath("Desktop"),
    [switch]$IgnorarPythonExistente   # testes: força o Python próprio do News Search
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
# TLS 1.2 só para este processo (Windows PowerShell 5.1 em Windows 10 antigos)
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

# ------------------------------------------------------------------ constantes
$PyVersion = "3.13.17"   # mesma série do desenvolvimento (3.13), com as correções de segurança mais recentes
$PyUrl     = "https://api.nuget.org/v3-flatcontainer/python/$PyVersion/python.$PyVersion.nupkg"
# SHA-512 (base64) publicado pelo nuget.org para python.$PyVersion.nupkg (campo packageHash do catálogo oficial)
$PySha512  = "DmZ5KLtPGVc8bNiPZRM7LgeyQ6XHFvM1tWqma7nsb4IyglbSLDop4joCdqxcam14YhH+q1JIkK0eVmKRlsaynA=="
$PySigner  = "O=Python Software Foundation"
$PyHome    = Join-Path $env:LOCALAPPDATA "Programs\NewsSearch\Python313"   # pasta exclusiva (escopo do usuário)
$Cache     = Join-Path $env:LOCALAPPDATA "NewsSearch\downloads"
$ArgosPairs = @("en_pb-1_9", "es_pt-1_0")

$root    = $PSScriptRoot
$backend = Join-Path $root "backend"
$venv    = Join-Path $backend ".venv"
$venvPy  = Join-Path $venv "Scripts\python.exe"
$TOTAL   = 7
$script:etapa = "início"

function Step([int]$n, [string]$msg) {
    $script:etapa = $msg
    Write-Host ""
    Write-Host ("[{0}/{1}] {2}" -f $n, $TOTAL, $msg) -ForegroundColor Cyan
}
function Info([string]$msg) { Write-Host "      $msg" }
function Ok([string]$msg) { Write-Host "      OK  $msg" -ForegroundColor Green }

# ------------------------------------------------------------------ download com progresso e retomada
function Get-Download([string]$url, [string]$dest, [string]$label) {
    New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
    $part = "$dest.part"
    for ($try = 1; $try -le 3; $try++) {
        $have = if (Test-Path $part) { (Get-Item $part).Length } else { 0 }
        try {
            $req = [Net.HttpWebRequest]::Create($url)
            $req.UserAgent = "NewsSearch-Installer"
            $req.Timeout = 30000; $req.ReadWriteTimeout = 60000
            if ($have -gt 0) { $req.AddRange([long]$have) }
            $resp = $req.GetResponse()
            $resume = ($have -gt 0 -and [int]$resp.StatusCode -eq 206)
            if (-not $resume) { $have = 0 }
            $total = if ($resp.ContentLength -gt 0) { $resp.ContentLength + $have } else { -1 }
            $in = $resp.GetResponseStream()
            $mode = if ($resume) { [IO.FileMode]::Append } else { [IO.FileMode]::Create }
            $out = New-Object IO.FileStream($part, $mode, [IO.FileAccess]::Write)
            try {
                $buf = New-Object byte[] 262144
                $done = $have; $lastPct = -1
                if ($resume) { Info ("retomando {0} a partir de {1:N0} MB" -f $label, ($have / 1MB)) }
                while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
                    $out.Write($buf, 0, $n); $done += $n
                    if ($total -gt 0) {
                        $pct = [int](100 * $done / $total)
                        if ($pct -ne $lastPct -and $pct % 5 -eq 0) {
                            Write-Host ("`r      {0}: {1,3}%  ({2:N0} de {3:N0} MB)" -f $label, $pct, ($done / 1MB), ($total / 1MB)) -NoNewline
                            $lastPct = $pct
                        }
                    }
                }
                Write-Host ""
            } finally { $out.Close(); $in.Close(); $resp.Close() }
            if ($total -gt 0 -and (Get-Item $part).Length -ne $total) { throw "download incompleto" }
            Move-Item -Force $part $dest
            return
        } catch [Net.WebException] {
            $code = if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { 0 }
            if ($code -eq 416) { Remove-Item -Force $part -ErrorAction SilentlyContinue; continue }   # parcial inválido
            if ($try -eq 3) { throw "não foi possível baixar $label ($url): $($_.Exception.Message)" }
            Info "falha de conexão; tentando de novo ($try/3)…"; Start-Sleep -Seconds (3 * $try)
        }
    }
    throw "não foi possível baixar $label ($url)"
}

# ------------------------------------------------------------------ Python
function Test-Python([string]$exe) {
    # compatível = CPython 3.11–3.13 de 64 bits (há pacotes binários de todas as dependências para essas versões)
    if (-not $exe -or -not (Test-Path $exe)) { return $null }
    # (o atalho "python" da Microsoft Store sem Python instalado só falha ao executar: é descartado abaixo)
    try {
        $out = & $exe -c "import sys,struct;print('%d.%d %d|%s' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P')*8, sys.executable))" 2>$null
    } catch { return $null }
    if ($LASTEXITCODE -ne 0 -or -not $out) { return $null }
    if ("$out" -match '^3\.(\d+) 64\|(.+)$' -and [int]$Matches[1] -ge 11 -and [int]$Matches[1] -le 13) {
        return @{ Exe = $Matches[2].Trim(); Version = "3.$($Matches[1])" }
    }
    return $null
}

function Find-Python {
    $cands = New-Object System.Collections.Generic.List[string]
    $cands.Add((Join-Path $PyHome "python.exe"))
    if (-not $IgnorarPythonExistente) {
        # registro PEP 514 (acha instalações recentes sem depender do PATH nem de reiniciar o Windows)
        foreach ($hive in @("HKCU:\Software\Python\PythonCore", "HKLM:\Software\Python\PythonCore", "HKLM:\Software\WOW6432Node\Python\PythonCore")) {
            foreach ($ver in @("3.13", "3.12", "3.11")) {
                $k = Join-Path $hive "$ver\InstallPath"
                if (Test-Path $k) {
                    $p = Get-ItemProperty $k
                    if ($p.ExecutablePath) { $cands.Add($p.ExecutablePath) }
                    if ($p.'(default)') { $cands.Add((Join-Path $p.'(default)' "python.exe")) }
                }
            }
        }
        if (Get-Command py -ErrorAction SilentlyContinue) {
            foreach ($ver in @("-3.13", "-3.12", "-3.11")) {
                try { $e = & py $ver -c "import sys;print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $e) { $cands.Add("$e".Trim()) } } catch {}
            }
        }
        foreach ($name in @("python", "python3")) {
            Get-Command $name -All -ErrorAction SilentlyContinue | ForEach-Object { $cands.Add($_.Source) }
        }
    }
    foreach ($c in $cands) { $r = Test-Python $c; if ($r) { return $r } }
    return $null
}

function Install-Python {
    $pkg = Join-Path $Cache "python.$PyVersion.zip"   # .nupkg é um zip
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        if (-not (Test-Path $pkg)) {
            Info "baixando o Python $PyVersion oficial (Python Software Foundation via nuget.org, ~15 MB)"
            Get-Download $PyUrl $pkg "Python $PyVersion"
        } else { Info "pacote do Python já baixado; conferindo" }
        $sha = [Security.Cryptography.SHA512]::Create()
        $fs = [IO.File]::OpenRead($pkg)
        try { $hash = [Convert]::ToBase64String($sha.ComputeHash($fs)) } finally { $fs.Close() }
        if ($hash -eq $PySha512) { break }
        Remove-Item -Force $pkg
        if ($attempt -eq 2) { throw "o pacote do Python baixado não confere com o SHA-512 oficial (arquivo descartado)." }
        Info "arquivo corrompido ou diferente do oficial; baixando de novo"
    }
    Ok "integridade (SHA-512 oficial do nuget.org) conferida"

    $tmp = "$PyHome.tmp"
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
    Info "extraindo"
    Expand-Archive -Path $pkg -DestinationPath $tmp -Force
    $tools = Join-Path $tmp "tools"
    foreach ($bin in @("python.exe", "python313.dll", "python3.dll")) {
        $sig = Get-AuthenticodeSignature (Join-Path $tools $bin)
        if ($sig.Status -ne "Valid" -or -not $sig.SignerCertificate -or $sig.SignerCertificate.Subject -notlike "*$PySigner*") {
            Remove-Item -Recurse -Force $tmp
            throw "assinatura digital inválida em $bin ($($sig.Status)). Instalação interrompida por segurança."
        }
    }
    Ok "assinatura digital válida: Python Software Foundation"

    # a pasta é exclusiva do News Search: substitui só uma cópia anterior incompleta dela mesma
    if (Test-Path $PyHome) { Remove-Item -Recurse -Force $PyHome }
    New-Item -ItemType Directory -Force (Split-Path $PyHome) | Out-Null
    Move-Item $tools $PyHome
    Remove-Item -Recurse -Force $tmp
    $r = Test-Python (Join-Path $PyHome "python.exe")
    if (-not $r) { throw "o Python foi extraído, mas não respondeu em $PyHome." }
    Remove-Item -Force $pkg
    return $r
}

# ================================================================== execução
try {
    Write-Host "News Search — instalação" -ForegroundColor White
    Write-Host "Pasta do projeto: $root"
    # o Windows limita caminhos a 260 caracteres (sem LongPathsEnabled, que exige administrador); o arquivo mais
    # profundo (modelo de classificação) acrescenta ~160 caracteres à pasta do projeto
    if ($root.Length -gt 95) {
        throw "o caminho da pasta é longo demais ($($root.Length) caracteres; máximo 95) e o Windows não conseguiria gravar os modelos. Mova a pasta para um local mais curto (ex.: $([Environment]::GetFolderPath('MyDocuments'))\News Search) e rode instalar.cmd de novo."
    }

    # ---------------------------------------------------------- 1. Python
    Step 1 "Python"
    $py = $null
    $venvOk = Test-Python $venvPy
    if ($venvOk) {
        Ok "ambiente já criado com Python $($venvOk.Version)"
    } else {
        $py = Find-Python
        if ($py) { Ok "Python $($py.Version) encontrado: $($py.Exe)" }
        else {
            Info "nenhum Python compatível (3.11–3.13, 64 bits) encontrado"
            $py = Install-Python
            Ok "Python $($py.Version) instalado em $PyHome (sem alterar PATH, registro nem outras versões)"
        }
    }

    # ---------------------------------------------------------- 2. ambiente virtual
    Step 2 "Ambiente virtual (backend\.venv)"
    if (-not $venvOk) {
        if (Test-Path $venv) { Info "ambiente anterior incompleto ou quebrado; recriando"; Remove-Item -Recurse -Force $venv }
        & $py.Exe -m venv $venv
        if ($LASTEXITCODE -ne 0 -or -not (Test-Python $venvPy)) { throw "não foi possível criar o ambiente virtual." }
        Ok "ambiente criado"
    } else { Ok "já existe" }

    # ---------------------------------------------------------- 3. dependências
    Step 3 "Dependências Python (primeira vez: alguns minutos)"
    & $venvPy -m pip install --disable-pip-version-check --no-input -q --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "falha ao atualizar o pip (verifique a conexão com a internet)." }
    & $venvPy -m pip install --disable-pip-version-check --no-input --progress-bar on -r (Join-Path $backend "requirements.txt") |
        Where-Object { $_ -match '^(Downloading|Installing collected|Successfully installed)' } |
        ForEach-Object { Info (($_ -replace '^Downloading (\S+).*$', 'baixando $1') -replace '^Successfully installed.*$', 'pacotes instalados') }
    if ($LASTEXITCODE -ne 0) { throw "falha ao instalar as dependências (verifique a conexão com a internet; se houver proxy corporativo, fale com o suporte de TI)." }
    Ok "dependências instaladas"

    # ---------------------------------------------------------- 4. modelos de tradução
    Step 4 "Modelos de tradução (inglês e espanhol → português)"
    $argos = Join-Path $backend "models\argos"
    foreach ($pair in $ArgosPairs) {
        $dest = Join-Path $argos $pair
        $marker = Join-Path $dest "translate-$pair\model\model.bin"
        if (Test-Path $marker) { Ok "$pair já instalado"; continue }
        $zip = Join-Path $Cache "translate-$pair.zip"
        if (-not (Test-Path $zip)) { Get-Download "https://argos-net.com/v1/translate-$pair.argosmodel" $zip "modelo $pair" }
        $tmp = Join-Path $argos ".tmp-$pair"
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        try { Expand-Archive -Path $zip -DestinationPath $tmp -Force }
        catch { Remove-Item -Force $zip; throw "o pacote do modelo $pair está corrompido (descartado). Rode o instalador de novo." }
        if (-not (Test-Path (Join-Path $tmp "translate-$pair\model\model.bin"))) {
            Remove-Item -Recurse -Force $tmp; Remove-Item -Force $zip
            throw "o pacote do modelo $pair não tem o formato esperado."
        }
        if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
        Move-Item $tmp $dest
        Remove-Item -Force $zip
        Ok "$pair instalado"
    }

    # ---------------------------------------------------------- 5. modelo de classificação
    Step 5 "Modelo de classificação (primeira vez: download de ~240 MB)"
    New-Item -ItemType Directory -Force (Join-Path $backend "data") | Out-Null
    Push-Location $backend
    try {
        $env:PYTHONIOENCODING = "utf-8"
        $env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
        & $venvPy -W ignore -c "from app.engine.nlp import Embedder, Translator; Embedder.get().embed(['teste']); t = sorted(Translator.get().models); print('tradução:', ', '.join(t) or 'nenhuma')"
        if ($LASTEXITCODE -ne 0) { throw "falha ao preparar os modelos (verifique a conexão com a internet e rode de novo)." }
    } finally { Pop-Location }
    Ok "modelos prontos"

    # ---------------------------------------------------------- 6. atalho
    Step 6 "Atalho na área de trabalho"
    if ($SemAtalho) { Info "pulado (-SemAtalho)" }
    else {
        $antigo = Join-Path $PastaAtalho "Belon News Search.lnk"   # nome anterior do projeto
        if (Test-Path -LiteralPath $antigo) { Remove-Item -LiteralPath $antigo -Force }
        $lnk = Join-Path $PastaAtalho "News Search.lnk"
        $ws = New-Object -ComObject WScript.Shell
        $s = $ws.CreateShortcut($lnk)
        $s.TargetPath = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
        $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $root 'abrir.ps1')`""
        $s.WorkingDirectory = $root
        $s.WindowStyle = 7
        $s.IconLocation = "$env:SystemRoot\System32\shell32.dll,13"
        $s.Description = "News Search: inicia o motor local e abre a pesquisa no navegador"
        $s.Save()
        Ok "criado: $lnk"
    }

    # ---------------------------------------------------------- 7. verificação final
    Step 7 "Verificação final (inclui a conexão segura usada pelas atualizações)"
    $env:PYTHONIOENCODING = "utf-8"
    $diag = & $venvPy -I (Join-Path $backend "updater.py") --diagnose $root 2>&1
    $diagOk = ($LASTEXITCODE -eq 0)
    $diag | ForEach-Object { if ("$_" -match '^OK') { Ok ("$_" -replace '^OK\s+', '') } else { Write-Host "      $_" -ForegroundColor Yellow } }
    if (-not $diagOk) {
        if ($diag -match '^ERRO (Python|dependências|modelos|modelo|ambiente)') { throw "a verificação final encontrou problemas no ambiente (acima)." }
        Write-Host "      Aviso: sem conexão segura com o GitHub agora; a pesquisa funciona, mas a atualização automática" -ForegroundColor Yellow
        Write-Host "      depende dela (verifique internet, proxy e data/hora do Windows)." -ForegroundColor Yellow
    }

    Write-Host ""
    Write-Host "Instalação concluída. Abra o atalho 'News Search' na área de trabalho." -ForegroundColor Green
    exit 0
} catch {
    Write-Host ""
    Write-Host "FALHA na etapa '$($script:etapa)':" -ForegroundColor Red
    Write-Host "  $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ""
    Write-Host "Depois de resolver, rode instalar.cmd de novo: o que já foi instalado não será baixado outra vez." -ForegroundColor Yellow
    exit 1
}
