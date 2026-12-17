# 課程收藏簿（CourseShelf）

[繁體中文](README.md) | [English](README.en.md)

**課程收藏簿（CourseShelf）** 是一款免費、開源的原生桌面應用程式，讓你輕鬆建立並管理自己在各個線上學習平台購買過的課程清單。

所有資料皆完全儲存在你的本機電腦中，**不是網頁服務、不需要開啟瀏覽器才能瀏覽清單，也不依賴任何雲端帳號**。無論你在多少不同的學習網站買過課程，都能集中整理在同一個清爽快速的收藏簿裡，隨時搜尋、分類與查閱筆記。

---

## 畫面預覽（Screenshots）

> 預留截圖位置：實際發佈時可將畫面截圖放入 [`docs/screenshots/`](docs/screenshots/) 資料夾並替換下方圖片檔案。

| 主視窗（卡片網格檢視・淺色模式） | 主視窗（深色模式與標籤篩選） |
| :---: | :---: |
| `![卡片檢視預覽](docs/screenshots/main-grid-light.png)` | `![深色模式預覽](docs/screenshots/main-grid-dark.png)` |

| 課程詳細面板 | 新增／編輯課程對話框 |
| :---: | :---: |
| `![詳細面板預覽](docs/screenshots/course-detail.png)` | `![新增編輯預覽](docs/screenshots/course-editor.png)` |

---

## 功能特色

- **純原生桌面體驗**：採用 Python 3.11+ 與 PySide6（Qt 6 Widgets）打造，完全不使用 WebView 或網頁包裝技術，啟動快、記憶體佔用低。
- **跨平台通用整理**：適用於任何線上課程網站。貼上網址時會自動顯示網域站別；針對支援的特定課程網址結構（如 `/products/職稱-講師名稱-語系`），亦額外提供站別標示與講師名稱自動推測功能。
- **卡片網格與清單雙檢視**：
  - 卡片顯示 16:9 封面縮圖、講師、站別、課名、分類標籤與筆記前兩行。
  - 雙擊任一門課即可開啟詳細面板，檢視高畫質大圖、完整筆記、加入日期，並透過「開啟課程頁」按鈕以系統預設瀏覽器安全開啟網址（僅接受 `https://`）。
- **多選標籤篩選、延遲搜尋與排序**：
  - 左側標籤欄顯示各標籤的課程數，點選即可單選或多選篩選。
  - 上方搜尋框支援延遲觸發（Debounce），搭配背景非同步縮圖快取，即使收藏超過 500 門課程也能順暢捲動。
  - 支援依「最近加入」、「講師 A→Z」或「課程名稱」排序。
- **直覺的封面圖片管理**：
  - 支援選擇檔案、直接拖曳圖片進入對話框，或從剪貼簿貼上（支援 JPG、PNG、WebP、GIF）。
  - 寬度超過 1600px 的大圖會自動等比例縮小後再儲存，並額外建立 480px 寬的快取縮圖；換圖或刪除課程時自動清理舊圖片檔。
  - 未設定圖片時，自動以講師名稱前兩個字搭配名稱雜湊固定色塊作為封面。
- **剪貼簿快速新增與重複網址提醒**：
  - 在主視窗直接按 `Ctrl+V`：若剪貼簿內是網址，自動開啟新增對話框並帶入網址；若是圖片則自動帶入封面圖。
  - 輸入已存在於清單中的網址時，對話框內會即時提示「這門課已經在清單裡了」並列出該門課程（自動忽略查詢參數與結尾斜線）。
- **一鍵複製純文字清單**：將目前篩選結果複製成整齊的純文字（每門課一行 `講師｜課名　#標籤`，下一行附上網址），方便分享或貼到筆記軟體。
- **完整 `.zip` 備份匯出與匯入**：
  - 「匯出備份」將所有課程資料（`data.json`）與封面圖片（`images/`）打包成單一 `.zip` 檔案。
  - 「匯入備份」支援 **合併**（依網址自動略過重複課程）與 **全部取代**（執行前會再次確認，避免誤刪）。
- **外觀與體驗細節**：支援高 DPI 螢幕、淺色／深色／跟隨系統主題切換、視窗大小與位置自動還原、友善錯誤提示對話框與本機錯誤日誌紀錄。

### 鍵盤快捷鍵

| 快捷鍵 | 功能說明 |
| :--- | :--- |
| `Ctrl+N` | 新增課程 |
| `Ctrl+V` | 快速新增（剪貼簿為網址或圖片時自動帶入新增對話框） |
| `Ctrl+F` | 聚焦至上方搜尋框 |
| `Ctrl+E` | 編輯目前選取的課程 |
| `Delete` | 刪除目前選取的課程（刪除前會跳出確認對話框） |

---

## 下載與安裝方法

### Windows 10 / 11（推薦使用安裝檔）

1. 前往本專案的 **GitHub Releases** 頁面。
2. 下載最新版本的安裝程式 `CourseShelf-Setup-x.y.z.exe`。
3. 執行安裝程式，依畫面指示選擇安裝位置，以及是否建立桌面捷徑與開始功能表捷徑。
4. 若日後需要移除，可從「Windows 設定 → 應用程式 → 已安裝的應用程式」或開始功能表執行解除安裝程式；解除安裝時會詢問你是否要保留個人課程清單與圖片資料。

#### 關於 Windows SmartScreen「Windows 已保護您的電腦」警告說明

由於本專案為免費開源軟體，發佈的 Windows 安裝檔與執行檔目前**未購買商業程式碼簽章憑證（Code Signing Certificate）**。第一次執行下載的安裝檔時，Windows Defender SmartScreen 可能會跳出藍色提示視窗顯示「Windows 已保護您的電腦」。

若你確認安裝檔是從本專案官方 GitHub Releases 頁面下載：
1. 點選視窗中的 **「其他資訊」（More info）**。
2. 點選下方出現的 **「仍要執行」（Run anyway）** 即可正常啟動安裝程式。
3. 若你不放心執行預先編譯的安裝檔，也可以直接檢視本專案全部原始碼，並依下方「從原始碼執行」步驟自行啟動。

### macOS

1. 前往 **GitHub Releases** 下載 `CourseShelf-x.y.z-macOS.dmg`。
2. 打開 `.dmg` 映像檔，將 `CourseShelf.app` 拖曳至 `Applications`（應用程式）資料夾。
3. 因應用程式未經 Apple 付費開發者簽章公證，首次開啟若出現無法驗證開發者的提示，請至「系統設定 → 隱私權與安全性」點選「強制打開」，或在應用程式圖示上按右鍵選擇「打開」。

---

## 快速試用範例資料

專案內的 [`sample/sample-backup.zip`](sample/sample-backup.zip) 附有 **3 筆虛構的範例課程**（含原創示意封面與無圖片色塊展示）。啟動軟體後：
1. 點選畫面上方 **「備份 ▾ → 匯入備份...」**（或首次空畫面中間的 **「匯入備份檔...」**）。
2. 選擇 `sample/sample-backup.zip` 並選取「合併」即可立即體驗搜尋、多標籤篩選、詳細面板與檢視切換功能。

---

## 從原始碼執行

適用 Windows 10/11、macOS 與 Linux（需安裝 **Python 3.11** 或以上版本）：

```bash
# 1. 取得原始碼
git clone https://github.com/a097437/CourseShelf.git
cd CourseShelf

# 2. （建議）建立並啟動虛擬環境
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

# 3. 安裝相依套件
pip install -r requirements.txt

# 4. 啟動課程收藏簿
python -m courseshelf
```

---

## 打包與製作安裝檔

### 1. 使用 PyInstaller 打包可執行檔

```bash
pip install pyinstaller

# （選用）重新由原創 SVG 產生 PNG / ICO 圖示與範例備份檔
python scripts/generate_assets.py
python scripts/generate_sample_backup.py

# 依 CourseShelf.spec 打包
pyinstaller CourseShelf.spec --noconfirm --clean
```

- Windows 產出目錄：`dist\CourseShelf\CourseShelf.exe`
- macOS 產出應用程式：`dist/CourseShelf.app`

### 2. 使用 Inno Setup 製作 Windows 安裝程式

1. 安裝 [Inno Setup 6](https://jrsoftware.org/isinfo.php)（安裝時包含繁體中文語系檔 `ChineseTraditional.isl`）。
2. 先完成上方 PyInstaller 打包步驟，確認 `dist\CourseShelf\CourseShelf.exe` 已產生。
3. 以 Inno Setup Compiler 開啟 [`installer/CourseShelf.iss`](installer/CourseShelf.iss) 進行編譯，或在終端機執行：
   ```powershell
   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=0.1.0 installer\CourseShelf.iss
   ```
4. 編譯完成後將於 `dist\` 產出 `CourseShelf-Setup-0.1.0.exe`。

### 3. GitHub Actions 自動建置發佈

本專案已設定 [`.github/workflows/release.yml`](.github/workflows/release.yml)。只要推送 `v*` 格式的版本標籤（例如 `v0.1.0`）：

```bash
git tag v0.1.0
git push origin v0.1.0
```

GitHub Actions 便會自動在 Windows 與 macOS 環境跑完測試、打包 Windows 安裝檔（`.exe`）與 macOS 映像檔（`.dmg`），並上傳至對應的 GitHub Release。

---

## 資料存放位置與備份說明

軟體使用 `platformdirs` 取得各作業系統標準的使用者資料目錄（亦可於軟體內「設定」對話框直接查看路徑並點選「開啟資料夾」）：

- **Windows**：`%APPDATA%\CourseShelf`（即 `C:\Users\<使用者名稱>\AppData\Roaming\CourseShelf`）
- **macOS**：`~/Library/Application Support/CourseShelf`
- **Linux**：`~/.local/share/CourseShelf`

資料夾內容結構：
- `courses.db`：SQLite 資料庫（內含結構版本號與自動遷移機制）
- `images/`：縮放最佳化後的課程封面圖片與 `images/thumbs/` 480px 縮圖快取
- `settings.json`：主題配色、檢視模式與視窗位置大小設定
- `courseshelf.log`：執行期錯誤紀錄檔

**備份建議**：換電腦或重灌系統前，只需在軟體內點選「備份 ▾ → 匯出備份...」產生 `.zip` 檔，再到新電腦透過「匯入備份...」載入即可完整還原所有課程、標籤、筆記與封面圖片。

---

## 執行測試與如何貢獻

執行自動化單元與整合測試：

```bash
pip install pytest
pytest
```

我們非常歡迎社群貢獻！如果你想新增功能、回報問題、協助翻譯其他語言介面（所有介面字串皆集中於 [`courseshelf/i18n.py`](courseshelf/i18n.py)），請先參閱 [貢獻指南（CONTRIBUTING.md）](CONTRIBUTING.md)。

---

## 授權條款

- 本專案原始碼採用 [MIT License](LICENSE) 授權釋出。
- 第三方相依套件（PySide6 LGPL-3.0、Pillow、platformdirs）授權資訊請見 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
