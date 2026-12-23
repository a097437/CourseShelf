# 實際安裝、換語言升級、啟動再解除安裝，檢查安裝檔。只給 GitHub Actions 用，不要在自己的電腦執行。
$ErrorActionPreference = "Stop"
if ($env:GITHUB_ACTIONS -ne "true") { throw "This script installs and removes CourseShelf; run it on GitHub Actions only." }

$setup = (Get-ChildItem dist/CourseShelf-Setup-*.exe | Select-Object -First 1).FullName
$app = Join-Path $env:RUNNER_TEMP "CourseShelf 安裝測試"
$menu = [Environment]::GetFolderPath("Programs")
$desktop = [Environment]::GetFolderPath("DesktopDirectory")

function Get-Shortcuts([string]$root) {
  @(Get-ChildItem $root -Recurse -Filter *.lnk | Where-Object { $_.BaseName -match "收藏簿" } | ForEach-Object BaseName | Sort-Object)
}
function Assert-Same($actual, $expected, [string]$what) {
  if ((@($actual) -join "|") -cne (@($expected) -join "|")) { throw "$what : got '$(@($actual) -join "|")', expected '$(@($expected) -join "|")'" }
  Write-Host "OK  $what : $(@($actual) -join ' | ')"
}
function Invoke-Setup([string]$file, [string[]]$options) {
  $p = Start-Process $file -ArgumentList $options -PassThru
  if (-not $p.WaitForExit(120000)) { $p.Kill(); throw "$file did not finish" }
  if ($p.ExitCode -ne 0) { throw "$file exited with $($p.ExitCode)" }
}

$cases = @(
  @{ Lang = "chinesesimplified"; Code = "zh_CN"; Name = "课程收藏簿"; Remove = "卸载 课程收藏簿" },
  @{ Lang = "chinesetraditional"; Code = "zh_TW"; Name = "課程收藏簿"; Remove = "解除安裝 課程收藏簿" },
  @{ Lang = "chinesesimplified"; Code = "zh_CN"; Name = "课程收藏簿"; Remove = "卸载 课程收藏簿" },
  @{ Lang = "english"; Code = "en"; Name = "課程收藏簿"; Remove = "解除安裝 課程收藏簿" }
)
foreach ($case in $cases) {
  # 直接蓋過上一種語言，順便檢查升級時不會留下兩個捷徑
  Invoke-Setup $setup @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/LANG=$($case.Lang)", "/TASKS=desktopicon", "`"/DIR=$app`"")
  Assert-Same (Get-Shortcuts $menu) @(@($case.Name, $case.Remove) | Sort-Object) "$($case.Lang) start menu"
  Assert-Same (Get-Shortcuts $desktop) @($case.Name) "$($case.Lang) desktop"
  $entry = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" | Where-Object { $_.PSChildName -like "*8E3C2B54*" }
  Assert-Same $entry.DisplayName "$($case.Name) (CourseShelf)" "$($case.Lang) installed apps"

  # 沒有設定檔時，程式要用安裝時選的語言開啟
  $env:COURSESHELF_DATA_DIR = Join-Path $env:RUNNER_TEMP "data-$([guid]::NewGuid())"
  $run = Start-Process (Join-Path $app "CourseShelf.exe") -PassThru
  $deadline = (Get-Date).AddSeconds(60)
  while ($run.MainWindowHandle -eq 0 -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500; $run.Refresh() }
  Start-Sleep -Seconds 2
  [void]$run.CloseMainWindow()
  if (-not $run.WaitForExit(20000)) { $run.Kill(); throw "CourseShelf did not close" }
  $saved = Get-Content (Join-Path $env:COURSESHELF_DATA_DIR "settings.json") -Raw -Encoding utf8 | ConvertFrom-Json
  Assert-Same $saved.language $case.Code "$($case.Lang) first start"
}

# 打開「開機時自動啟動」後會留下的兩筆記錄，解除安裝時要一起清掉
$startup = @("Run", "Explorer\StartupApproved\Run") | ForEach-Object { "HKCU:\Software\Microsoft\Windows\CurrentVersion\$_" }
$startup | Where-Object { -not (Test-Path $_) } | ForEach-Object { [void](New-Item $_ -Force) }
Set-ItemProperty $startup[0] -Name CourseShelf -Value "`"$(Join-Path $app 'CourseShelf.exe')`""
Set-ItemProperty $startup[1] -Name CourseShelf -Type Binary -Value ([byte[]](3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0))

# 用過「找課程」後會留下的登入狀態與瀏覽紀錄，解除安裝時也要刪除
$browsing = Join-Path $env:LOCALAPPDATA "CourseShelf"
[void](New-Item (Join-Path $browsing "browser\EBWebView") -ItemType Directory -Force)
Set-Content (Join-Path $browsing "browser\EBWebView\Cookies") "test"

Invoke-Setup (Join-Path $app "unins000.exe") @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
Start-Sleep -Seconds 3
foreach ($key in $startup) {
  if ((Get-Item $key).GetValueNames() -contains "CourseShelf") { throw "$key was left behind" }
}
Write-Host "OK  startup entries after uninstall"
if (Test-Path $browsing) { throw "$browsing was left behind" }
Write-Host "OK  browsing data after uninstall"
Assert-Same (Get-Shortcuts $menu) @() "start menu after uninstall"
Assert-Same (Get-Shortcuts $desktop) @() "desktop after uninstall"
if (Test-Path (Join-Path $app "install.ini")) { throw "install.ini was left behind" }
