<#
.SYNOPSIS
  Gera o aplicativo desktop do News Search: NewsSearch-Setup.exe (Inno Setup) e a pasta montada para o pacote de
  atualização (app\<versão>). Não publica nada.

.DESCRIPTION
  1. dependências de empacotamento no .venv (requirements-desktop.txt)
  2. lançador NewsSearch.exe (C#, .NET Framework 4 do Windows, compilador csc.exe do próprio Windows)
  3. PyInstaller: NewsSearchApp (pasta) + NewsSearchUpdate.exe (arquivo único; também é o NewsSearch-Repair.exe)
  4. montagem: <Out>\stage\{NewsSearch.exe, NewsSearch-Repair.exe, icon.ico, app\<versão>\...}
  5. verificação do executável congelado (--selftest com os modelos reais, numa pasta de dados temporária)
  6. Inno Setup → <Out>\NewsSearch-Setup.exe

  Uso (a partir de qualquer pasta):
    powershell -ExecutionPolicy Bypass -File backend\desktop\packaging\build.ps1 [-Out DIR] [-SkipDeps] [-SkipInstaller]
      [-WebView2Bootstrapper CAMINHO]   # opcional: MicrosoftEdgeWebview2Setup.exe oficial (assinatura conferida)
#>
param(
    [string]$Out = "",
    [switch]$SkipDeps,
    [switch]$SkipInstaller,
    [switch]$SkipSelfTest,
    [string]$WebView2Bootstrapper = ""
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 3

$Here = $PSScriptRoot
$Backend = (Resolve-Path (Join-Path $Here "..\..")).Path
$Root = (Resolve-Path (Join-Path $Backend "..")).Path
if (-not $Out) { $Out = Join-Path $Root "build\desktop" }
# (PowerShell não diferencia maiúsculas: nenhuma outra variável pode se chamar $out)
$Out = [IO.Path]::GetFullPath($Out)
$Version = (Get-Content -LiteralPath (Join-Path $Root "VERSION") -Raw).Trim()
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "VERSION inválida: $Version" }
$Py = Join-Path $Backend ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Py)) { throw "Ambiente Python não encontrado em $Py (rode a instalação de desenvolvimento)" }
$Icon = Join-Path $Backend "desktop\assets\icon.ico"

function Step($n, $t) { Write-Host ""; Write-Host "[$n/6] $t" -ForegroundColor Cyan }
function Run($exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "falhou ($LASTEXITCODE): $exe $($argv -join ' ')" }
}

Write-Host "News Search $Version  ->  $Out"
New-Item -ItemType Directory -Force -Path $Out | Out-Null
if (-not (Test-Path -LiteralPath (Join-Path $Root "frontend\dist\index.html"))) { throw "frontend\dist ausente: rode npm run build" }

Step 1 "Dependências de empacotamento"
if (-not $SkipDeps) {
    Run $Py @("-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", (Join-Path $Backend "requirements.txt"),
              "-r", (Join-Path $Here "requirements-desktop.txt"))
}

Step 2 "Lançador NewsSearch.exe"
$Csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path -LiteralPath $Csc)) { $Csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
$Launcher = Join-Path $Out "NewsSearch.exe"
Run $Csc @("-nologo", "-optimize+", "-target:winexe", "-platform:anycpu", "-win32icon:$Icon", "-out:$Launcher",
           (Join-Path $Backend "desktop\launcher\Launcher.cs"))

Step 3 "PyInstaller (aplicativo e atualizador)"
$Work = Join-Path $Out "work"
$Dist = Join-Path $Out "dist"
Push-Location $Backend
try {
    Run $Py @("-m", "PyInstaller", (Join-Path $Here "newssearch.spec"), "--noconfirm", "--clean", "--log-level", "WARN",
              "--distpath", $Dist, "--workpath", $Work)
} finally { Pop-Location }

Step 4 "Montagem"
$Stage = Join-Path $Out "stage"
if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
$AppDir = Join-Path $Stage "app\$Version"
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
Copy-Item -Path (Join-Path $Dist "NewsSearchApp\*") -Destination $AppDir -Recurse
Copy-Item -LiteralPath (Join-Path $Dist "NewsSearchUpdate.exe") -Destination $AppDir
Copy-Item -LiteralPath $Launcher -Destination $AppDir
Copy-Item -LiteralPath $Launcher -Destination $Stage
Copy-Item -LiteralPath (Join-Path $Dist "NewsSearchUpdate.exe") -Destination (Join-Path $Stage "NewsSearch-Repair.exe")
Copy-Item -LiteralPath $Icon -Destination $Stage
$Models = Join-Path $Backend "models"
foreach ($m in @("argos\en_pb-1_9", "argos\es_pt-1_0", "fastembed")) {
    if (-not (Test-Path -LiteralPath (Join-Path $Models $m))) { throw "modelo ausente: $Models\$m (rode instalar.ps1 ou o --selftest --ensure-models)" }
}
$size = (Get-ChildItem -LiteralPath $AppDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("aplicativo: {0:N0} MB em {1}" -f $size, $AppDir)

Step 5 "Verificação do executável (dependências, banco, modelos reais)"
if (-not $SkipSelfTest) {
    $TestHome = Join-Path $Out "selftest-home"
    if (Test-Path -LiteralPath $TestHome) { Remove-Item -LiteralPath $TestHome -Recurse -Force }
    New-Item -ItemType Directory -Force -Path (Join-Path $TestHome "data") | Out-Null
    # junção (sem cópia de 400 MB) para os modelos do ambiente de desenvolvimento
    cmd /c mklink /J "$(Join-Path $TestHome 'models')" "$Models" | Out-Null
    $env:NEWS_SEARCH_HOME = $TestHome
    try {
        $selfOut = & (Join-Path $AppDir "NewsSearchApp.exe") --selftest --json 2>&1 | Out-String
        $code = $LASTEXITCODE
    } finally { Remove-Item Env:NEWS_SEARCH_HOME }
    cmd /c rmdir "$(Join-Path $TestHome 'models')" | Out-Null
    Write-Host $selfOut.Trim()
    if ($code -ne 0) { throw "o executável não passou na verificação (código $code)" }
}

Step 6 "Instalador (Inno Setup)"
if ($SkipInstaller) { Write-Host "pulado"; exit 0 }
$Iscc = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $Iscc) { throw "Inno Setup 6 não encontrado (https://jrsoftware.org/isdl.php)" }
$isArgs = @("/Q", "/DVersion=$Version", "/DStage=$Stage", "/DModels=$Models", "/DOutDir=$Out")
if ($WebView2Bootstrapper) {
    $sig = Get-AuthenticodeSignature -LiteralPath $WebView2Bootstrapper
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "O=Microsoft Corporation") {
        throw "WebView2 bootstrapper sem assinatura válida da Microsoft: $($sig.Status)"
    }
    $isArgs += "/DWebView2=$WebView2Bootstrapper"
}
Run $Iscc ($isArgs + @((Join-Path $Here "installer.iss")))
$Setup = Join-Path $Out "NewsSearch-Setup.exe"
Write-Host ("OK: {0} ({1:N0} MB)" -f $Setup, ((Get-Item -LiteralPath $Setup).Length / 1MB)) -ForegroundColor Green
