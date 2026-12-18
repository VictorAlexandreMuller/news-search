# News Search — reparo (duplo clique em reparar.cmd). Recupera uma instalação cujo atualizador falhou (por exemplo,
# "CERTIFICATE_VERIFY_FAILED" ao baixar o manifesto, nas versões até 1.0.2) sem depender do atualizador instalado:
#   1. localiza a instalação: esta pasta; senão a do atalho "News Search" da área de trabalho; ou -Pasta
#   2. confere o ambiente Python; só se estiver quebrado, recria com instalar.ps1 da instalação
#   3. consulta a última Release oficial e baixa pacote, manifesto e assinatura (TLS do Windows, download retomável)
#   4. confere a assinatura Ed25519 com a chave pública JÁ instalada e o SHA-256 do pacote; extrai o atualizador novo
#   5. encerra o motor e aplica com o atualizador novo (--repair): dependências validadas antes, backup (arquivos,
#      ambiente e SQLite), troca, reinício, validação e rollback automático em caso de falha
#   6. roda o instalar.ps1 (já o novo): atalho, modelos e verificação final (ambiente, dependências, TLS)
# Dados, histórico, configurações editadas e modelos são preservados. Não exige administrador, Git ou Node.js.
param(
    [string]$Pasta,
    [string]$PastaAtalho,  # onde recriar o atalho (padrão do instalador: área de trabalho)
    [int]$Porta = 8000,
    [switch]$SemNavegador,
    [switch]$Reinstalar   # reaplica a versão mais recente mesmo se já instalada
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$env:PYTHONIOENCODING = "utf-8"
foreach ($v in @("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")) { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }

$Repo = "VictorAlexandreMuller/news-search"
$Api = "https://api.github.com"
if ($env:NEWS_SEARCH_UPDATE_API -match '^http://(127\.0\.0\.1|localhost)(:\d+)?/?$') { $Api = $env:NEWS_SEARCH_UPDATE_API.TrimEnd("/") }  # testes
$script:etapa = "início"
$script:logFile = $null

function Log([string]$msg, [string]$color = "") {
    if ($color) { Write-Host $msg -ForegroundColor $color } else { Write-Host $msg }
    if ($script:logFile) { Add-Content -LiteralPath $script:logFile -Value ("{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg.Trim()) -Encoding UTF8 }
}
function Step([string]$msg) { $script:etapa = $msg; Log ""; Log "== $msg" "Cyan" }

function Find-Install {
    if ($Pasta) { return (Resolve-Path -LiteralPath $Pasta).Path }
    if (Test-Path -LiteralPath (Join-Path $PSScriptRoot "backend\.venv")) { return $PSScriptRoot }
    $lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "News Search.lnk"
    if (Test-Path -LiteralPath $lnk) {
        $args0 = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk).Arguments
        if ($args0 -match '-File\s+"([^"]+abrir\.ps1)"') { return (Split-Path -Parent $Matches[1]) }
    }
    if (Test-Path -LiteralPath (Join-Path $PSScriptRoot "backend\updater.py")) { return $PSScriptRoot }
    throw "instalação não encontrada. Rode reparar.cmd de dentro da pasta do News Search ou use: reparar.cmd -Pasta `"C:\caminho\do\News Search`""
}

function Get-Download([string]$url, [string]$dest, [string]$label) {
    New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
    $part = "$dest.part"
    for ($try = 1; $try -le 4; $try++) {
        $have = if (Test-Path -LiteralPath $part) { (Get-Item -LiteralPath $part).Length } else { 0 }
        try {
            $req = [Net.HttpWebRequest]::Create($url)   # validação TLS do Windows; proxy do sistema
            $req.UserAgent = "NewsSearch-Repair"; $req.Accept = "application/octet-stream"
            $req.Timeout = 30000; $req.ReadWriteTimeout = 60000
            if ($have -gt 0) { $req.AddRange([long]$have) }
            $resp = $req.GetResponse()
            $resume = ($have -gt 0 -and [int]$resp.StatusCode -eq 206)
            if (-not $resume) { $have = 0 }
            $total = if ($resp.ContentLength -gt 0) { $resp.ContentLength + $have } else { -1 }
            $in = $resp.GetResponseStream()
            $out = New-Object IO.FileStream($part, $(if ($resume) { [IO.FileMode]::Append } else { [IO.FileMode]::Create }), [IO.FileAccess]::Write)
            try {
                $buf = New-Object byte[] 262144
                while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) { $out.Write($buf, 0, $n) }
            } finally { $out.Close(); $in.Close(); $resp.Close() }
            if ($total -gt 0 -and (Get-Item -LiteralPath $part).Length -ne $total) { throw "download incompleto" }
            Move-Item -Force -LiteralPath $part $dest
            Log "   OK  $label ($([math]::Round((Get-Item -LiteralPath $dest).Length / 1MB, 1)) MB)" "Green"
            return
        } catch {
            $code = if ($_.Exception.InnerException.Response) { [int]$_.Exception.InnerException.Response.StatusCode } else { 0 }
            if ($code -eq 416) { Remove-Item -Force -LiteralPath $part -ErrorAction SilentlyContinue; continue }
            if ($try -eq 4) { throw "não foi possível baixar $label ($url): $($_.Exception.Message)" }
            Log "   falha ao baixar $label ($($_.Exception.Message)); tentando de novo ($try/4)…"; Start-Sleep -Seconds (3 * $try)
        }
    }
}

function Invoke-Installer([string]$root) {
    $inst = Join-Path $root "instalar.ps1"
    if (-not (Test-Path -LiteralPath $inst)) { throw "instalar.ps1 não encontrado em $root." }
    $instArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $inst)
    if ($PastaAtalho) { $instArgs += @("-PastaAtalho", $PastaAtalho) }
    & powershell.exe @instArgs | Out-Host
    return ($LASTEXITCODE -eq 0)
}
function Test-Venv([string]$venvPy) {
    if (-not (Test-Path -LiteralPath $venvPy)) { return $false }
    try { $o = & $venvPy -I -c "import sys,encodings;print(sys.version_info[0])" 2>$null } catch { return $false }
    return ($LASTEXITCODE -eq 0 -and "$o".Trim() -eq "3")
}

function Test-Health { try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$Porta/api/health").StatusCode -eq 200 } catch { $false } }

function Stop-Engine([string]$backend) {
    if (-not (Test-Health)) { return }
    $pidFile = Join-Path $backend "data\server.pid"
    if (Test-Path -LiteralPath $pidFile) {
        $id = [int](Get-Content -LiteralPath $pidFile -Raw)
        $proc = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($proc -and $proc.Path -and $proc.Path -like (Join-Path $backend ".venv\*")) {
            & taskkill.exe /PID $id /T /F | Out-Null
        }
    }
    for ($i = 0; $i -lt 40 -and (Test-Health); $i++) { Start-Sleep -Milliseconds 500 }
    if (Test-Health) { throw "o News Search continua aberto na porta $Porta. Feche-o (parar.cmd) e rode reparar.cmd de novo." }
    Log "   motor encerrado"
}

try {
    Write-Host "News Search — reparo" -ForegroundColor White
    $root = Find-Install
    $backend = Join-Path $root "backend"
    $work = Join-Path $backend "data\update"
    New-Item -ItemType Directory -Force (Join-Path $work "repair"), (Join-Path $work "run") | Out-Null
    $script:logFile = Join-Path $work "reparar.log"
    Log "Instalação: $root"
    $atual = (Get-Content -LiteralPath (Join-Path $root "VERSION") -Raw).Trim()
    Log "Versão instalada: $atual"

    # ---------------------------------------------------------- 1. ambiente
    Step "1/4 Ambiente Python"
    $venvPy = Join-Path $backend ".venv\Scripts\python.exe"
    if (Test-Venv $venvPy) { Log "   OK  ambiente responde (dependências e modelos são conferidos na aplicação)" "Green" }
    else {
        Log "   ambiente ausente ou quebrado: recriando com instalar.ps1"
        $null = Invoke-Installer $root
        if (-not (Test-Venv $venvPy)) { throw "não foi possível recriar o ambiente Python; veja as mensagens acima." }
    }
    $cfg = Get-Content -LiteralPath (Join-Path $backend ".venv\pyvenv.cfg")
    $basePy = ($cfg | Where-Object { $_ -match '^\s*executable\s*=\s*(.+)$' } | ForEach-Object { $Matches[1].Trim() }) | Select-Object -First 1
    if (-not $basePy) { $basePy = Join-Path (($cfg | Where-Object { $_ -match '^\s*home\s*=\s*(.+)$' } | ForEach-Object { $Matches[1].Trim() }) | Select-Object -First 1) "python.exe" }
    if (-not (Test-Path -LiteralPath $basePy)) { throw "Python base do ambiente não encontrado ($basePy). Apague backend\.venv e rode reparar.cmd de novo." }
    Log "   Python base: $basePy"

    # ---------------------------------------------------------- 2. release oficial
    Step "2/4 Última versão oficial (GitHub Releases)"
    $rel = Invoke-RestMethod -UseBasicParsing -TimeoutSec 30 -Headers @{ "User-Agent" = "NewsSearch-Repair"; "Accept" = "application/vnd.github+json" } "$Api/repos/$Repo/releases/latest"
    if ($rel.tag_name -notmatch '^v(\d+\.\d+\.\d+)$') { throw "release sem versão válida ($($rel.tag_name))." }
    $nova = $Matches[1]
    Log "   última versão: $nova"
    if (([version]$nova -lt [version]$atual) -or (([version]$nova -eq [version]$atual) -and -not $Reinstalar)) {
        Log "   a instalação já está na versão mais recente; conferindo ambiente, modelos e atalho" "Green"
        if (-not (Invoke-Installer $root)) { throw "a verificação da instalação (instalar.ps1) encontrou problemas; veja acima." }
        if (-not (Test-Health)) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "abrir.ps1") -Porta $Porta -SemNavegador }
        if (-not $SemNavegador) { Start-Process "http://127.0.0.1:$Porta" }
        Log ""; Log "Reparo concluído: nada a atualizar (versão $atual)." "Green"
        exit 0
    }
    $assets = @{}
    foreach ($a in $rel.assets) { $assets[$a.name] = $a.browser_download_url }
    $pkgName = "news-search-$nova.zip"
    foreach ($n in @($pkgName, "manifest.json", "manifest.json.sig")) { if (-not $assets[$n]) { throw "a release v$nova não tem o arquivo $n." } }

    # ---------------------------------------------------------- 3. download e verificação
    Step "3/4 Download e verificação do pacote oficial"
    $dir = Join-Path $work "repair"
    Get-ChildItem -LiteralPath $dir -File | Where-Object { $_.Name -notlike "news-search-$nova.zip*" -and $_.Name -notlike "manifest.json*" } | Remove-Item -Force
    foreach ($n in @("manifest.json", "manifest.json.sig")) { Remove-Item -Force -LiteralPath (Join-Path $dir $n) -ErrorAction SilentlyContinue; Get-Download $assets[$n] (Join-Path $dir $n) $n }
    $pkg = Join-Path $dir $pkgName
    if (-not (Test-Path -LiteralPath $pkg)) { Get-Download $assets[$pkgName] $pkg $pkgName }
    $verifier = Join-Path $work "run\verificar_reparo.py"
    @'
import hashlib, sys, zipfile
from pathlib import Path
backend, man, sig, pkg, out = sys.argv[1:6]
sys.path.insert(0, backend)
import updater as U  # atualizador JA instalado: chave publica confiavel desta instalacao
m = U.verify_manifest(Path(man).read_bytes(), Path(sig).read_bytes(), U.settings()["pubkey"])
p = Path(pkg)
if p.stat().st_size != m["package"]["size"] or U.sha256_file(p) != m["package"]["sha256"]:
    p.unlink()
    raise SystemExit("pacote diferente do manifesto assinado (descartado; rode reparar.cmd de novo)")
with zipfile.ZipFile(p) as z:
    data = z.read("backend/updater.py")
if hashlib.sha256(data).hexdigest() != m["files"]["backend/updater.py"]:
    raise SystemExit("atualizador do pacote nao confere com o manifesto assinado")
Path(out).write_bytes(data)
print(m["version"])
'@ | Set-Content -LiteralPath $verifier -Encoding ASCII
    $newUpd = Join-Path $work "run\updater.py"
    $ver = & $basePy -I $verifier $backend (Join-Path $dir "manifest.json") (Join-Path $dir "manifest.json.sig") $pkg $newUpd
    if ($LASTEXITCODE -ne 0 -or "$ver".Trim() -ne $nova) { throw "verificação de autenticidade falhou: $ver" }
    Log "   OK  assinatura Ed25519 e SHA-256 conferidos (versão $nova)" "Green"
    # truststore + raízes do certifi para o atualizador (roda com o Python base, fora do ambiente)
    $vendor = Join-Path $work "run\vendor"
    if (Test-Path -LiteralPath $vendor) { Remove-Item -Recurse -Force -LiteralPath $vendor }
    New-Item -ItemType Directory -Force $vendor | Out-Null
    $site = Join-Path $backend ".venv\Lib\site-packages"
    if (Test-Path -LiteralPath (Join-Path $site "certifi\cacert.pem")) { Copy-Item -LiteralPath (Join-Path $site "certifi\cacert.pem") (Join-Path $vendor "cacert.pem") }
    if (Test-Path -LiteralPath (Join-Path $site "truststore")) { Copy-Item -Recurse -LiteralPath (Join-Path $site "truststore") (Join-Path $vendor "truststore") }

    # ---------------------------------------------------------- 4. aplicação
    Step "4/4 Aplicando a versão $nova (backup e rollback automáticos)"
    Stop-Engine $backend
    $argv = @("-I", $newUpd, "--repair", "--root", $root, "--package", $pkg, "--manifest", (Join-Path $dir "manifest.json"),
              "--signature", (Join-Path $dir "manifest.json.sig"), "--port", "$Porta")
    if ([version]$nova -eq [version]$atual) { $argv += "--allow-same" }
    & $basePy @argv
    $code = $LASTEXITCODE
    $prog = Get-Content -LiteralPath (Join-Path $work "progress.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($code -ne 0 -or $prog.state -ne "success") {
        if (-not (Test-Health)) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "abrir.ps1") -Porta $Porta -SemNavegador }
        $msg = if ($prog.error) { $prog.error } else { "código $code" }
        if ($prog.hint) { $msg += "`n  Como resolver: $($prog.hint)" }
        throw "$msg`n  Registro detalhado: $(Join-Path $work 'update.log')"
    }
    Remove-Item -Recurse -Force -LiteralPath $dir -ErrorAction SilentlyContinue
    Log ""; Log "== Verificação final (instalar.ps1 da versão ${nova}: atalho, modelos, dependências e TLS)" "Cyan"
    if (-not (Invoke-Installer $root)) { Log "   Aviso: a versão $nova está aplicada, mas a verificação final apontou problemas (acima)." "Yellow" }
    Log ""; Log "Reparo concluído: News Search $nova instalado e validado." "Green"
    if (-not $SemNavegador) { Start-Process "http://127.0.0.1:$Porta" }
    exit 0
} catch {
    Log ""
    Log "FALHA na etapa '$($script:etapa)':" "Red"
    Log "  $($_.Exception.Message)" "Red"
    Log ""
    Log "A instalação anterior foi mantida. Depois de resolver, rode reparar.cmd de novo (downloads são retomados)." "Yellow"
    exit 1
}
