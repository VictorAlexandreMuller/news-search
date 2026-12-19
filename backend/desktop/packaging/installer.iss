; Instalador do News Search (Inno Setup 6). Gerado por desktop/packaging/build.ps1, que define:
;   Version  versão (VERSION)       Stage  pasta montada (NewsSearch.exe, NewsSearch-Repair.exe, app\<versão>\)
;   Models   pasta com argos\ e fastembed\     OutDir   pasta de saída
;   WebView2 (opcional) instalador "Evergreen Bootstrapper" oficial da Microsoft, com assinatura conferida
; Por usuário (sem administrador): programa em %LOCALAPPDATA%\Programs\News Search, dados em %LOCALAPPDATA%\NewsSearch.
#ifndef Version
  #error "defina /DVersion=..."
#endif

[Setup]
AppId={{6C1F0E2B-6B1A-4F43-9E39-4E5753A7D1B2}
AppName=News Search
AppVersion={#Version}
AppVerName=News Search {#Version}
AppPublisher=News Search
AppPublisherURL=https://github.com/VictorAlexandreMuller/news-search
AppSupportURL=https://github.com/VictorAlexandreMuller/news-search/releases
VersionInfoVersion={#Version}
VersionInfoProductName=News Search
VersionInfoDescription=Instalador do News Search
DefaultDirName={userpf}\News Search
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutDir}
OutputBaseFilename=NewsSearch-Setup
SetupIconFile={#Stage}\icon.ico
UninstallDisplayIcon={app}\NewsSearch.exe
UninstallDisplayName=News Search
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
SetupLogging=yes
ChangesAssociations=no
ChangesEnvironment=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#Stage}\NewsSearch.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\NewsSearch-Repair.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\app\{#Version}\*"; DestDir: "{app}\app\{#Version}"; Flags: ignoreversion recursesubdirs createallsubdirs
; modelos de IA (~400 MB): dados do usuário, preservados em atualizações; só gravados se ausentes
Source: "{#Models}\*"; DestDir: "{localappdata}\NewsSearch\models"; Flags: onlyifdoesntexist recursesubdirs createallsubdirs uninsneveruninstall
#ifdef WebView2
Source: "{#WebView2}"; DestDir: "{tmp}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
#endif

[Icons]
Name: "{userprograms}\News Search"; Filename: "{app}\NewsSearch.exe"; WorkingDir: "{app}"; Comment: "News Search"
Name: "{userprograms}\Reparar o News Search"; Filename: "{app}\NewsSearch-Repair.exe"; WorkingDir: "{app}"; Comment: "Restaura a instalação a partir da última versão oficial (dados preservados)"
Name: "{userdesktop}\News Search"; Filename: "{app}\NewsSearch.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\NewsSearch.exe"; Description: "Abrir o News Search"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\NewsSearch.exe"; Parameters: "--quit"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "QuitApp"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: files; Name: "{app}\current.json"
Type: files; Name: "{app}\pending.txt"
Type: files; Name: "{app}\*.bak"
Type: files; Name: "{app}\*.new"

[Code]
var
  PreviousVersion: String;
  ModelsPage: TOutputProgressWizardPage;

function ReadVersionField(const FileName, Field: String): String;
var
  S: AnsiString;
  P, Q: Integer;
  Key: String;
begin
  Result := '';
  if not LoadStringFromFile(FileName, S) then Exit;
  Key := '"' + Field + '"';
  P := Pos(Key, S);
  if P = 0 then Exit;
  S := Copy(S, P + Length(Key), 200);
  P := Pos('"', S);
  if P = 0 then Exit;
  S := Copy(S, P + 1, 200);
  Q := Pos('"', S);
  if Q = 0 then Exit;
  Result := Copy(S, 1, Q - 1);
end;

function VersionNumber(const V: String; Index: Integer): Integer;
var
  S: String;
  I, P: Integer;
begin
  S := V + '.';
  for I := 1 to Index do
  begin
    P := Pos('.', S);
    if P = 0 then begin Result := 0; Exit; end;
    S := Copy(S, P + 1, Length(S));
  end;
  P := Pos('.', S);
  if P = 0 then begin Result := 0; Exit; end;
  Result := StrToIntDef(Copy(S, 1, P - 1), 0);
end;

{ -1: A < B · 0: iguais · 1: A > B }
function CompareVersions(const A, B: String): Integer;
var
  I, X, Y: Integer;
begin
  Result := 0;
  for I := 0 to 2 do
  begin
    X := VersionNumber(A, I);
    Y := VersionNumber(B, I);
    if X < Y then begin Result := -1; Exit; end;
    if X > Y then begin Result := 1; Exit; end;
  end;
end;

function InstalledDir(): String;
begin
  Result := '';
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6C1F0E2B-6B1A-4F43-9E39-4E5753A7D1B2}_is1',
    'InstallLocation', Result) then Result := '';
  Result := RemoveBackslashUnlessRoot(Result);
end;

function InitializeSetup(): Boolean;
var
  Dir: String;
begin
  Result := True;
  PreviousVersion := '';
  Dir := InstalledDir();
  if (Dir <> '') and FileExists(Dir + '\current.json') then
    PreviousVersion := ReadVersionField(Dir + '\current.json', 'version');
  if (PreviousVersion <> '') and (CompareVersions(PreviousVersion, '{#Version}') > 0) then
  begin
    SuppressibleMsgBox('Já está instalada uma versão mais nova do News Search (' + PreviousVersion + ').' + #13#10#13#10 +
      'Por segurança, a instalação de uma versão anterior ({#Version}) foi cancelada. Seus dados não foram alterados.',
      mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

function WebView2Installed(): Boolean;
var
  V: String;
begin
  Result :=
    (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V) and (V <> '') and (V <> '0.0.0.0')) or
    (RegQueryStringValue(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V) and (V <> '') and (V <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V) and (V <> '') and (V <> '0.0.0.0'));
end;

{ Encerra o aplicativo em execução (janelas, widget, bandeja, motor) antes de copiar arquivos. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code, I: Integer;
  Dir, Legacy, Kept: String;
begin
  Result := '';
  Dir := InstalledDir();
  if (Dir <> '') and FileExists(Dir + '\NewsSearch.exe') then
  begin
    WizardForm.StatusLabel.Caption := 'Encerrando o News Search em execução…';
    Exec(Dir + '\NewsSearch.exe', '--quit', Dir, SW_HIDE, ewWaitUntilTerminated, Code);
    { encerramento normal (pesquisas, banco, janelas); depois de 20 s, forçado }
    for I := 1 to 40 do
    begin
      Exec(ExpandConstant('{cmd}'), '/C tasklist /FI "IMAGENAME eq NewsSearchApp.exe" /NH | find /I "NewsSearchApp.exe" >nul',
           '', SW_HIDE, ewWaitUntilTerminated, Code);
      if Code <> 0 then Break;
      Sleep(500);
    end;
    if Code = 0 then
      Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM NewsSearchApp.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  end
  else
  begin
    { primeira instalação: um "News Search.lnk" existente é o da instalação por scripts (instalar.ps1). Ele é
      mantido como "News Search (versão anterior)" e o aplicativo migra o histórico dessa instalação. }
    if not WizardIsTaskSelected('desktopicon') then Exit;
    Legacy := ExpandConstant('{userdesktop}\News Search.lnk');
    Kept := ExpandConstant('{userdesktop}\News Search (versão anterior).lnk');
    if FileExists(Legacy) and not FileExists(Kept) then
      RenameFile(Legacy, Kept);
  end;
end;

procedure WriteCurrent();
var
  Prev, Json: String;
begin
  Prev := 'null';
  if (PreviousVersion <> '') and (PreviousVersion <> '{#Version}') and
     DirExists(ExpandConstant('{app}\app\') + PreviousVersion) then
    Prev := '"' + PreviousVersion + '"';
  Json := '{"version": "{#Version}", "previous": ' + Prev + ', "updated": "' +
    GetDateTimeString('yyyy/mm/dd"T"hh:nn:ss', '-', ':') + '", "by": "setup"}';
  SaveStringToFile(ExpandConstant('{app}\current.json'), Json, False);
  DeleteFile(ExpandConstant('{app}\pending.txt'));
end;

procedure RunSelfTest();
var
  Code: Integer;
begin
  ModelsPage := CreateOutputProgressPage('Validando a instalação',
    'Conferindo dependências, interface, banco de dados e modelos de IA (pode levar alguns minutos na primeira vez).');
  ModelsPage.SetProgress(0, 0);
  ModelsPage.Show;
  try
    ModelsPage.SetText('Executando a verificação da nova versão…', '');
    if not Exec(ExpandConstant('{app}\app\{#Version}\NewsSearchApp.exe'), '--selftest --ensure-models --json --log',
                ExpandConstant('{app}\app\{#Version}'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      SuppressibleMsgBox('A verificação final encontrou um problema (código ' + IntToStr(Code) + ').' + #13#10#13#10 +
        'O News Search foi instalado, mas algum recurso pode não funcionar. Detalhes em:' + #13#10 +
        ExpandConstant('{localappdata}\NewsSearch\data\logs\selftest.log') + #13#10#13#10 +
        'Se o problema continuar, execute "Reparar o News Search" no menu Iniciar.', mbError, MB_OK, IDOK);
  finally
    ModelsPage.Hide;
  end;
end;

{ WebView2 Runtime: já vem no Windows 11 e chega ao Windows 10 pelo Windows Update. Se faltar, o instalador oficial
  da Microsoft (quando incluído no build) é executado; senão, a página oficial é indicada. }
procedure InstallWebView2();
var
  Code: Integer;
begin
  if WebView2Installed() then Exit;
#ifdef WebView2
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  WizardForm.StatusLabel.Caption := 'Instalando o Microsoft Edge WebView2 Runtime (componente do Windows)…';
  Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, Code);
#endif
  if not WebView2Installed() then
    if SuppressibleMsgBox('O News Search usa o Microsoft Edge WebView2 Runtime (componente gratuito do Windows) para ' +
      'exibir a interface, e ele não foi encontrado.' + #13#10#13#10 + 'Abrir a página oficial da Microsoft para instalá-lo?',
      mbConfirmation, MB_YESNO, IDNO) = IDYES then
      ShellExec('open', 'https://developer.microsoft.com/microsoft-edge/webview2/', '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WriteCurrent();
    InstallWebView2();
    RunSelfTest();
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data, Apps: String;
  I: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { versões instaladas pelo atualizador ficam em app\; antivírus/indexador às vezes seguram um .exe por instantes }
    Apps := ExpandConstant('{app}\app');
    for I := 1 to 10 do
    begin
      if not DirExists(Apps) then Break;
      DelTree(Apps, True, True, True);
      if DirExists(Apps) then Sleep(1000);
    end;
    RemoveDir(ExpandConstant('{app}'));
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'NewsSearch');
    Data := ExpandConstant('{localappdata}\NewsSearch');
    if DirExists(Data) and not UninstallSilent() then
      if MsgBox('Remover também os dados do News Search?' + #13#10#13#10 +
                'Histórico de notícias, pesquisas, preferências, widget e modelos de IA em:' + #13#10 + Data + #13#10#13#10 +
                'Escolha "Não" para mantê-los (uma reinstalação os reutiliza).', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Data, True, True, True);
  end;
end;
