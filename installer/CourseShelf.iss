; Inno Setup 6 安裝腳本 — 產出 CourseShelf-Setup-x.y.z.exe
; 支援建立開始功能表與桌面捷徑，並於解除安裝時詢問使用者是否保留個人課程資料。

#ifndef MyAppVersion
  #define MyAppVersion "2.2.0"
#endif

; 名稱跟著安裝語言走，內容在 [CustomMessages]
#define MyAppName "{cm:AppDisplayName}"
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
; 安裝檔本身的檔案資訊不能跟著語言變，固定用繁體中文
VersionInfoDescription=課程收藏簿 Setup
VersionInfoProductName=課程收藏簿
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
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
chinesetraditional.AppDisplayName=課程收藏簿
chinesesimplified.AppDisplayName=课程收藏簿
english.AppDisplayName=課程收藏簿
chinesetraditional.UninstallShortcut=解除安裝 課程收藏簿
chinesesimplified.UninstallShortcut=卸载 课程收藏簿
english.UninstallShortcut=解除安裝 課程收藏簿
; 第一次啟動時的介面語言，代碼與 courseshelf/i18n.py 相同
chinesetraditional.AppLanguage=zh_TW
chinesesimplified.AppLanguage=zh_CN
english.AppLanguage=en
chinesetraditional.KeepData=是否要保留您的個人課程清單與封面圖片資料？%n%n資料位置：%1%n%n• 點選「是 (Yes)」：保留資料（建議，重新安裝或升級後可繼續使用）%n• 點選「否 (No)」：永久刪除所有課程資料庫與封面圖片
chinesesimplified.KeepData=是否保留您的个人课程列表和封面图片数据？%n%n数据位置：%1%n%n• 点击“是 (Yes)”：保留数据（推荐，重新安装或升级后可以继续使用）%n• 点击“否 (No)”：永久删除所有课程数据库和封面图片
english.KeepData=Keep your course list and cover images?%n%nLocation: %1%n%n• Yes: keep the data (recommended; you can use it again after reinstalling or upgrading)%n• No: permanently delete the course database and all cover images

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

; 升級時先清掉舊版的程式元件，避免不同版本的 Qt 檔案混在一起；使用者資料在 %APPDATA%，不受影響
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; 升級時換了安裝語言，捷徑名稱會不同；先刪掉另一種名稱，才不會留下兩個捷徑
Type: files; Name: "{group}\課程收藏簿.lnk"; Languages: chinesesimplified
Type: files; Name: "{group}\解除安裝 課程收藏簿.lnk"; Languages: chinesesimplified
Type: files; Name: "{autodesktop}\課程收藏簿.lnk"; Languages: chinesesimplified; Tasks: desktopicon
Type: files; Name: "{group}\课程收藏簿.lnk"; Languages: chinesetraditional english
Type: files; Name: "{group}\卸载 课程收藏簿.lnk"; Languages: chinesetraditional english
Type: files; Name: "{autodesktop}\课程收藏簿.lnk"; Languages: chinesetraditional english; Tasks: desktopicon

[Files]
Source: "..\dist\CourseShelf\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\CourseShelf\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallShortcut}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

; 記下安裝時選的語言；程式只在第一次啟動、還沒有設定檔時讀取
[INI]
Filename: "{app}\install.ini"; Section: "Setup"; Key: "Language"; String: "{cm:AppLanguage}"

[UninstallDelete]
Type: files; Name: "{app}\install.ini"
; 「找課程」的登入狀態與瀏覽紀錄；位置要和 courseshelf/paths.py 的 browser_dir 相同
Type: filesandordirs; Name: "{localappdata}\CourseShelf\browser"
Type: dirifempty; Name: "{localappdata}\CourseShelf"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  Answer: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    // 使用者在程式裡打開「開機時自動啟動」時寫入的項目，名稱要和 courseshelf/autostart.py 相同
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'CourseShelf');
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run', 'CourseShelf');
    DataDir := ExpandConstant('{userappdata}\CourseShelf');
    if DirExists(DataDir) and (not UninstallSilent) then
    begin
      Answer := MsgBox(
        FmtMessage(CustomMessage('KeepData'), [DataDir]),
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
