; Inno Setup 6 安裝腳本 — 產出 CourseShelf-Setup-x.y.z.exe
; 支援建立開始功能表與桌面捷徑，並於解除安裝時詢問使用者是否保留個人課程資料。

#ifndef MyAppVersion
  #define MyAppVersion "1.8.0"
#endif

#define MyAppName "課程收藏簿"
#define MyAppEnglishName "CourseShelf"
#define MyAppExeName "CourseShelf.exe"
#define MyAppPublisher "CourseShelf Contributors"
#define MyAppURL "https://github.com/a097437/CourseShelf"

[Setup]
AppId={{8E3C2B54-7C91-4D8E-9A43-6F1C8B74E210}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} ({#MyAppEnglishName}) {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppEnglishName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=CourseShelf-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} ({#MyAppEnglishName})
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "chinesetraditional"; MessagesFile: "compiler:Languages\ChineseTraditional.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

; 升級時先清掉舊版的程式元件，避免不同版本的 Qt 檔案混在一起；使用者資料在 %APPDATA%，不受影響
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\CourseShelf\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\CourseShelf\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\解除安裝 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  Answer: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\CourseShelf');
    if DirExists(DataDir) and (not UninstallSilent) then
    begin
      Answer := MsgBox(
        '是否要保留您的個人課程清單與封面圖片資料？' + #13#10 + #13#10 +
        '資料位置：' + DataDir + #13#10 + #13#10 +
        '• 點選「是 (Yes)」：保留資料（建議，重新安裝或升級後可繼續使用）' + #13#10 +
        '• 點選「否 (No)」：永久刪除所有課程資料庫與封面圖片',
        mbConfirmation,
        MB_YESNO or MB_DEFBUTTON1
      );
      if Answer = IDNO then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;
