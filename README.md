# 課程收藏簿（CourseShelf）

[繁體中文](README.md) | [简体中文](README.zh-CN.md) | [English](README.en.md)

**課程收藏簿（CourseShelf）** 是一款專為 **Windows 10 / 11** 打造的免費、開源純原生桌面應用程式，讓你輕鬆建立並管理自己在各個線上學習平台購買過的繪圖、3D 與各類線上課程清單。

所有資料皆完全儲存在你的本機電腦中，**不是網頁服務、不需要開啟瀏覽器才能瀏覽清單，也不依賴任何雲端帳號**。無論你購買了數十門或數百門課，都能集中管理課程網址、購買價格、百度網盤／Google 雲端連結、提取碼、解壓縮密碼、本機資料夾與觀看進度。

![課程收藏簿主視窗：左側導覽、中間課程封面卡片、右側詳細面板](docs/screenshots/cover-shelf-light.png)

<details>
<summary>深色模式（莫蘭迪・霧藍）</summary>

![深色模式的主視窗](docs/screenshots/cover-shelf-dark.png)

</details>

---

## 功能特色

- **純原生 Windows 桌面體驗**：採用 Python 3.11～3.13、PySide6（Qt 6 Widgets）與 FluentQt 元件打造，介面符合 Windows 11 風格，完全不使用 WebView 或網頁包裝技術，啟動快、記憶體佔用低。
- **智慧雙模式網頁自動辨識與截圖**：
  - 貼上課程網址後，於背景自動擷取網頁標題、繪師／講師名稱與官方高清封面圖（支援 OpenGraph、JSON-LD、`__NEXT_DATA__` 與 Coloso 網址結構推測）。
  - Coloso 與 Fast Campus 的課程頁辨識得最完整，還會填入價格、分類標籤、字幕、素材、課程介紹與章節大綱。
  - 若網站無法取得封面圖，或手動點選「擷取網頁截圖」，會自動透過 Windows 內建 Microsoft Edge（或 Chrome）無頭模式拍攝 `1280×720` 真實網頁畫面截圖作為封面。
- **購買價格與多幣別累計花費統計**：
  - 支援填寫購買金額與幣別（`TWD` / `CNY` / `USD` / `JPY` / `KRW`），於卡片、清單與詳細頁清晰顯示。
  - 於狀態列即時顯示篩選清單的已下載門數與各幣別累計花費。
- **百度網盤／Google 雲端下載與密碼管理**：
  - 專屬「雲端連結」、「提取碼」、「解壓密碼」欄位；直接貼上賣家發貨的整段百度分享文字（如 `链接：https://pan.baidu.com/s/... 提取码：abcd 解压密码：xxx`）即可自動拆解並填入對應欄位（主視窗 `Ctrl+V` 亦支援）。
  - 詳細頁與右鍵選單提供一鍵開啟雲端連結、一鍵複製提取碼與解壓密碼。
  - **撞課／重複購買防護**：除了標準化比對課程官網網址外，亦同步標準化比對百度網盤（含 `/s/` 與 `surl=`）及 Google Drive（檔案／資料夾 ID）雲端連結。
- **本機資料夾綁定、處理進度與觀看進度**：
  - 下載狀態是一條處理管線：`未下載` → `下載中` → `待解壓整理` → `待上傳雲端` → `已上傳個人雲端`／`已歸檔硬碟`／`雲端＋硬碟雙備份`；另有觀看進度（`未觀看`／`觀看中`／`已看完`）與檔案完整性，卡片與右鍵選單都能快速檢視與切換。
  - 綁定本機或外接硬碟課程資料夾，一鍵以 Windows 檔案總管開啟（外接硬碟未連接時提供友善提示）。
  - 支援標記字幕類型（繁中／簡中／AI 機翻中字／原文／無字幕）與「附筆刷／工程檔／素材」，並可從上方的「篩選」按鈕快速過濾。
- **卡片與清單雙檢視、流程看板、多選標籤與非同步縮圖快取**：
  - 左側的流程看板把課程分成待下載、待解壓、待上傳、已上雲、已歸檔五欄，拖到另一欄就會改保存狀態，拖錯可以復原；上方的彩色進度條顯示各階段的數量。
  - 左側標籤欄支援多選篩選與課程數統計，搭配延遲搜尋（Debounce）與 480px 非同步縮圖快取，500 門以上課程依然捲動流暢。
  - 視窗、選單與側邊欄都有平順的過場動畫，可以在「設定 → 外觀」關閉。
  - 封面圖支援選檔、拖曳、剪貼簿貼上、自動抓官網圖與網頁截圖；大圖自動等比例縮至 1600px 內，無圖時依講師名稱雜湊產生專屬固定色塊。
- **純文字清單複製與完整 `.zip` 備份**：
  - 一鍵複製目前篩選結果成純文字清單（含價格與標籤）。
  - 匯出／匯入單一 `.zip` 備份檔（含 `data.json` 與 `images/`），支援 **合併**（同時依官網網址與雲端連結自動略過重複課程）與 **全部取代**（二次確認防誤刪），並完全向下相容舊版 v1 備份檔。

- **v1.4 工作流**：
  - **右側詳細面板與左側導覽**：點一下課程就在右側看到封面、所有連結與密碼（一鍵複製）、本機資料夾與購買資訊；左側有快速檢視（願望清單、連結快過期、待整理、待補檔…）、歸檔硬碟與標籤。勾選多門課可批次改狀態、評分、加標籤、放進資料夾或移到回收桶。
  - **多組雲端資源與個人歸檔**：除了賣家的來源連結，還能記錄自己的歸檔連結、連結到期日與多組額外資源（筆刷包、字幕補丁、第二個分享連結）。
  - **本機資料夾工具**：背景掃描資料夾大小、影片數與目錄樹（硬碟沒接上也能查）；外接硬碟換代號會自動找回；依範本重新命名資料夾；用 7-Zip／Bandizip 一鍵解壓（自動帶入解壓密碼）。
  - **拖曳上傳到 Google 雲端硬碟**：在左側登入 Google 後，把課程拖到雲端資料夾就會在背景上傳，斷線會自動接著傳，完成後自動更新狀態並記下網址。登入是選用的，不登入也能使用其他所有功能。
  - **Rclone 上傳個人雲端**：產生 `rclone copy` 指令，或在背景依序上傳並顯示進度與日誌，完成後自動更新狀態並填入歸檔路徑。
  - **買前批次查重與願望清單**：一次貼上賣家的課程清單，分成已擁有、疑似撞課（繁簡、全半形與網址寫法都會比對）、已在願望清單與未購買；願望清單的課程買了之後可一鍵轉為已購買。
- **保存刻度**：每張課程卡片底部有下載、解壓、上傳、歸檔、雙備份五段進度，一眼看出哪些課還沒備份好。
- **排序與篩選**：依加入、修改或購買時間、名稱、講師、評分、價格與檔案大小排序，也能手動拖動或隨機排列；可用評分、封面顏色（含自訂顏色）、加入時間與檔案大小等條件篩選。
- **我的資料夾與評分**：把課程拖進左側資料夾分類，一門課可以放進多個資料夾，不會移動電腦上的檔案；每門課可以評 1 到 5 顆星。
- **自訂外觀**：點標題就能改檢視的名稱，用拉桿或 Ctrl＋滑鼠滾輪調整卡片大小；卡片與詳細面板會列出封面的主要顏色，點顏色可以找出相近的課程。
- **回收桶**：刪除的課程可以還原，永久刪除前會先詢問並自動備份。
- **資料庫統計**：用橫條圖查看下載狀態、觀看進度、講師、標籤、每年花費與佔用空間；左側導覽下方也會顯示重點數字。
- **主題與色系**：淺色、深色、高對比或跟隨系統；另有霧藍、鼠尾草綠、乾燥玫瑰、藕紫、燕麥奶茶五種莫蘭迪色系，在「設定 → 外觀」選了立即套用。
- **課程主視覺截圖**：從課程網頁拍下含標題與講師名字的主視覺圖（寬 1920 像素）當封面，也能下載到電腦。
- **課程介紹與大綱快照**：辨識課程網址時，把課程介紹與章節大綱存成純文字，網頁下架後仍能查閱、複製與搜尋。
- **資料庫健檢與清理**：在背景找出遺失的資料夾、疑似重複的課程與沒有課程使用的圖片，逐項處理或一次清理。
- **玻璃效果**：視窗可改成透出桌布色調的「柔和玻璃」，或透出後方畫面的「清透玻璃」，透明程度用滑桿調整（需要 Windows 11 22H2 以上）。
- **繁體中文／简体中文／English 介面**：在「設定 → 一般」切換介面語言，重新啟動後套用。
- **開機時自動啟動**：在「設定 → 一般」打開後，登入 Windows 就會自動打開課程收藏簿（預設關閉）。

### 鍵盤快捷鍵

| 快捷鍵 | 功能說明 |
| :--- | :--- |
| `Ctrl+N` | 新增課程 |
| `Ctrl+V` | 快速新增（剪貼簿為課程網址、百度／Google 雲端分享文字或圖片時自動帶入新增對話框） |
| `Ctrl+F`／`Ctrl+K` | 聚焦至上方搜尋框 |
| `Ctrl+E` | 編輯目前選取的課程 |
| `Ctrl+Shift+C` | 複製目前課程的封面圖片 |
| `Ctrl+Z` | 復原看板上的移動 |
| `Ctrl+←`／`Ctrl+→` | 在看板上把課程移到隔壁欄 |
| `Ctrl+B` | 收合／展開左側邊欄 |
| `Ctrl+I` | 顯示／隱藏右側詳細面板 |
| `Ctrl+Shift+D` | 開啟買前批次查重 |
| `Ctrl+A` | 全選本頁課程 |
| `F5`／`Ctrl+R` | 重新載入資料庫 |
| `Delete` | 把目前選取的課程移到回收桶 |

---

## 下載與安裝方法（Windows 10 / 11）

1. 前往本專案的 **GitHub Releases** 頁面。
2. 下載最新版本的 Windows 安裝程式 `CourseShelf-Setup-x.y.z.exe`。
3. 執行安裝程式，選擇語言（繁體中文、簡體中文或英文），再依畫面指示選擇安裝位置，以及是否建立桌面捷徑與開始功能表捷徑。
4. 若日後需要移除，可從「Windows 設定 → 應用程式 → 已安裝的應用程式」或開始功能表執行解除安裝程式；解除安裝時會詢問你是否要保留個人課程清單與圖片資料。

#### 關於 Windows SmartScreen「Windows 已保護您的電腦」警告說明

由於本專案為免費開源軟體，發佈的 Windows 安裝檔目前**未購買商業程式碼簽章憑證（Code Signing Certificate）**。第一次執行下載的安裝檔時，Windows Defender SmartScreen 可能會跳出藍色提示視窗顯示「Windows 已保護您的電腦」。

若你確認安裝檔是從本專案官方 GitHub Releases 頁面下載：
1. 點選視窗中的 **「其他資訊」（More info）**。
2. 點選下方出現的 **「仍要執行」（Run anyway）** 即可正常啟動安裝程式。
3. 若你不放心執行預先編譯的安裝檔，也可以直接檢視本專案全部原始碼，並依下方「從原始碼執行」步驟自行啟動。

---

## 快速試用範例資料

專案內的 [`sample/sample-backup.zip`](sample/sample-backup.zip) 附有 **3 筆虛構的範例課程**（包含價格、幣別、下載／觀看狀態、字幕、素材與示範封面）。啟動軟體後：
1. 點選畫面上方 **「備份 ▾ → 匯入備份...」**（或首次空畫面中間的 **「匯入備份檔...」**）。
2. 選擇 `sample/sample-backup.zip` 並選取「合併」即可立即體驗所有篩選、花費統計與詳細面板功能。

---

## 從原始碼執行（Windows）

需安裝 **Python 3.11～3.13**（介面元件庫 FluentQt 目前不支援 3.14 以上）：

```powershell
# 1. 取得原始碼
git clone https://github.com/a097437/CourseShelf.git
cd CourseShelf

# 2. 建立並啟動虛擬環境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. 安裝相依套件
pip install -r requirements.txt

# 4. 啟動課程收藏簿
python -m courseshelf
```

---

## 打包與製作 Windows 安裝檔

### 1. 使用 PyInstaller 打包可執行檔

```powershell
pip install pyinstaller

# （選用）重新由原創 SVG 產生 PNG / ICO 圖示與範例備份檔
python scripts/generate_assets.py
python scripts/generate_sample_backup.py

# 依 CourseShelf.spec 打包
pyinstaller CourseShelf.spec --noconfirm --clean
```

產出執行檔位置：`dist\CourseShelf\CourseShelf.exe`。

### 2. 使用 Inno Setup 6 製作 Windows 安裝程式

1. 安裝 [Inno Setup 6](https://jrsoftware.org/isinfo.php)（6.5 以上），並確認它的 `Languages` 資料夾裡有 `ChineseTraditional.isl` 與 `ChineseSimplified.isl`；沒有的話，可以從 [Inno Setup 官方儲存庫](https://github.com/jrsoftware/issrc/tree/main/Files/Languages) 取得。
2. 先完成上方 PyInstaller 打包步驟，確認 `dist\CourseShelf\CourseShelf.exe` 已產生。
3. 在終端機執行：
   ```powershell
   & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.2.0 installer\CourseShelf.iss
   ```
4. 編譯完成後將於 `dist\` 產出 `CourseShelf-Setup-1.2.0.exe`。

### 3. GitHub Actions 自動建置發佈

本專案已設定 [`.github/workflows/release.yml`](.github/workflows/release.yml)。只要推送 `v*` 格式的版本標籤（例如 `v1.2.0`）：

```bash
git tag v1.2.0
git push origin v1.2.0
```

GitHub Actions 便會自動在 Windows 環境跑完測試、打包 Windows 安裝檔（`CourseShelf-Setup-1.2.0.exe`），並上傳至對應的 GitHub Release。

---

## 資料存放位置與備份說明

軟體使用 `platformdirs` 取得 Windows 標準的使用者資料目錄（亦可於軟體內「設定」對話框直接查看路徑並點選「開啟資料夾」）：

- **Windows**：`%APPDATA%\CourseShelf`（即 `C:\Users\<使用者名稱>\AppData\Roaming\CourseShelf`）

資料夾內容結構：
- `courses.db`：SQLite 資料庫（內含結構版本號與自動無損遷移機制）
- `images/`：縮放最佳化後的課程封面圖片與 `images/thumbs/` 480px 縮圖快取
- `settings.json`：主題配色、檢視模式與視窗位置大小設定
- `courseshelf.log`：執行期錯誤紀錄檔

**隱私權**：程式沒有自己的伺服器，也不追蹤使用情形。登入 Google 後會用到哪些資料，請見[隱私權政策](https://a097437.github.io/CourseShelf/privacy.html)。

**備份建議**：換電腦或重灌系統前，只需在軟體內點選「備份 ▾ → 匯出備份...」產生 `.zip` 檔，再到新電腦透過「匯入備份...」載入即可完整還原所有課程、價格、雲端密碼、標籤、筆記與封面圖片。

---

## 執行測試與如何貢獻

```powershell
pip install pytest
pytest
```

歡迎社群貢獻！所有介面字串皆集中於 [`courseshelf/i18n.py`](courseshelf/i18n.py)，詳情請參閱 [貢獻指南（CONTRIBUTING.md）](CONTRIBUTING.md)。

---

## 授權條款

- 本專案原始碼採用 [MIT License](LICENSE) 授權釋出。
- 第三方相依套件（PySide6 LGPL-3.0、FluentQt、Pillow、platformdirs）授權資訊請見 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
