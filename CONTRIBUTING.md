# 貢獻指南（Contributing Guide）

感謝你對「課程收藏簿（CourseShelf）」的關注！無論是回報錯誤、提出功能建議、改善文件或提交程式碼，都非常歡迎。

## 開發環境建置

1. 準備 **Python 3.11～3.13**（介面元件庫 FluentQt 目前不支援 3.14 以上）。
2. 複製專案並建立虛擬環境：
   ```bash
   git clone https://github.com/a097437/CourseShelf.git
   cd CourseShelf
   python -m venv .venv
   ```
3. 啟動虛擬環境並安裝執行期與測試相依套件：
   - Windows (PowerShell)：
     ```powershell
     .\.venv\Scripts\Activate.ps1
     pip install -r requirements.txt pytest pyinstaller
     ```
   - macOS / Linux：
     ```bash
     source .venv/bin/activate
     pip install -r requirements.txt pytest pyinstaller
     ```
4. 啟動應用程式：
   ```bash
   python -m courseshelf
   ```

## 專案架構說明

- `courseshelf/i18n.py`：**所有介面文字集中於此檔**（繁體中文・台灣用語，另有英文 `ENGLISH` 與簡體中文 `SIMPLIFIED`，三種都要填）。新增任何按鈕、訊息或提示時，請務必將字串定義在此檔案中，不要在介面模組裡直接寫死文字，方便未來翻譯成多國語言。
- `courseshelf/db.py`：SQLite 資料庫存取與遷移邏輯。若需新增資料表或欄位，請在 `MIGRATIONS` 清單尾端遞增版本號並加入新的遷移函式，切勿直接修改既有版本的舊遷移以確保舊版使用者可平滑升級。
- `courseshelf/url_parser.py`：網址標準化、安全 `https://` 檢查與站別／講師推測邏輯。
- `courseshelf/image_store.py`：Pillow 圖片縮放（最大 1600px）、480px 縮圖快取與無圖片色塊雜湊。
- `courseshelf/backup.py`：`.zip` 備份匯出與匯入（合併／全部取代）。
- `courseshelf/ui/`：PySide6 與 FluentQt 原生介面元件；共用的建立函式在 `fluent.py`，工作視窗用 `work_dialog.py`，確認與提示用 `messages.py`（介面不可用網頁製作，也不可引入 QtWebEngine；只有「找課程」用 Windows 內建的瀏覽器顯示外面的網站）。

## 提交 Pull Request 前的檢查清單

1. 執行完整自動化測試並確認全部通過：
   ```bash
   pytest
   ```
2. 若新增了功能或修正了錯誤，請在 `tests/` 補上對應的測試案例。
3. 實際執行 `python -m courseshelf`，確認淺色、深色與高對比模式下排版與文字對比皆正常，且錯誤都能寫入日誌並以對話框友善提示。
4. 在 `CHANGELOG.md` 記錄你的變更摘要。
