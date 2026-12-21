# AGENTS.md — 給 AI 程式助理（Codex、Claude Code 等）的專案說明與交接紀錄

這份文件讓不同的 AI 助理輪流接手這個專案時，不必重新摸索。**接手時先讀完本檔，收尾時更新最下方的「交接紀錄」。**

## 與使用者溝通

- **一律用繁體中文（台灣用語）**，包括工作途中的進度說明。使用者看不懂英文。
- 程式碼、指令、檔名維持原樣；技術名詞可以附原文，但要有中文說明。
- 推送、合併 PR、推送版本標籤（會觸發正式發布）之前，先取得使用者同意。

## 專案概要

課程收藏簿（CourseShelf）：管理線上課程收藏的 Windows 10/11 原生桌面程式。

- Python 3.11～3.13（本機開發用 3.13，GitHub Actions 打包用 3.12），PySide6 6.9.3（Qt Widgets），FluentQt 1.13.5，SQLite，Pillow。
- 介面正在改用 FluentQt 元件（分支 `feat/fluentqt-migration`，進度見交接紀錄）。
- 進入點：`python -m courseshelf`（`courseshelf/__main__.py`）。
- 目前版本：見 `courseshelf/__init__.py` 的 `__version__`。版本號同時寫在 `pyproject.toml` 與 `installer/CourseShelf.iss`，三處要一起改。

### 主要模組

| 位置 | 內容 |
| :--- | :--- |
| `courseshelf/i18n.py` | **所有介面文字**。`Strings` 的預設值是繁體中文，`ENGLISH` 字典是英文；`set_language()` 在啟動時切換 |
| `courseshelf/db.py` | SQLite 存取與遷移（`MIGRATIONS` 清單） |
| `courseshelf/models.py` | 資料類別與列舉（下載狀態、擁有狀態、字幕類型…） |
| `courseshelf/backup.py` | `.zip` 備份匯出／匯入（格式 v3，需能讀 v1、v2） |
| `courseshelf/dup_checker.py` | 買前批次查重 |
| `courseshelf/folder_scan.py`、`naming.py`、`extractors.py`、`volumes.py` | 本機資料夾工具（掃描、改名、解壓、外接硬碟代號） |
| `courseshelf/rclone.py` | Rclone 上傳 |
| `courseshelf/url_parser.py`、`web_fetcher.py`、`image_ocr.py` | 網址辨識、網頁擷取、Windows 離線 OCR |
| `courseshelf/updater.py` | 檢查 GitHub 新版與下載安裝檔 |
| `courseshelf/settings_store.py` | `settings.json`（`AppSettings`） |
| `courseshelf/ui/` | 介面：`main_window.py`、`detail_drawer.py`、`sidebar.py`、`course_form_dialog.py` 等 |

## 必須遵守的規則

1. **禁止 WebView**：不可引入 QtWebEngine、QtWebView 或任何網頁元件，只用原生 Qt Widgets。
2. **介面文字一律放進 `courseshelf/i18n.py`**，中文與英文都要有：
   - 在 `Strings` 加欄位（中文預設值），並在 `ENGLISH` 加同名的英文。
   - 中英文的 `{參數}` 必須一致。`tests/test_v14_ui.py::test_every_string_has_english` 會檢查。
   - 全形標點也算介面文字：用 `S.fmt_paren`、`S.fmt_label_value`、`S.fmt_status_separator` 等格式字串。
   - 英文介面不可殘留中文，由 `tests/test_v14_language.py` 檢查。
3. **耗時工作放背景執行緒**（QThread 或 worker），不可卡住畫面；500 門以上課程要流暢。
4. **資料庫遷移要無損、可重複執行**：在 `MIGRATIONS` 尾端加新版本，不修改舊的遷移。
5. **備份完全向下相容**：舊版備份要能合併與還原。
6. **不可碰使用者的真實資料夾** `%APPDATA%\CourseShelf`。手動啟動程式測試時，用環境變數 `COURSESHELF_DATA_DIR` 指到暫存資料夾。
7. **不可覆寫使用者的系統剪貼簿**。測試若一定要用，先存起來、結束後還原；截圖腳本不可呼叫會寫入剪貼簿的功能。
8. 測試不可動到真正的資源回收筒（`folder_tools.move_to_trash` 要用 monkeypatch 替換），也不可呼叫真的 rclone（用 `tests/fake_rclone.py`）。

## FluentQt 與 PySide6 6.9 注意事項

- **版本綁定**：FluentQt 1.13.5 要求 `PySide6-Essentials==6.9.3`、`shiboken6==6.9.3`，只支援 Python 3.11～3.13。升級 FluentQt 時，`pyproject.toml` 與 `requirements.txt` 的版本要一起改。
- **介面技能**：FluentQt 相關工作以 `build-fluentqt-gui` 技能為準。`pyside6-fluent-ui` 是用樣式表（QSS）調出 Fluent 外觀，只當參考，不要用 QSS 覆蓋 FluentQt 元件。
- **計時器一律指定綁定物件**：寫成 `QTimer.singleShot(毫秒, self, 函式)`。PySide6 6.9 不會在物件刪除後自動取消排程，觸發時會出現 `RuntimeError`。
- **不要對 Qt 內部建立的選單呼叫 `QAction.menu()`**（例如選單列的「更多」按鈕）。PySide6 6.9 在暫時物件被回收時，會連帶刪掉真正的選單。
- **離屏模式的中文會變方框**：FluentQt 自帶的字型不含中文，桌面版靠 Windows 補字。測試與健檢截圖用的離屏模式沒有補字，判斷畫面時要用真正的 Windows 視窗。
- **打包**：`_fluentqt.pyd` 直接連結 Qt6Qml、Qt6Quick 等 DLL（FluentQt 選用的 QML 橋接功能，不是網頁元件，本程式不使用）。`CourseShelf.spec` 裡的執行期掛鉤 `packaging/pyi_rth_fluentqt_dlls.py` 和 `collect_data_files("fluentqt")` 缺一不可，少了任一項，打包後的程式都無法啟動。

## 測試

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

- 目前共 125 個測試，必須全部通過才能提交。
- GitHub Actions 是在**同一個行程**跑完整套測試；`tests/conftest.py` 的 `_destroy_leftover_windows` 會在每個測試後銷毀殘留視窗。拿掉它會讓整套測試累積數百個視窗，最後 Qt 直接中止。
- 少數功能只能在 Windows 上運作（Windows OCR、磁碟區序號、資源回收筒）。在 Linux 環境跑測試若遇到這類失敗，先確認是不是平台差異，再回報給使用者。

## 打包與發布

- 本機打包：`.\.venv\Scripts\python.exe -m PyInstaller CourseShelf.spec --noconfirm --clean`（輸出在 `dist/`，已被 `.gitignore` 排除）。
- 正式發布：推送 `v*` 標籤（例如 `v1.4.1`）會觸發 `.github/workflows/release.yml`：跑測試 → 打包 → Inno Setup 安裝檔 → 建立 GitHub Release。**已安裝的使用者會收到更新通知，推送標籤前一定要先問使用者。**
- 發布前：更新版本號（三處）與 `CHANGELOG.md`。

## Git 慣例

- 不直接在 `main` 上開發：開分支 → PR → 合併。
- 提交訊息用繁體中文，格式 `類型(範圍): 摘要`，例如 `feat(i18n): ...`、`fix(db): ...`。
- 不提交 `.venv/`、`build/`、`dist/`、資料庫或任何密碼與金鑰。
- Windows 上 `core.autocrlf=true`，工作目錄的檔案是 CRLF，屬於正常狀況。

## 交接紀錄

每次交接時**在最上面加一筆**：日期、交接者、完成了什麼、目前狀態、下一步或待決定的事。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 1）

- **已完成**：依 `build-fluentqt-gui` 技能做出三款完整視窗概念，說明見 [docs/design/fluentqt/README.md](docs/design/fluentqt/README.md)。
  - A 封面書架、B 保存流程看板、C 目錄帳本，淺色與深色各一張，都用 `concepts/fixture.py` 的同一批 501 門示範資料，在 Windows 原生視窗繪製後截圖。
  - **使用者已選定 A「封面書架」**（未說明理由，紀錄中照實註明）。`design-brief.json` 已填入 `approval` 與 `implementation_spec`，通過 `validate_design_brief.py` 正式階段檢查（PASS）。
  - README 另列出現有 Qt 元件可換成的 FluentQt 元件，以及可新增的功能。
- **目前狀態**：分支 `feat/fluentqt-migration`。階段 1 的檔案（`docs/design/` 與本檔）尚未提交，程式介面還沒改。
- **FluentQt 實測發現**：`ScrollView` 會替內容與檢視區填上視窗底色，卡片之間會多一層灰底，要在顯示後關掉 `autoFillBackground`（見 `concept_cover_shelf.py` 的 `_ShelfHost`）。水平 `Stepper` 每步約需 140 像素，340 像素寬的面板放不下五步。
- **下一步**：階段 2。啟動時初始化 FluentQt、主題接上現有設定並加入高對比、處理一般 Qt 元件的配色。實作要對照 `implementation_spec`；`locked_decisions` 若要更動，先問使用者。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 0）

- **已完成**：使用者同意把介面全部換成 FluentQt，分 0～5 階段進行。
  - 安裝 Python 3.13.17 並用它重建 `.venv`。舊的 3.15 環境改名為 `.venv-py315` 保留，已加入 `.gitignore`。
  - 相依套件改為 FluentQt 1.13.5 與 PySide6-Essentials 6.9.3，`requirements.txt`、`pyproject.toml`、README、CONTRIBUTING 與第三方授權已同步更新。
  - 修正 PySide6 6.9 下的兩個問題：所有 `QTimer.singleShot` 改為指定綁定物件；英文介面測試不再呼叫 `act.menu()`（拿掉前後收集到的介面文字完全相同）。
  - 打包設定加入 FluentQt 需要的掛鉤與資料檔。最小測試程式打包後能載入 FluentQt 並切換深淺色，課程收藏簿本身打包後也能正常啟動。
- **目前狀態**：分支 `feat/fluentqt-migration`。125 個測試在新環境（3.13／6.9.3）和舊環境（3.15／6.12.1）都通過。程式介面還沒用到 FluentQt，版本仍為 v1.5.1，尚未推送。
- **已知問題**：FluentQt 只替自己的元件換色，一般 Qt 視窗的背景仍跟 Windows 系統色，淺色主題會出現深色背景。階段 2 要處理。
- **下一步**：階段 1。依 `build-fluentqt-gui` 技能的 art-direction 規定，用同一批 501 門示範課程做三款完整視窗概念圖，交給使用者選一款。選定後才進入階段 2：啟動時初始化 FluentQt、主題接上現有設定並加入高對比、一般 Qt 元件的配色。

### 2026-12-22 · Claude Code → Codex（PR #4 健檢工具合併）

- **已完成**：檢查並合併 PR #4（介面設計技能與健檢腳本）。腳本只使用暫存資料與合成課程，不碰使用者資料、剪貼簿或網路。在 v1.5.1 上重跑「繁中淺色 100%」與「英文深色 150%」兩組健檢，搜尋框與排序重疊、側欄溢出、被壓縮的按鈕都是 0，主要按鈕與淡色文字對比都在 4.5 以上。
- **目前狀態**：`main` 為 v1.5.1，125 個測試。[健檢報告](docs/ui-audit-2026-12-22.md)開頭已註明第 1 至 3 項在 v1.5.0 修正，正文保留 v1.4.0 當時的紀錄，**不要依報告正文再改程式**。
- **尚未驗證**：實體桌面的 150% 縮放表單底部按鈕、跨螢幕縮放、系統高對比、螢幕閱讀器、真實封面大量捲動，以及從 v1.4.0 自動升級。
- **下一步**：沒有進行中的工作，等使用者提出新需求。

### 2026-12-22 · Codex → Claude Code（v1.5.1 發布修正）

- **已完成**：PR #5 已合併。`v1.5.0` 的 [Windows 建置](https://github.com/a097437/CourseShelf/actions/runs/50889789556) 在 3 項版面測試失敗後停止，未發布。雲端桌面將 1650 像素的視窗限制在 1028 像素。現於 `tests/conftest.py` 預設啟用離屏模式，保留所有測試和斷言。
- **目前狀態**：`codex/fluent-ci-offscreen` 沿用 PR #5 的介面，版本更新為 v1.5.1。原標籤保留，不重新推送。PR #4 的工具仍獨立處理。
- **驗證方式**：先在分支執行 Windows 工作流程，再以 [v1.5.1 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v1.5.1) 確認正式安裝檔。尚未執行實機覆蓋安裝或跨螢幕測試。

### 2026-12-22 · Codex → Claude Code（v1.5.0 發布準備）

- **已完成**：使用者已同意合併 Fluent 介面 PR #5 與正式發布。同步程式、套件、安裝檔的版本號及更新紀錄，並在 Windows 桌面以獨立暫存資料開啟含 6 門示範課程的新版視窗。
- **目前狀態**：`codex/fluent-ui` 的 v1.5.0 在 Windows 通過全部 125 項測試。健檢工具 PR #4 獨立處理。
- **發布與驗證**：合併後從對應的 `main` 提交推送 `v1.5.0`，以 [GitHub 發布紀錄](https://github.com/a097437/CourseShelf/releases/tag/v1.5.0) 確認安裝檔。尚未在使用者環境執行安裝或從 v1.4.0 自動升級。

### 2026-12-22 · Codex → Claude Code（Fluent 介面）

- **已完成**：修正搜尋與排序重疊、英文按鈕與側欄截字、低對比及高縮放視窗尺寸。沿用原生 Qt Widgets，更新導覽、工具列、卡片與清單、課程詳細面板、表單及設定。預覽見[淺色](docs/screenshots/fluent-light.png)、[深色](docs/screenshots/fluent-dark.png)、[英文窄視窗](docs/screenshots/fluent-narrow-en.png)。
- **目前狀態**：從 `main` 的 `3445523` 開出 `codex/fluent-ui`，與健檢工具 PR #4 分開。Windows 125 項測試全部通過。四組離屏健檢以 501 門模擬課程驗證中英文、深淺色及 100% 至 150% 縮放，另測 200% 初始視窗尺寸。以專案圖示建立 501 個測試檔，卡片與清單捲動均完成，無縮圖載入失敗。
- **尚未驗證**：實機跨螢幕縮放、系統高對比、螢幕閱讀器及不同大小的真實課程封面。版本維持 v1.4.0，待使用者審閱。

### 2026-12-22 · Codex → Claude Code

- **已完成**：在本機 Codex 安裝並檢查三個第三方技能 `pyside6-fluent-ui`、`py-side6-gui-design`、`ui-ux-pro-max`。新增[專案介面技能](.agents/skills/courseshelf-ui-design/SKILL.md)與可獨立執行的離屏健檢腳本，腳本不依賴第三方技能。
- **目前狀態**：分支 `codex/courseshelf-ui-audit` 從 `3445523` 建立。以 501 門合成課程檢查中英文、深淺色和三種縮放，詳見[介面健檢報告](docs/ui-audit-2026-12-22.md)。Windows 完整測試 118 項通過，程式介面及版本均未變更。
- **待處理**：~~先修正窄視窗搜尋框與排序區重疊，再處理英文側欄提示裁切和文字對比。~~ 這三項已在 v1.5.0 的 PR #5 修正（見報告開頭的重測數據）。尚未在實體桌面驗證 150% 縮放下的表單底部按鈕、跨螢幕操作、螢幕閱讀器與大量真實縮圖捲動。

### 2026-12-22 · Claude Code → Codex

- **已完成**：v1.4.0 全部六個階段，已合併到 `main`（PR #1、#2），並已正式發布 [v1.4.0](https://github.com/a097437/CourseShelf/releases/tag/v1.4.0)。
  1. 資料層：結構第 3 版、處理管線狀態、多組雲端資源、目錄樹快照、備份 v3。
  2. 介面骨架：右側詳細面板、左側三區段導覽、批次操作列、卡片重排。
  3. 本機資料夾工具：背景掃描、目錄樹、外接硬碟換代號自動找回、範本改名、一鍵解壓。
  4. Rclone 雲端上傳：指令產生、背景佇列、進度與日誌。
  5. 買前批次查重、願望清單轉為已購買、完整性與購買管道篩選。
  6. 英文介面與語言設定（重新啟動後套用）、介面文字全部集中到 `i18n.py`。
- **目前狀態**：`main` 乾淨，118 個測試全部通過；雲端打包與本機 PyInstaller 打包都成功，打包出的程式中英文都能啟動。
- **尚未驗證**：
  - 實際執行安裝檔、從 v1.3 自動更新到 v1.4 的流程。
  - 真正的 rclone 上傳（開發機沒裝 rclone，只用假的 rclone 測過）。
- **下一步**：沒有進行中的工作，等使用者提出新需求。
