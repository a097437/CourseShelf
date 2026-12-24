# AGENTS.md — 給 AI 程式助理（Codex、Claude Code 等）的專案說明與交接紀錄

這份文件讓不同的 AI 助理輪流接手這個專案時，不必重新摸索。**接手時先讀完本檔，收尾時更新最下方的「交接紀錄」。**

## 與使用者溝通

- **一律用繁體中文（台灣用語）**，包括工作途中的進度說明。使用者看不懂英文。
- 程式碼、指令、檔名維持原樣；技術名詞可以附原文，但要有中文說明。
- 推送、合併 PR、推送版本標籤（會觸發正式發布）之前，先取得使用者同意。

## 專案概要

課程收藏簿（CourseShelf）：管理線上課程收藏的 Windows 10/11 原生桌面程式。

- Python 3.11～3.13（本機開發用 3.13，GitHub Actions 打包用 3.12），PySide6 6.9.3（Qt Widgets），FluentQt 1.13.5，SQLite，Pillow。
- 介面從 v1.6.0 起全部使用 FluentQt 元件，經過見交接紀錄。
- 進入點：`python -m courseshelf`（`courseshelf/__main__.py`）。
- 目前版本：見 `courseshelf/__init__.py` 的 `__version__`。版本號同時寫在 `pyproject.toml` 與 `installer/CourseShelf.iss`，三處要一起改。

### 主要模組

| 位置 | 內容 |
| :--- | :--- |
| `courseshelf/i18n.py` | **所有介面文字**。`Strings` 的預設值是繁體中文，`ENGLISH` 字典是英文，`SIMPLIFIED` 字典是簡體中文；`set_language()` 在啟動時切換 |
| `courseshelf/db.py` | SQLite 存取與遷移（`MIGRATIONS` 清單） |
| `courseshelf/models.py` | 資料類別與列舉（下載狀態、擁有狀態、字幕類型…） |
| `courseshelf/backup.py` | `.zip` 備份匯出／匯入（格式 v5，需能讀 v1～v4） |
| `courseshelf/hanzi.py` | 繁簡互通的比對：`fold` 用在程式內比對，`glob_pattern` 用在 SQLite 搜尋。只比字形，不處理用詞差異（軟體／软件） |
| `courseshelf/dup_checker.py` | 買前批次查重，以及全庫兩兩比對名稱（`similar_pairs`） |
| `courseshelf/health_check.py`、`ui/health_dialog.py` | 資料庫健檢：遺失的資料夾、重複課程、孤兒圖片。前者只做檢查與清理，不碰資料庫與介面 |
| `courseshelf/cover_colors.py` | 封面顏色：擷取主要色、常用色名稱與相近顏色的比對 |
| `courseshelf/library_stats.py`、`ui/stats_dialog.py` | 資料庫統計：前者只計算數字，後者是視窗與橫條圖 `BarChart` |
| `courseshelf/ui/library_actions.py` | `MainWindow` 的一部分（mixin）：排序、資料夾、評分、回收桶、統計與重新載入 |
| `courseshelf/ui/filter_picker.py`、`ui/star_rating.py`、`ui/course_drag.py`、`ui/background.py` | 可複選的篩選與自訂顏色、評分星星、拖曳課程、背景工作的共用基底 |
| `courseshelf/ui/course_list.py`、`ui/board_view.py`、`ui/board_actions.py` | 卡片、清單與看板共用的清單元件；流程看板的五欄；`MainWindow` 的一部分（mixin）：看板的切換、選取同步、移動與復原 |
| `courseshelf/ui/editable_title.py`、`ui/stats_summary.py` | 點一下就能改名稱的標題、側欄的統計摘要 |
| `courseshelf/ui/title_bar.py` | 主視窗頂部：置中的搜尋框、右上角的圓形按鈕，以及把視窗按鈕畫成圓形的 `RoundCaptionButtons` |
| `courseshelf/search_sites.py` | 「找課程」的搜尋網站、中文關鍵字對照韓文與日文、翻譯網址的換算；只處理文字，不連網 |
| `courseshelf/ui/browser_view.py`、`ui/browser_actions.py` | 前者是「找課程」的搜尋頁、網址列與網頁，後者是 `MainWindow` 的一部分（mixin）：切換畫面、加入收藏 |
| `courseshelf/ui/webview2.py`、`ui/com.py` | 前者用 `ctypes` 呼叫 Windows 內建的瀏覽器（WebView2），後者是呼叫 COM 的共用做法，玻璃底板也用 |
| `courseshelf/help_topics.py`、`ui/help_dialog.py` | 前者是使用說明的主題與搜尋（只處理文字），後者是使用說明視窗 |
| `courseshelf/ui/tour.py`、`ui/guide_actions.py` | 前者是圈出位置的框與說明小卡，後者是 `MainWindow` 的一部分（mixin）：打開說明、新手導覽與「帶我去」的位置 |
| `courseshelf/ui/window_corners.py`、`ui/glass_plate.py` | 主視窗的大圓角：前者擦掉四角、畫細邊框、讓圓弧邊緣仍可拖曳改變大小；後者是玻璃材質用的圓角底板 |
| `courseshelf/ui/motion.py`、`ui/ghost.py` | **所有過場動畫**：前者是時間、淡入淡出、平順捲動與各種元件共用的做法；後者是關閉或縮小視窗後留在螢幕上、漸漸消失的那張圖 |
| `courseshelf/syllabus.py` | 從網頁原始碼擷取課程介紹與章節大綱（純文字） |
| `courseshelf/fastcampus.py` | Fast Campus 課程頁的資料解析：只處理下載好的網頁，讀不懂時回傳 None，由一般的辨識方式接手 |
| `courseshelf/folder_scan.py`、`naming.py`、`extractors.py`、`volumes.py` | 本機資料夾工具（掃描、改名、解壓、外接硬碟代號） |
| `courseshelf/rclone.py` | Rclone 上傳 |
| `courseshelf/autostart.py` | 開機時自動啟動：讀寫 Windows 目前使用者的啟動清單。狀態只看 Windows 的記錄，不存進 `settings.json` |
| `courseshelf/gdrive.py` | Google 雲端硬碟：瀏覽器登入、加密保存憑證、列資料夾、可續傳的上傳（只用標準函式庫，不碰介面） |
| `courseshelf/ui/cloud_drive.py`、`ui/cloud_actions.py` | 前者是登入狀態與背景連線 `DriveController`，後者是 `MainWindow` 的一部分（mixin）：左側欄的雲端資料夾、拖曳上傳與選單 |
| `courseshelf/url_parser.py`、`web_fetcher.py`、`image_ocr.py` | 網址辨識、網頁擷取、Windows 離線 OCR |
| `courseshelf/updater.py` | 檢查 GitHub 新版與下載安裝檔 |
| `courseshelf/settings_store.py` | `settings.json`（`AppSettings`） |
| `courseshelf/ui/theme.py` | **所有介面配色**：FluentQt 色票加上使用者選的主題色系（`ColorFamily`），換算成 `ThemeColors`，再套到調色盤、樣式表與自繪卡片 |
| `courseshelf/ui/fluent.py` | **建立 FluentQt 元件的共用函式**：文字、按鈕、選單、膠囊、提示列；換主題時用 `tint_icons` 重新上色 |
| `courseshelf/ui/work_dialog.py` | 各工作視窗的共用外框 `WorkDialog`：原生標題列、內容區 `body`、底部按鈕列 |
| `courseshelf/ui/messages.py` | 確認、提示與輸入一行文字的小視窗：`confirm`、`inform`、`choose`、`ask_text` |
| `courseshelf/ui/icons.py` | 圖示：`ICONS` 把用途對應到 FluentQt 內附的 Fluent UI System Icons |
| `courseshelf/ui/steps.py` | 五段保存刻度（下載、解壓、上傳、歸檔、雙備份）的計算與繪製，卡片與詳細面板共用 |
| `courseshelf/ui/` | 介面：`main_window.py`、`detail_drawer.py`、`sidebar.py`、`course_form_dialog.py` 等 |

## 必須遵守的規則

1. **介面只用原生 Qt Widgets**：不可引入 QtWebEngine 或 QtWebView，也不可用網頁做介面。唯一的例外是「找課程」，用 Windows 內建的 WebView2 顯示外面的網站（使用者在 2026-12-23 決定），不可用在其他地方。
2. **介面文字一律放進 `courseshelf/i18n.py`**，繁體中文、簡體中文與英文都要有：
   - 在 `Strings` 加欄位（中文預設值），並在 `ENGLISH` 加同名的英文、在 `SIMPLIFIED` 加同名的簡體中文（順序和 `Strings` 相同）。
   - 簡體中文要用大陸說法（軟體→软件、資料夾→文件夹、雲端→云盘、復原→撤销），引號用“”，不可只換字形。`tests/test_simplified_chinese.py` 會檢查用詞與殘留的繁體字。
   - 中英文的 `{參數}` 必須一致。`tests/test_v14_ui.py::test_every_string_has_english` 會檢查。
   - 全形標點也算介面文字：用 `S.fmt_paren`、`S.fmt_label_value`、`S.fmt_status_separator` 等格式字串。
   - 英文介面不可殘留中文，由 `tests/test_v14_language.py` 檢查。
3. **耗時工作放背景執行緒**（QThread 或 worker），不可卡住畫面；500 門以上課程要流暢。
4. **資料庫遷移要無損、可重複執行**：在 `MIGRATIONS` 尾端加新版本，不修改舊的遷移。
5. **備份完全向下相容**：舊版備份要能合併與還原。
6. **不可碰使用者的真實資料夾** `%APPDATA%\CourseShelf`。手動啟動程式測試時，用環境變數 `COURSESHELF_DATA_DIR` 指到暫存資料夾。
7. **不可覆寫使用者的系統剪貼簿**。測試若一定要用，先存起來、結束後還原；截圖腳本不可呼叫會寫入剪貼簿的功能。
8. 測試不可動到真正的資源回收筒（`folder_tools.move_to_trash` 要用 monkeypatch 替換），也不可呼叫真的 rclone（用 `tests/fake_rclone.py`）。也不可寫入真正的開機啟動清單與 Windows 的「透明效果」，`conftest.py` 會自動換成測試專用的位置。也不可打開真正的網站，「找課程」的瀏覽器會自動換成 `tests/fake_browser.py`。

9. **刪除課程一律走回收桶**（`MainWindow.move_to_trash`）。`db.delete_course` 是永久刪除，只給 `delete_forever` 使用，它會先詢問並備份。
   - 新增查詢課程的 SQL 時，要排除 `deleted_at` 不是空白的課程；只有孤兒圖片檢查與備份需要包含回收桶。
10. **「我的資料夾」只是程式裡的分類**，和本機資料夾（`folder_path`）無關，不可因此移動或刪除使用者的檔案。
11. **Google 登入代碼不可提交**：`courseshelf/assets/google_client.json` 已列入 `.gitignore`，正式版由發布流程從 GitHub 的加密設定 `GOOGLE_CLIENT_JSON` 寫入。申請步驟見 [docs/google-login-setup.md](docs/google-login-setup.md)。測試一律用 `tests/fake_google.py`，不可連到真正的 Google。
12. **隱私權政策要和程式一致**：存取、保存或使用 Google 資料的方式有改變時，`site/` 裡三種語言的政策都要改，並先在程式裡告知使用者、取得同意（政策裡這樣承諾）。

## FluentQt 與 PySide6 6.9 注意事項

- **版本綁定**：FluentQt 1.13.5 要求 `PySide6-Essentials==6.9.3`、`shiboken6==6.9.3`，只支援 Python 3.11～3.13。升級 FluentQt 時，`pyproject.toml` 與 `requirements.txt` 的版本要一起改。
- **介面技能**：FluentQt 相關工作以 `build-fluentqt-gui` 技能為準。`pyside6-fluent-ui` 是用樣式表（QSS）調出 Fluent 外觀，只當參考，不要用 QSS 覆蓋 FluentQt 元件。
- **顏色一律讀 `ThemeColors`**：狀態膠囊用 `Tone`，不要在元件裡寫死色碼。新增或調整色系改 `theme.py` 的 `_FAMILIES`，`tests/test_theme.py` 會檢查每個色系的文字對比。
- **樣式表只管一般 Qt 元件**：選擇器寫成 `.QPushButton`（前面有點），才不會連繼承自它的 FluentQt 元件一起改掉；程式自己的子類別要另外列名。把一般 Qt 元件換成 FluentQt 元件後，用不到的樣式要一起刪掉。
- **不使用 `QMessageBox`、`QInputDialog`**：一律用 `ui/messages.py`，按鈕寫具體動作（「刪除」「取消」），不寫「是／否」。會損失資料的動作不可設 `safe=True`，焦點才會停在取消。
- **`ContentDialog` 不可直接給上層視窗**：給了就會畫在那個視窗裡面，小視窗會切到內容，外層關掉或沒顯示時 `exec()` 不會結束。`MessageDialog` 固定用獨立視窗，再設定擁有者並置中。
- **等寬與大量文字用 `MonoText`**（`QPlainTextEdit`）：指令、日誌、目錄樹、查重清單。FluentQt 的 `TextEdit` 載入兩萬行要一秒以上，這是刻意的例外。
- **Markdown 用 `MarkdownText`**（FluentQt 的 `MarkdownView`）：更新視窗的更新內容。巢狀清單會攤平成同一層；`findChild(fluent.ScrollView)` 找不到它裡面的捲動區，要用 `QAbstractScrollArea`。
- **勾選清單用 `Grid`**（`DataGrid`）：FluentQt 的 `ListView` 不會畫勾選框。`TreeView` 自帶的表頭套不到樣式表，要換成一般 `QHeaderView`。
- **`SettingCard` 的說明會換行**：高度預設固定成單行，要把卡片的尺寸政策改成依寬度決定高度（見 `SettingsDialog._card`）。
- **換主題時不會自己更新的顏色**：`Label` 的 `Default` 角色只在建立時取色，文字一律用 `fluent.label()` 建立（會指定 `Primary` 或 `Secondary`）；`SettingCard` 的圖示由 `tint_icons` 重新上色。
- **新增設定項目**：放進 `SettingsDialog` 五個分類的其中一頁（一般、外觀、課程資料夾、雲端上傳、關於與更新），並更新 `tests/test_settings_pages.py`；預設大小下每頁都不需要捲動。
- **分類頁共用 `CategoryPages`**（`ui/category_pages.py`）：設定與編輯課程視窗都用它，左邊是 `nav`、右邊一次一頁。
  - 編輯課程有四頁（基本資料、檔案與備份、購買與狀態、筆記與大綱），新增欄位要放進其中一頁；預設大小下空白表單不需要捲動，提示文字三種語言都要放得下（`tests/test_course_form.py` 會檢查）。
  - 內容很短的欄位用 `form_widgets.half` 佔左半邊，右緣才會對齊。
  - `CourseFormDialog.reject` 會先問要不要放棄修改；測試裡要直接關閉改過的視窗，用 `done(0)`，否則會停在詢問視窗。
- **不要對 FluentQt 內部子元件呼叫 `metaObject()`**：會隨機當掉，只用 `findChildren`。
- **`PropertyPanel` 會受樣式表影響**：只要程式設了任何樣式表，它就會畫上視窗底色，蓋住後面的卡片。目前沒有用到。
- **主視窗是 FluentQt 的 `Window`，不是 `QMainWindow`**：沒有選單列，全部功能收在頂部的「更多」選單。新增動作時要放進其中一個子選單，快捷鍵才會自動掛到視窗上（`tests/test_fluent_main_window.py` 會檢查）。`statusBar()` 回傳自製的 `StatusStrip`。
- **頂部沒有自己的底色**：頂部、導覽與課程區共用視窗底色，只有詳細面板是 `Surface`，不要在課程區再加底色或外框。
- **頂部的圓形按鈕**：對整個資料庫做事的功能放頂部（`MainWindow.title_buttons`，由左往右收起，最後一個一定是「更多」），對課程清單做事的放 `CommandRow`。拆出來的功能在「更多」裡也要保留。
- **視窗按鈕只換畫面**：FluentQt 會把縮小、放大、關閉的位置與大小改回原樣，所以用事件篩選器重畫，不要改它們的尺寸。放大按鈕的滑鼠狀態要讀 `interactionState()`。
- **頂部的間距**：圓形按鈕離視窗上緣、右緣與下方內容都是 `EDGE`（24，照使用者參考圖的比例），圓形之間是 `SPACE`（14）。
  - 右緣要和關閉按鈕對齊：有詳細面板時是面板，沒有時是「新增課程」，由 `_apply_pane_widths` 調整右邊距。
  - 導覽、課程與面板之間是 `GAP`（8），改大會讓 1280 像素寬的視窗少一欄卡片。
  - 視窗按鈕往內移是靠標題列的右邊距。最大化時，按鈕右邊的空隙由 `_CloseCorner` 補上，滑鼠推到螢幕角落才能關閉。
- **檢查滑鼠範圍要用真的開啟的視窗**：`WA_DontShowOnScreen` 的視窗，Windows 回報的大小會多 16 像素。用 `DwmSetWindowAttribute(hwnd, 13, 1)` 讓視窗隱形，就不會蓋住使用者的畫面，最大化也能測。
- **主視窗的大圓角**：Windows 內建的圓角固定 8 像素。`RoundCorners` 關掉系統外框與陰影（保留陰影時，角落會露出使用者的系統強調色），再把四角擦成透明。新增會移到最上層的元件時，要呼叫 `corners.stay_above()`。
- **玻璃的圓角底板**：系統的玻璃一律畫滿方形，`SetWindowRgn` 也裁不動，所以 `GlassPlate` 用 Windows.UI.Composition 畫一片圓角玻璃，放在主視窗正後方。不能畫在主視窗裡，會蓋住 Qt 的內容。
  - 底板靠主視窗的 `WM_WINDOWPOSCHANGED` 馬上跟上位置、大小與前後順序；切換虛擬桌面沒有訊息，另外聽 `EVENT_OBJECT_CLOAKED`。不要改用計時器或 `moveEvent`，拖曳時會慢半拍。
  - 「透明效果」關閉、省電模式或遠端桌面時，系統的玻璃是一片不透明的灰色，所以 `ThemeManager` 直接套用實色與大圓角，使用者選的材質仍會記著。能不能用玻璃只在 `_available_material` 判斷；Windows 的設定改變或切回視窗時，由 `recheck_material` 換回來。
  - 設定的「Windows 透明效果」開關（`switch_transparency`）會改到使用者的 Windows 設定，影響所有視窗，所以只能由使用者按下，不可在選玻璃時自動打開。開關的狀態只看 Windows 的記錄，不存進 `settings.json`。
  - 只有底板建立失敗時，`RoundCorners` 才會退回系統的玻璃與小圓角。
  - 用大圓角時（玻璃與實色都是），系統的玻璃要一直關著，否則圓角外側會露出方形底色。FluentQt 在第一次顯示與螢幕縮放改變後，會用計時器再打開它；從玻璃換成實色時，也要過一下才關掉。所以 `hide_system_glass` 在 Windows 重算外框時（`SWP_FRAMECHANGED`）會再關一次。
  - 底板的顏色 `_PLATE_TINT` 不可調得更透明，否則文字對比不夠（`PLATE_OVER` 是實測值）。
  - 改動後要設 `QT_QPA_PLATFORM=windows` 跑 `tests/test_window_corners.py`，離屏模式不會建立真正的底板。
- **窄視窗的詳細面板**：小於 1100 像素時移進 `DrawerView`。它的 `isOpen()` 要等動畫結束才會變，判斷開關要用 `is_drawer_visible()`。
- **PySide6 綁定的缺口**：`ListView`、`DataGrid` 的 `setSelectionMode` 會出現 `NameError`，要寫成 `QAbstractItemView.setSelectionMode(清單, 模式)`；`FluentMenu.addMenu("文字")` 會得到一般 `QMenu`，子選單一律用 `fluent.submenu()`。
- **課程清單上方固定兩排**：`CommandRow` 是標題與指令，`ViewRow` 是篩選與檢視方式。新增篩選用 `FilterCombo`（可複選的用 `MultiFilter`）並加進 `filter_menu`，沒有選條件時不顯示，不要再把每個篩選都攤在畫面上。`FilterCombo` 是下拉按鈕，方法名稱沿用 `QComboBox`。
- **階段顏色在 `theme.py` 的 `_STAGES`**：進度條與欄名共用。原圖的黃與紅對色弱的人分不開，所以調整過；要改就用 `dataviz` 技能的 `validate_palette.js` 重新檢查相鄰兩色，而且顏色旁邊一定要有文字。
- **看板的卡片大小是百分比**（`board_scale`），和卡片檢視的 `card_size` 分開；拉桿共用同一個，由 `_sync_card_slider` 切換範圍。
- **改卡片、清單或看板的畫法後，要跑 `tests/test_card_layout.py`**：它用塞滿內容的課程，檢查各種大小、寬度與三種語言下，文字和圖示有沒有跑出卡片、重疊或被切掉。再設 `QT_QPA_PLATFORM=windows` 跑一次，才會用到真正的中文字寬。
- **拖動大小拉桿時要連續變化**：卡片寬度就是拉桿的數值，不可以為了填滿整排而撐大，也不可以在某個大小突然換版面；剩下的空間平均留在卡片之間（`tests` 的 `test_cards_follow_the_slider_smoothly` 會檢查）。
- **流程看板不另外保存資料**：分欄只看 `download_status`，目前選取的課程以 `course_view`（隱藏時也一樣）為準，看板只是跟著標示。新增會影響卡片外觀的狀態時，`course_delegate` 與 `board_delegate` 都要更新。
- **不使用 FluentQt 的 `CommandBar`**：它會留下重複的隱藏按鈕與英文名稱，改用自製的 `CommandRow`。
- **FluentQt 自帶英文文字**（視窗按鈕、清除搜尋、關閉提示等）：新增元件時要把提示與朗讀名稱換成 `S` 裡的文字，測試會檢查。
- **快速檢視的名稱用 `sidebar.quick_name()` 取得**：使用者可以自己改名（存在 `settings.json` 的 `view_names`），不要直接讀 `S.nav_*` 當標題。
- **`ViewRow.add_optional`**：寬度不夠時先隱藏的元件（卡片大小拉桿）；同樣的功能要在「更多 → 檢視」選單裡也有。
- **側欄統計用 `db.quick_stats()`**：每次重新整理都會執行，只用 SQL 加總；算法要和 `library_stats.collect_stats` 一致（測試會比對）。
- **`RatingControl` 以半顆星為單位**，未評分是 -1；一律用 `StarRating`，它只給整顆星，也能用鍵盤操作。
- **`InfoBar` 的說明圖示會畫成星號**（FluentQt 1.13.5），所以 `InfoStrip.set_informational` 把圖示隱藏。
- **Google 雲端硬碟**：
  - 沒有登入代碼時 `DriveController.available` 是 False，左側欄、選單與設定的相關項目都要隱藏。
  - 權限只能用 `drive.file`。改成更大的範圍要每年付費做安全性評估，所以列不出使用者整個雲端硬碟。
  - 登出只清掉這台電腦的憑證，**不可向 Google 撤銷授權**：撤銷後會看不到程式以前建立的資料夾。
  - 上傳只新增與更新，不刪除。課程資料夾用課程記錄的連結或 `MARK_SOURCE` 辨認，不能只看名稱，否則同名的不同課程會互相覆蓋。
  - 雲端資料夾裡有哪些課程，是用「個人雲端歸檔連結」與額外資源的網址比對，資料庫沒有另外的欄位。
- **圖表**：每張圖只用一個強調色，數值直接標在橫條末端；只有一項時列出數字，不畫圖。
- **背景工作的結果可能在視窗關閉後才回來**：在 `_stop_library` 取消並中斷連線，資料庫關閉後不可再讀寫。
- **`QListView.setMovement` 會關掉拖曳**：設成 `Static` 時，`dragEnabled` 與檢視區的 `acceptDrops` 都會變成 False，要在它後面重新打開（見 `_apply_list_view_mode`）。拖曳要用滑鼠事件測，只呼叫 `startDrag` 或 `dropEvent` 測不出來。
- **計時器一律指定綁定物件**：寫成 `QTimer.singleShot(毫秒, self, 函式)`。PySide6 6.9 不會在物件刪除後自動取消排程，觸發時會出現 `RuntimeError`。
- **不要對 Qt 內部建立的選單呼叫 `QAction.menu()`**（例如選單列的「更多」按鈕）。PySide6 6.9 在暫時物件被回收時，會連帶刪掉真正的選單。
- **簡體中文的字型**：正黑體的逗號與句號在字的正中間，所以簡體介面改用微軟雅黑（`fluent.apply_language_font`），網站的 `site/style.css` 也要把雅黑排在 `system-ui` 前面。FluentQt 載入主題時會把系統字型排進替代清單，一定要在建立 `ThemeManager` 之前呼叫。
- **離屏模式的中文會變方框**：FluentQt 自帶的字型不含中文，桌面版靠 Windows 補字。測試與健檢截圖用的離屏模式沒有補字，判斷畫面時要用真正的 Windows 視窗。
- **玻璃材質**：`ThemeColors.material` 是實際套用的材質，高對比、系統不支援或 Windows 沒有透明效果時一定是實色。主視窗底層由 `MainWindow.paintEvent` 疊上 `glass_window`，詳細面板用 `Surface` 再疊上 `glass_surface`；課程卡片與工作視窗維持實色。
  - 透明程度的上限（`_CLEAREST`）是實測出來的，保證最差的背景下文字仍有 4.5:1。要改就要重新量測，並更新 `tests/test_window_glass.py` 的實測值。
  - FluentQt 的 `ListView` 在半透明視窗上會把自己的範圍清成全透明，`NavList.paintEvent` 會把底色補回去。新增清單放在主視窗時也要這樣處理。
  - 標題列也會把自己擦成全透明，由 `TitleBarUnderlay` 補回底色，否則頂部會變成獨立的一條。
  - 用系統的玻璃時，Windows 會把沒在使用的視窗換成實色，所以開著自己的對話框時用 `set_window_lit` 維持玻璃。
  - 玻璃是 Windows 合成的，`grab()` 與離屏模式都看不到，要用真正的視窗檢查。
- **`ClearScroll`**：FluentQt 的捲動區每次換主題都會把底色加回來，要在 `onThemeUpdated` 再清一次。
- **圖示**：不要自己畫。在 `icons.py` 的 `ICONS` 加一筆「用途: Fluent 圖示名稱」，再用 `icon="用途"` 或 `make_icon` 取用。完整名稱在 FluentQt 內嵌的 `:/res/icons/FluentQtIcons.json`（約 2,860 種，只有線條款）。
- **畫到一半不可拋出錯誤**：`QPainter` 還沒結束就中斷，Qt 會直接中止整個程式；先檢查參數再開始畫。
- **無法改寫的英文**：`SelectorBar` 分頁的朗讀說明（Item 1 of 2）由 FluentQt 內部產生，沒有開放設定。`InfoBar` 的嚴重程度可以用 `setAccessibleDescription` 改寫。
- **安裝檔**：`installer/CourseShelf.iss` 的 `[InstallDelete]` 會在升級時先清掉 `{app}\_internal`，避免不同版本的 Qt 檔案混在一起。只能清這個資料夾，不可動到使用者資料。
  - 安裝語言有繁體中文、簡體中文與英文，文字放在 `[CustomMessages]`，三種都要有。選好的語言寫進 `{app}\install.ini`，程式只在還沒有 `settings.json` 時讀取（`settings_store.installed_language`）。
  - 捷徑名稱會跟著安裝語言變，改名時 `[InstallDelete]` 裡要刪的舊名稱也要一起改。
  - `scripts/check_installer.ps1` 會在 GitHub Actions 上實際安裝、換語言升級、啟動與解除安裝；不要在自己的電腦執行。
  - 解除安裝時會刪除「開機時自動啟動」的項目，名稱與位置要和 `autostart.py` 相同（測試會檢查）。
- **打包**：`_fluentqt.pyd` 直接連結 Qt6Qml、Qt6Quick 等 DLL（FluentQt 選用的 QML 橋接功能，不是網頁元件，本程式不使用）。`CourseShelf.spec` 裡的執行期掛鉤 `packaging/pyi_rth_fluentqt_dlls.py` 和 `collect_data_files("fluentqt")` 缺一不可，少了任一項，打包後的程式都無法啟動。

## 課程網站的辨識

- **新增一個網站**：寫一個像 `fastcampus.py` 的模組，只解析下載好的網頁，不連網、不碰介面。再接到三個地方：`url_parser.parse_course_url`（站名）、`web_fetcher.parse_html_metadata`（課名、價格、封面…）、`syllabus.extract_course_outline`（介紹與大綱）。
  - 一律用網址判斷是哪個網站，不要用網頁內容猜，才不會影響其他網站。
  - 測試的網頁自己編，不要放真實課程的文字或圖片，也不可連網。
- **Fast Campus**：
  - 資料在 `self.__next_f.push` 的內嵌程式碼裡，要先把所有片段直接接起來再解析（中間不可加換行）。長文字另外存成一列，長度以 UTF-8 位元組計算。
  - 網站沒有講師欄位，名字只能從固定寫法判斷。改規則時寧可留空白，也不要認錯人；`tests/test_fastcampus.py` 列出了認得與不認得的寫法。
  - 封面依序使用橫幅、卡片圖、分享圖（使用者選的是沒有課名的橫幅）；寬度不到 640 像素時會繼續找更大的。
  - 課程介紹的開頭兩行是「期限 · 時數 · 程度」與 # 標籤。使用者選擇放在這裡，不放進分類標籤，因為 47 門課就有 163 種，標籤清單會太長。
  - 網站有兩種頁面：`pageTemplate` 是 `AutoCourse` 的，畫面上的文字就是欄位內容；其他是手工排版，時數與程度的欄位常和頁面上寫的不同，所以時數改用影片總長，程度不填。
  - 對方的 `robots.txt` 不允許程式讀取帶 `?sort=` 的網址。`/category_` 開頭的是分類頁，不讀取，只提醒使用者改貼單一課程。
- **封面格式**：介面只能顯示 JPG、PNG、WebP 與 GIF，其他格式（例如 AVIF）由 `download_valid_image_bytes` 轉成 WebP。

## 找課程（內建瀏覽器）

- **瀏覽器核心**：直接呼叫 Windows 內建的 WebView2，不安裝套件，也不增加檔案。`webview2.py` 裡的編號是方法在官方 `WebView2.h` 裡的順序，錯一個就會當掉，新增呼叫時要逐一核對。
- **`_WebHost` 必須是上層元件唯一的子元件**：網頁由 Windows 自己畫，旁邊只要有其他元件，Qt 就會把它們全部變成獨立的 Windows 元件，畫面會明顯變慢。Qt 的元件也不能蓋在網頁上，選單與下拉清單是獨立視窗，不受影響。
- **網頁大小跟著 `WM_SIZE`，不要用 `resizeEvent`**：藏著時改變大小，`resizeEvent` 來得太早，再顯示時網頁會補不滿。
- **過場時網頁先離開螢幕**：網頁一變就馬上出現在螢幕上，Qt 畫的其他地方卻要慢幾十毫秒，中間會閃一下。所以 `_WebHost` 用 `motion.drawn_outside` 登記，過場開始前由 `step_aside` 在原處留下一模一樣的圖，播完再由 `come_back` 回來。
  - 圖一定要在畫面改變之前拍：拍的時候 Windows 會要求 Qt 馬上把主視窗畫好。
  - 新的網頁要等畫出內容才顯示（`has_painted`）；網頁沒有回應時，1.5 秒後一定會回來。
- **`winId()` 會把視窗拆開**：對還沒有 Windows 視窗的元件呼叫，Qt 會把旁邊的元件也都變成獨立視窗，結果按鈕收不到點擊、網頁跑掉。選單這類可能已經關掉的元件一律用 `internalWinId()`（沒有時是 0）。`test_choosing_from_a_menu_keeps_the_window_in_one_piece` 會檢查。
- **翻譯後會是空的頁面**：記在 `SearchSite.translates`，由 `no_translation_reason` 決定能不能翻譯與說明文字。短時間內翻譯太多次，Google 會要求確認不是機器人，不要拿它反覆測試。
- **看網頁時沒有選取的課程**（`_selection_for_view`），快捷鍵才不會動到看不見的課程。
- **加入收藏**：把已經打開的網頁原始碼交給新增視窗（`page_html`），因為 Hahow、Udemy 這類網站不讓程式另外下載。翻譯後的網頁不可當成課程資料。
- **新增搜尋網站**：放進 `search_sites.py`。先用中文與當地文字各搜尋一次，只認當地文字的網站要標明語言，並補上關鍵字對照。
- **瀏覽資料**放在 `%LOCALAPPDATA%\CourseShelf\browser`。位置改變時，安裝檔、`scripts/check_installer.ps1` 與三種語言的隱私權政策要一起改（測試會檢查）。
- **沒有瀏覽器核心的電腦**會改用使用者平常的瀏覽器開啟。
- 改動 `webview2.py` 或 `com.py` 後，要設 `QT_QPA_PLATFORM=windows` 跑 `tests/test_webview2.py` 與 `tests/test_window_corners.py`；離屏模式不會用到真正的瀏覽器。

## 使用說明與新手導覽

- **內容在 `i18n.py` 的 `help_*`**：`# ` 開頭是小標題；`{btn_add}` 這類會換成那個按鈕目前的名稱，按鈕改名時說明會跟著變。三種語言的小標題數量要相同（測試會檢查）。
- **新增或修改功能時，說明也要一起改**：在 `help_topics.py` 找到對應的主題。畫面上有位置可以指的，填上 `GuideActions.spot` 認得的名稱，就會有「帶我去」；設定頁寫成 `open:頁面`。
- **新的工作視窗要設 `help_topic`**，左下角才會有「？」與 F1。不需要說明的視窗要列在 `test_every_work_window_has_help_or_a_reason_not_to`。
- **快捷鍵一覽直接讀選單**，不要另外寫一份；不在選單裡的操作才加進 `shortcut_groups`。
- **位置每次重新找**（`Stop.find`），版面改變時才跟得上。收進「更多」的按鈕由 `_spot_or_more` 處理；看板與回收桶沒有的按鈕，會先回到全部課程。
- **小卡固定指著自己的框，兩張輪流淡入淡出**：FluentQt 的 `CoachMark` 換目標時會滑過去，途中視窗裡只要有元件出現或消失就會跳到終點。框不用時大小是零、不藏起來，也是同樣的原因。
- **導覽結束時要把焦點還回去**，否則會跑到搜尋框，接著按 Ctrl+V 就會貼到那裡。
- **第一次使用**：`settings.json` 的 `guide_seen` 是 False 時，沒有課程的人會自動開始導覽，有課程的人只看到一次提示。測試裡的主視窗不會自己開始，要呼叫 `_offer_guide()`。

## 過場動畫與順暢度

- **做法**：`ui/motion.py` 拍下改變前後的畫面，蓋上一層 `Veil` 漸漸換過去，底下的元件已經是最後的樣子。不要逐格改變寬高或重新排版。
- **一律用 `ui/fluent.py` 的元件**，不要直接建立 FluentQt 或一般 Qt 的元件，否則滑鼠移過時會突然變色。漏掉的元件會被 `tests/test_motion_window.py` 與 `tests/test_fluent_dialogs.py` 列出來；新的工作視窗要加進 `DIALOGS`。
- **什麼時候用哪一個**（設定關閉動畫時，每個函式都直接變成最後的樣子，不必另外判斷）：
  - 元件出現、消失、換文字：元件自己會處理。換掉一整塊時，改之前先呼叫 `changing`，同一輪一起改的會合併成一次。
  - 一小塊外觀改變（按鈕、清單的一列）：`blend`。已經改完才知道：`soften`。
  - 換內容：`swap`；位置會移動：`flow`；左右兩塊的分界移動：`sliding`；程式捲動：`glide`。
  - 自己寫的清單繼承 `SoftRows`，表格與樹狀繼承 `SoftTable`。FluentQt 自己建立的零件用 `soften_inside`，捲軸用 `soften_bars`（`WorkDialog` 已內建）。
- **要螢幕上的畫面，一律用 `_on_screen` 或 `_picture_of`**：視窗還沒畫過時，直接向 `backingStore()` 要圖會當掉。帶有特效的 `DrawerView` 用 `render` 拍會是空白，要用 `grab`。
- **FluentQt 自己建立的下拉清單，用 `findChildren(fluent.Popup)` 找不到**，要用 `motion._flyouts`（導覽小卡也算在內）；視窗裡一多了元件，它還會把自己移回最上層。
- **視窗的不透明度停在 0.999**：設成 1.0 時 Windows 會換一種畫法，那一刻會閃一下。
- **排版時會呼叫的函式（例如 `_fit`）只能設定真的變了的值**，否則會一直重新排版，把一個處理器核心用滿。
- **拖動視窗邊緣**：內容沒變的區塊貼著原本的畫面（`corners.keep_still`、`motion.Still`），看板每一步只改一兩欄，放開才平分（`_LaneRow`）。
  - `Still` 不用時大小是零，不要改成藏起來，否則每一步會多畫一次。`LaneWidget.FOOT` 要等於欄位的下邊距，並蓋住圓角。
  - Qt 收不到 `WM_SIZING`，要用 `WM_WINDOWPOSCHANGING`；同一張畫面重複的重畫要求會略過（`_sent_already`）。
- **卡片會快取**：影響卡片外觀的狀態要放進 `_paint_cached` 的 key，或呼叫 `forget_cards()`，否則會看到舊的樣子。
- **清單資料繼承 `RowsModel`**，不要自己寫 `rowCount`，整批換掉時呼叫 `reset_rows`。詳細面板用 `_put` 重複使用元件，不要每次重建。
- **換算像素用 `icons.nearest_pixel`**：Python 的 `round` 遇到 .5 會忽上忽下，畫面會抖動一個像素。
- **計時器要呼叫的函式若屬於一般 Python 物件，要包在 lambda 裡**，否則物件會提早消失。
- **不要安裝整個程式的 Python 事件篩選器**：每個事件都會經過，會明顯變慢。
- **Qt 自己的介面動畫全部關掉**（`UI_General`），提示文字的淡入淡出由 `motion._Tips` 處理。
- **測試裡動畫預設是關的**。要測動畫時用 `film`（`tests/film.py`），時間由測試控制；不要用 `QTest.mouseMove`，它會移動使用者的滑鼠。

## 測試

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

- 目前共 1108 個測試（離屏模式會另外略過 7 個需要真正視窗的），必須全部通過才能提交。
- GitHub Actions 是在**同一個行程**跑完整套測試；`tests/conftest.py` 的 `_destroy_leftover_windows` 會在每個測試後銷毀殘留視窗。拿掉它會讓整套測試累積數百個視窗，最後 Qt 直接中止。它只銷毀沒有上層的視窗，下拉清單交給擁有者處理；先刪掉自動完成的清單，會因為重複刪除而中止。
- `QTest.keyClicks` 不能模擬中文按鍵，會讓測試直接中止；中文改用 `setText`。
- 少數功能只能在 Windows 上運作（Windows OCR、磁碟區序號、資源回收筒）。在 Linux 環境跑測試若遇到這類失敗，先確認是不是平台差異，再回報給使用者。

## 打包與發布

- 本機打包：`.\.venv\Scripts\python.exe -m PyInstaller CourseShelf.spec --noconfirm --clean`（輸出在 `dist/`，已被 `.gitignore` 排除）。
- 正式發布：推送 `v*` 標籤（例如 `v1.4.1`）會觸發 `.github/workflows/release.yml`：跑測試 → 打包 → Inno Setup 安裝檔 → 建立 GitHub Release。**已安裝的使用者會收到更新通知，推送標籤前一定要先問使用者。**
- 發布前：更新版本號（三處）、`CHANGELOG.md` 與 `CHANGELOG.zh-CN.md`。
- GitHub 說明頁有三種語言（`README.md`、`README.zh-CN.md`、`README.en.md`），改功能說明時要一起改；繁簡兩份的章節必須相同（測試會檢查）。
- 說明頁與網站的截圖用 `scripts/take_screenshots.py` 重拍（約 35 秒，三種語言一起），主畫面的樣子改了就要執行。它只用示範課程，示範文字的簡體與英文寫在 `TRANSLATED`。偶爾會因為圖片正被別的程式占用而存檔失敗，再執行一次即可。
  - 圖片的四角是透明的，網頁上不要再加外框或圓角。圖片大小改變時，`site/` 三種語言的 `width`、`height` 要一起改。
- GitHub 發布說明由 `scripts/release_notes.py` 從兩份更新紀錄取出該版內容，繁體在前、簡體接在「## 简体中文」後面；更新視窗用 `updater.notes_for_language` 只顯示介面語言的那一段，程式的更新視窗會直接顯示，所以要寫成使用者看得懂的文字。該版沒有內容時，發布流程會停止。

## Git 慣例

- 不直接在 `main` 上開發：開分支 → PR → 合併。
- 提交訊息用繁體中文，格式 `類型(範圍): 摘要`，例如 `feat(i18n): ...`、`fix(db): ...`。
- 不提交 `.venv/`、`build/`、`dist/`、資料庫或任何密碼與金鑰。
- Windows 上 `core.autocrlf=true`，工作目錄的檔案是 CRLF，屬於正常狀況。

## 交接紀錄

每次交接時**在最上面加一筆**：日期、交接者、完成了什麼、目前狀態、下一步或待決定的事。

### 2026-12-24 · Claude Code → Codex（桌機的玻璃材質變成灰色，v2.2.0）

- **使用者回報**：桌機安裝的程式外觀不對，筆電不會。錯誤紀錄（`courseshelf.log`）沒有錯誤。
- **桌機的環境**：安裝版 v2.1.1，Windows 11 專業版 26H2（組建 26300.10253），螢幕 2560×1440、縮放 125%，Windows 的「透明效果」是關閉的。縮放比例和筆電相同，所以和縮放無關。
- **原因**：使用者選的是清透玻璃。透明效果關閉時，程式會退回系統的玻璃，但 Windows 只給一片不透明的灰色和 8 像素的小圓角。
- **已完成**：這種情況改用實色與大圓角，做法見「玻璃的圓角底板」。應使用者要求，設定的「外觀」頁新增「Windows 透明效果」開關，可以直接打開或關閉。順便修好兩個問題：從玻璃換成實色時，四角閃過方形灰底；改了評分，左側的「平均評分」沒有更新。資料庫結構、備份格式與設定檔都沒有更動。
- **發布**：使用者已同意推送、合併並發布，結果以 [v2.2.0 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v2.2.0) 為準。
- **實測**：在桌機上打包成測試版，用真的滑鼠按過設定、看板、找課程、回收桶、健檢、說明與視窗大小。經使用者同意，真的開關過 Windows 的「透明效果」：打開馬上變成玻璃，關掉後自己換回實色；測完已照使用者的意思關回來。
- **尚未驗證**：省電模式與遠端桌面，以及修正後的程式在筆電上的樣子。
- **桌機的 F1**：被別的程式（可能是截圖工具 Snow Shot）拿去當快速鍵，所以沒有測到用 F1 打開說明，只測了「？」選單。
- **打包的位置**：放在路徑很長的資料夾時，打包後的程式會打不開（Windows 說檔名太長），移到短一點的路徑就正常；安裝版不受影響。
- **測試的注意事項**：`test_unsupported_windows_stays_solid_and_says_why` 只適用離屏模式，設 `QT_QPA_PLATFORM=windows` 時一定會失敗，修改前就是這樣。桌機的測試環境用 Python 3.13.17。
- **下一步**：沒有進行中的工作。

### 2026-12-24 · Claude Code → Codex（修正 v2.1.0 的問題，v2.1.1）

- **已完成**：使用者錄影回報「很多按鈕都按不了」與畫面會閃，原因與做法見「找課程（內建瀏覽器）」，其餘修正見 `CHANGELOG.md` 的 v2.1.1。資料庫結構、備份格式與設定檔都沒有更動。
- **發布**：使用者已同意推送、合併並發布，結果以 [v2.1.1 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v2.1.1) 為準。
- **實測**：使用者同意後，用真的滑鼠按過主視窗、找課程、看板與回收桶的按鈕，也測過選單、小視窗、拖曳課程，以及拖動、最大化與縮到工作列；沒有按「登入 Google」與真的刪除。
- **尚未驗證**：從 v2.0.0 或 v2.1.0 按「立即更新」、在「找課程」裡登入網站、CLASS101 課程頁的翻譯、沒有瀏覽器核心的電腦，以及螢幕閱讀器。
- **下一步**：沒有進行中的工作。

### 2026-12-24 · Claude Code → Codex（使用說明與新手導覽）

- **已完成**：應使用者要求擴充引導與說明，做法見「使用說明與新手導覽」。資料庫結構與備份格式沒有更動，`settings.json` 多了 `guide_seen`。
- **順便修好**：還沒有課程時，Ctrl+V 會貼到搜尋框；視窗很矮時，收合的側邊欄圖示會疊在一起。
- **發布**：使用者看過畫面後同意推送、合併並發布，和下面三筆一起放進 v2.1.0（PR #18）；結果以 [v2.1.0 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v2.1.0) 為準。
- **實測**：31 個「帶我去」在四種視窗大小與中英文都指得到位置，小卡沒有蓋住要說明的地方；玻璃材質、深色與高對比也看過。
- **尚未驗證**：螢幕閱讀器實際念出小卡的內容。
- **下一步**：沒有進行中的工作。

### 2026-12-24 · Claude Code → Codex（在程式裡找課程，發布 v2.1.0）

- **已完成**：左側「快速檢視」新增「找課程」，在程式裡搜尋課程網站，按「加入收藏」就帶入課程資料。做法見「找課程（內建瀏覽器）」。資料庫結構與備份格式沒有更動；選的網站與要翻譯的網站存在 `settings.json`。
- **使用者的決定**：瀏覽器放進程式裡，不用平常的瀏覽器。看過使用者指定的 4K Video Downloader+，它自帶一整個瀏覽器（約 172 MB），所以改用 Windows 內建的，安裝檔不會變大。
- **發布**：使用者已同意推送、合併並發布，下面兩筆也包含在內；結果以 [v2.1.0 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v2.1.0) 為準。說明頁與網站的截圖已重拍，三種語言的隱私權政策也加上了「找課程」。
- **實測**：用真實網站搜尋並加入 Fast Campus、Hahow 與 Udemy 的課程；Coloso 與 CLASS101 只確認讀得到課程資料。打包後的程式能打開網頁，關閉後沒有留下程序。
- **尚未驗證**：在「找課程」裡登入網站，以及沒有瀏覽器核心的電腦（只用替代的瀏覽器測過）。
- **下一步**：沒有進行中的工作。

### 2026-12-23 · Claude Code → Codex（剛打開時四個圓角露出方形底色）

- **已完成**：使用者回報玻璃材質每次第一次打開時，圓角外側有方形底色。原因與做法見「玻璃的圓角底板」，新增 2 個測試。
- **目前狀態**：已隨 v2.1.0 發布。v2.0.0 仍有這個問題，縮到工作列再打開就會恢復。
- **實測**：在真正的視窗上量四個角的顏色，8 種設定的第一次打開，以及換主題、材質、大小、最大化、縮小與還原等狀態都正常。修正前後的玻璃中間會差一點點，因為以前疊了兩層。
- **尚未驗證**：真的接上縮放比例不同的螢幕，只用模擬的事件測過。

### 2026-12-23 · Claude Code → Codex（支援 Fast Campus 課程網址）

- **已完成**：新增課程、補抓大綱都支援 `fastcampus.co.kr`，做法見「課程網站的辨識」。順便修正 AVIF 封面無法顯示的問題。資料庫結構與備份格式沒有更動。
- **使用者的決定**：封面用課程頁最上方的橫幅大圖；一次加一門課，不做整個分類頁的匯入；文字維持韓文，不翻譯；# 標籤、期限、時數與程度放在課程介紹的開頭。
- **目前狀態**：已隨 v2.1.0 發布。
- **實測**：用 47 門真實課程核對，課名、價格、分類、字幕、素材與封面都讀得到；講師認出 42 門、沒有認錯，其餘留空白；大綱 45 門，另外兩門網站沒有提供；35 門自動排版的頁面，介紹開頭兩行和畫面上的文字完全相同。Coloso 課程頁的結果和修改前相同。
- **尚未驗證**：只看過網址含 `_online_` 的線上課程，其他類型的頁面會改用一般的辨識方式。

### 2026-12-23 · Claude Code → Codex（發布 v2.0.0、開放 Google 登入、換新截圖）

- **已發布**：PR #15 合併後發布 [v2.0.0](https://github.com/a097437/CourseShelf/releases/tag/v2.0.0)，安裝檔已包含 Google 雲端硬碟功能。
- **網站已公開**：<https://a097437.github.io/CourseShelf/>。改到 `site/` 的內容合併進 `main` 後，會自動更新。
- **Google 登入已開放**：登入代碼已放進 GitHub 的加密設定，「品牌」頁也填好網址與網域（Google 接受 `github.io`）。應用程式的狀態是「實際運作中」，不需要送審。
  - 品牌還沒驗證，其他人登入時可能看不到程式名稱，但不影響登入。想驗證時，要先在 Google Search Console 證明網站是自己的。
- **新截圖**：說明頁 4 張、網站 12 張都換成 v2.0.0 的畫面，簡體與英文頁的示範課程也改用該頁的語言。重拍的做法見「打包與發布」。
- **網站與簡介的小修正**：簡體網頁改用微軟雅黑，標點不再跑到字的正中間；GitHub 專案簡介的「跨平台」改成「Windows」。
- **尚未驗證**：真的從 v1.9.5 更新一次、重新登入 Windows 後的自動啟動，以及用測試名單以外的 Google 帳號登入。
- **下一步**：沒有進行中的工作。

### 2026-12-23 · Claude Code → Codex（開機時自動啟動，推送並開 PR）

- **已完成**：設定的「一般」頁新增「開機時自動啟動」，預設關閉，按下就馬上生效。使用者在工作管理員停用時，開關會顯示關閉；在程式裡重新打開會取消那個停用。
- **從原始碼執行時不能打開**：登入後會用未發布的版本開啟使用者的真實資料，所以開關是灰色的，旁邊寫明安裝版才能使用。
- **目前狀態**：分支 `feat/google-drive` 包含下面兩筆的全部內容，已開 PR #15 並打開自動修正。版本號已改成 v2.0.0；GitHub 上的打包、安裝與解除安裝檢查都通過。
- ~~**發布前還缺**（使用者已要求發布，但要先完成這些）：~~ 四項都已完成，見上一筆。
  1. 使用者自己把 Google 登入代碼加到 GitHub 的加密設定 `GOOGLE_CLIENT_JSON`，沒有它，安裝檔不會有雲端硬碟功能。
  2. 取得同意後，把「Settings → Pages」的來源改成 GitHub Actions，再合併 PR，網站才會公開。
  3. 使用者在 Google 的「品牌」頁填入網址並發布應用程式，其他人才能登入。
  4. 推送 `v2.0.0` 標籤；日期不同的話，兩份更新紀錄要一起改。
- **尚未驗證**：真的重新登入 Windows 後的啟動；只確認過寫入的內容正確，以及用同樣的指令可以打開程式。

### 2026-12-23 · Claude Code → Codex（過場動畫與每秒 60 格）

- **已完成**：應使用者要求，全部視窗、選單、側邊欄與元件加上過場動畫，並把操作加快到約每秒 60 格。設定的「外觀」頁新增「動畫效果」（`settings.json` 的 `animation_mode`），預設開啟；使用者的 Windows 把動畫關掉了，所以沒有預設成跟隨 Windows。
- **順便修好**：這個分支的頂部篩選列會一直重新排版，閒置時用滿一個處理器核心。只有這個未發布的分支有，v1.9.5 沒有。
- **目前狀態**：和下一筆在同一個分支 `feat/google-drive`，已推送。
- **實測**（使用者的電腦、玻璃材質）：捲動、調整卡片大小與拖動視窗左右邊緣約 60 格，拖動視窗四角約 46～54 格，換課程約 55 格。
- **已知限制**：切換主題前約有 0.2 秒停頓（Qt 重新套用樣式）；Windows 自己的選檔視窗不在控制範圍內。
- **尚未驗證**：只看過這一台電腦（125% 縮放、144Hz）；其他縮放比例只用隱藏的視窗測過。

### 2026-12-22 · Claude Code → Codex（登入 Google，拖曳上傳到雲端硬碟）

- **已完成**：左側新增「Google 雲端硬碟」，在瀏覽器登入後列出雲端資料夾，把課程拖過去就在背景上傳。也能從右鍵、批次列、「更多 → 工具」與詳細面板上傳；設定的「雲端上傳」頁可以登入與登出。資料庫結構與備份格式沒有更動。
- **使用者的決定**：看不懂 rclone，選擇在程式裡線上登入。rclone 保留為進階選項。百度網盤這次不做：官方介面只能傳到固定的資料夾，還要實名審核。
- **目前狀態**：分支 `feat/google-drive`，已推送。726 個測試通過，打包後的程式能啟動並顯示登入按鈕。使用者已在 Google Cloud 建立專案與登入代碼，並用真實帳號登入、拖曳上傳成功（含 40 MB 的檔案）。
- **拖曳修正**：使用者實測時發現卡片拖不動，從 v1.9.0 就有，已發布的版本也受影響；已在這個分支修好。
- **編輯課程視窗**：應使用者要求改成分類顯示，並依 `ui-ux-pro-max` 的表單檢查項目，把必填提醒放到欄位旁、關閉前先問要不要放棄修改。
- **流程看板**：應使用者要求，把方案 B 做成左側「快速檢視」的一項（`QUICK_VIEW_BOARD`，`ui/board_view.py` 與 `ui/board_actions.py`）。使用者看過後要求移到快速檢視、放大卡片、加回概念稿的彩色進度條，並讓側欄可以收合（Ctrl+B）。沒有做概念稿的傳輸佇列，傳輸進度沿用原本的進度列。
- **頂部與大圓角**：應使用者要求，頂部融入背景、「更多」移上去並拆出五個按鈕，視窗四角改成大圓角。使用者看過實色版後，要求玻璃也要有，所以加了圓角底板 `GlassPlate`；已知限制是工作列縮圖裡的玻璃會比較暗。
- **複製封面圖片**：應使用者要求加入，課程右鍵、詳細面板、編輯視窗與 Ctrl+Shift+C 都走 `image_drop.copy_image_to_clipboard`。讀不出圖片時不可動到剪貼簿。
- **沒有本機資料夾的課程**：應使用者要求，上傳時會請使用者當場選，記到課程裡再接著上傳（`CloudActions._pick_folders`）。外接硬碟沒接上的課程只提醒接上，不可改選，以免蓋掉原本的位置。
- **尚未驗證**：挑選現有的雲端資料夾，以及上傳中斷後接著傳，目前只用本機的模擬伺服器測過。
- **網站**：`site/` 是首頁與隱私權政策（三種語言，純 HTML 與 CSS），由 `.github/workflows/pages.yml` 發布到 GitHub Pages。~~**目前還沒公開**~~ 已在 12 月 23 日公開。當時的步驟：要先取得使用者同意，再到 GitHub 的「Settings → Pages」把來源改成 GitHub Actions，然後合併。
- **下一步**（已完成，見 12 月 23 日的紀錄）：公開網站 → 在 Google 的「品牌」頁填入兩個網址與已授權網域 → 發布應用程式。沒發布前只有測試名單上的帳號能登入，而且每 7 天失效。Google 是否接受 `github.io` 的網域還沒驗證，不接受時要買一個網域。

### 2026-12-22 · Claude Code → Codex（GitHub 頁面加入簡體中文）

- **已完成**：新增 `README.zh-CN.md`、`CHANGELOG.zh-CN.md`（從 v1.9.5 開始）與簡體介面截圖；發布說明改成繁簡並列，更新視窗只顯示介面語言的那一段。
- **目前狀態**：分支 `docs/github-simplified`，版本仍為 v1.9.5。更新視窗的修改列在「未發布」，下次發布才會生效；已安裝的 v1.9.5 遇到下一版時，會同時看到繁簡兩段。
- **沒有改的地方**：`CONTRIBUTING.md` 與 `THIRD_PARTY_LICENSES.md` 仍只有原本的語言。

### 2026-12-22 · Claude Code → Codex（v1.9.5 安裝檔加入簡體中文）

- **已完成**：安裝精靈新增簡體中文，第一次啟動會沿用安裝時選的語言；發布流程新增安裝檔的實際安裝檢查。
- **使用者的決定**：不另開版本號，直接放進 v1.9.5。所以 `v1.9.5` 標籤移到新的提交並重新產生安裝檔；移動前指向 `985d137`，當時的安裝檔已下載 2 次；那些電腦不會再收到更新通知，要重新下載才有簡體中文選項。
- **沒有改的地方**：選英文安裝時，捷徑名稱仍是「課程收藏簿」。
- **下一步**：沒有進行中的工作。

### 2026-12-22 · Claude Code → Codex（v1.9.5：標題改名、側欄統計、五顆星、封面顏色與卡片大小）

- **已完成**：使用者提出的五項，內容見 `CHANGELOG.md` 的 v1.9.5。資料庫結構與備份格式沒有更動；自訂名稱與卡片大小存在 `settings.json`。
- **解讀**：「紅色圈起來的希望能點一下就能改」做成點標題改名稱。如果使用者要的是點標題切換檢視，再調整。
- **發布**：使用者已同意推送、合併並發布，版本號 v1.9.5 由使用者指定；結果以 [v1.9.5 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v1.9.5) 為準。502 個測試通過，三組介面健檢都是 0；1,500 門課重新整理約 0.12 秒，調整大小約 0.02 秒。
- **尚未驗證**：真實封面的顏色準確度、用滑鼠實際拖動拉桿、螢幕閱讀器。
- **下一步**：沒有進行中的工作。

### 2026-12-22 · Claude Code → Codex（v1.9.0：排序、篩選、資料夾、回收桶與統計）

- **已完成**：內容見 `CHANGELOG.md` 的 v1.9.0。資料庫結構第 5 版（評分、手動順序、刪除時間、資料夾、封面顏色）與備份格式 v5。
- **使用者的決定**：參考圖中用白線畫掉的「存為智慧資料夾」與「形狀」不要加。
- **行為改變**：刪除課程改成移到回收桶，不再詢問；永久刪除與清空才會詢問，並先自動備份。回收桶不會自動清除。
- **封面顏色**：顯示清單後在背景分析，結果存在 `cover_colors`，每張封面只分析一次；不放進備份，匯入後會重新分析。
- **發布**：使用者已同意推送、合併並發布，結果以 [v1.9.0 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v1.9.0) 為準。480 個測試通過，三組介面健檢都是 0；打包後的程式能開啟並升級 v1.6.0 的資料。1,500 門課重新整理約 0.12 秒，和 v1.8.0 相同。
- **尚未驗證**：用滑鼠實際拖曳（測試只送出模擬的拖放事件）、螢幕閱讀器、真實封面大量分析時的顏色準確度。
- **下一步**：沒有進行中的工作。使用者問過色環配色的技能，已建議 `meodai/skill.color-expert`，尚未檢查內容，也沒有安裝。

### 2026-12-22 · Claude Code → Codex（v1.8.0：簡體中文、繁簡搜尋與版面整理）

- **已完成**：語言設定新增「简体中文」（代碼 `zh_CN`），827 段介面文字全部翻譯。Qt 內建文字、日曆與字型也跟著切換。
- **繁簡互通搜尋**：關鍵字含有繁簡寫法不同的字時，`db.list_courses` 改用 GLOB 逐字比對，不走全文索引；1,500 門課、37 MB 目錄樹實測最慢約 0.35 秒。資料庫結構沒有更動。買前查重與健檢也改用同一份對照表（約 2,500 字，原本約 300 字）。
- **設定視窗**：改成左側五個分類，沿用主視窗的 `NavList`。設定項目與儲存格式都沒有更動。
- **課程清單上方**：三排整理成兩排，五個篩選收進「篩選」按鈕，選了才列出來。「全選本頁」只留在「更多 → 編輯」與批次操作列，快捷鍵 Ctrl+A。
- **發布**：使用者已同意推送、合併並發布，結果以 [v1.8.0 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v1.8.0) 為準。
- **沒有改的地方**：安裝精靈仍是繁體中文與英文；更新視窗裡的更新內容來自 `CHANGELOG.md`，只有繁體中文；使用者自己輸入的課程資料不會轉換。
- **下一步**：沒有進行中的工作。

### 2026-12-22 · Claude Code → Codex（v1.7.1：更新提示改成跳出視窗）

- **已完成**：
  - 移除主視窗上方的新版本橫條。啟動時查到新版本，就直接跳出 `UpdateDialog`，內有版本號、排版好的更新內容、「立即更新」「稍後再說」「略過此版」。
  - 使用者正在用其他視窗、開著選單或把主視窗縮到工作列時，每秒再看一次，等結束才跳（`MainWindow._show_pending_update`）。
  - 視窗會自己跳出來，所以**沒有預設按鈕**，焦點在更新內容上，正在打字時按到 Enter 不會開始更新。不要加回 `default=True`。
  - 發布流程改用 `CHANGELOG.md` 當發布說明，取代 GitHub 自動產生的英文清單。
- **發布**：使用者已同意推送、合併並發布，結果以 [v1.7.1 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v1.7.1) 為準。
- **尚未驗證**：真的跳出視窗要等 v1.7.1 之後再有新版本；目前只用替代的更新資料測過。
- **下一步**：沒有進行中的工作。橫條寫在已安裝的舊版裡，使用者要先更新到含這項修改的版本，再下一次有新版時才會看到新視窗。

### 2026-12-22 · Claude Code → Codex（v1.7.0：資料庫健檢與大綱快照）

- **已完成**：
  - 資料庫結構第 4 版（`course_web_snapshots`、`duplicate_ignores`）與備份格式 v4。
  - `syllabus.py` 擷取課程介紹與大綱，任何失敗都只回傳空白，不影響標題、講師與封面。**改擷取規則後要拿真實的 Coloso 頁面重測**，新舊兩種版面的結構不同。
  - 詳細面板、編輯視窗與搜尋都納入大綱。快照不在 `Course` 裡，要用 `db.get_course_snapshot` 另外讀取。
  - 健檢視窗。名稱相似的門檻是 0.8（講師不同時 0.9），買前查重維持 0.6。
  - 修正合併匯入時，同一份備份裡共用連結的課程只匯入第一門（v1.4.0 就有的問題）。
- **注意事項**：
  - 孤兒圖片只清理 32 位十六進位檔名的檔案，並在刪除前重新讀取資料庫的參照。放寬這兩個條件會刪到使用者的檔案。
  - 健檢的背景工作用 daemon 執行緒，不用 `QThread`：網路磁碟沒有回應時無法取消，`QThread` 還沒跑完就結束程式，Qt 會直接中止。
  - 刪除課程的封面一律經過 `MainWindow._discard_cover`，它會先確認沒有其他課程在用。
- **發布**：使用者已同意推送、合併並發布。v1.6.0 沒有單獨發布，內容併入 v1.7.0；結果以 [v1.7.0 發布頁](https://github.com/a097437/CourseShelf/releases/tag/v1.7.0) 為準。
- **尚未驗證**：真正的外接硬碟與網路磁碟離線（只用替代資料測過）、JSON-LD 與 `__NEXT_DATA__` 的大綱（只用自製頁面測過）。
- **下一步**：沒有進行中的工作。可以考慮替舊課程批次補抓大綱，使用者還沒有要求。

### 2026-12-22 · Claude Code → Codex（下載封面與網頁截圖修正）

- **已完成**：
  - 封面區新增「下載圖片」，存下目前的封面，檔名是「講師 - 標題」。
  - 網頁截圖寬度提高到 1920 像素。Coloso 課程頁會等標題與講師名字淡入完成才拍（`_HERO_READY_JS`）。
  - 修正 Edge 截圖失敗並留在背景的問題：Edge 會重新啟動自己，要帶 `--edge-skip-compat-layer-relaunch`（`_HEADLESS_ARGS`）。**啟動瀏覽器一律用 `_HEADLESS_ARGS`，關閉一律用 `_stop_browser`**，否則會留下沒關閉的程序。
- **使用者的決定**：曾做過「從網頁列出圖片挑選下載」的視窗（提交 `e7aabb5`），使用者看過後決定只要含標題與名字的主視覺截圖，已撤回，不要再加回來。
- **目前狀態**：經使用者同意，已併入 `feat/fluentqt-migration`（PR #7）並推送，尚未合併到 `main`。284 個測試通過；以兩門 Coloso 課程實測，打包後的程式也能截圖，拍完沒有殘留的瀏覽器。
- **已知限制**：封面存進程式時仍會縮到最寬 1600 像素（`image_store.py`），所以儲存課程後再下載是 1600 像素寬。
- **下一步**：使用者要求新增「資料庫健檢與清理」與「課程大綱純文字快照」，先提出計畫，確認後才開始寫程式。

### 2026-12-22 · Claude Code → Codex（玻璃效果）

- **已完成**：
  - 設定新增「視窗材質」（實色、柔和玻璃、清透玻璃）與「透明程度」滑桿，存在 `settings.json` 的 `window_material` 與 `glass_transparency`。預設實色，外觀不變。
  - 修正切換深淺色或色系後，詳細面板變成灰底的瑕疵（v1.6.0 改版時就有，獨立成一個提交）。
- **目前狀態**：276 個測試通過，已隨上一筆併入 PR #7。
- **尚未驗證**：Windows 關閉「透明效果」或開啟省電模式時的樣子（會改到使用者的系統設定）、Windows 10，以及跨螢幕移動。
- **下一步**：見上一筆。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 5，v1.6.0 發布準備）

- **已完成**：
  - 版本號改為 v1.6.0（三處），新增測試檢查三處與更新紀錄是否一致。
  - 掃描主視窗與 15 種視窗的所有文字、提示與朗讀內容，修正提示列的英文朗讀；刪除 37 個沒用到的文字。
  - README 中英文版加上新介面截圖與功能說明。截圖用示範資料，不含使用者路徑。
  - 安裝檔升級時會先清掉舊的 `_internal`。
  - 應使用者要求，把自製圖示全部換成 FluentQt 內附的 Fluent UI System Icons。
- **目前狀態**：分支 `feat/fluentqt-migration` 已推送並開 PR，尚未合併，也沒有發布。250 個測試通過（單一行程），三組健檢都是 0；主視窗另以 100%、125%、150%、200% 縮放截圖檢查。打包後的 v1.6.0 中英文都能啟動、編輯並正常結束。用 v1.5.1 程式碼產生的課程、設定與視窗大小，新版開啟後完全沿用；把新版直接蓋在 v1.5.1 的檔案上也能啟動。
- **已知問題（v1.4.0 就有，已在 v1.7.0 修正）**：備份用「合併」匯入時，同一份備份裡共用雲端連結或額外資源連結的課程，只會匯入第一門，其餘被當成重複略過；「全部取代」不受影響。位置在 `backup.py` 的 `import_backup_zip`：每匯入一門就把連結加進比對清單。
- **尚未驗證**：真正的安裝檔升級、rclone 上傳、跨螢幕縮放與螢幕閱讀器也還沒實測。
- **安裝檔編譯**：已在分支手動執行 [Windows 工作流程](https://github.com/a097437/CourseShelf/actions/runs/50953052803)，測試、打包與 Inno Setup 編譯都成功。
- **下一步**：詢問使用者是否合併 PR #7。推送 `v1.6.0` 標籤（正式發布）前要另外詢問。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 4）

- **已完成**：
  - 所有工作視窗換成 FluentQt：新增／編輯課程、購買、設定、匯入備份、更新、批次查重、複製選擇、目錄樹、改名、解壓、Rclone 上傳與日誌。外框共用 `WorkDialog`，標題列維持 Windows 原生。
  - 確認、提示、輸入與錯誤訊息改用 `ui/messages.py`，按鈕改成具體動作。系統的選檔視窗維持原生。
  - 複製選擇改成表格，雲端連結與封面各有一欄；設定改成一項一張卡片。
  - 樣式表只剩選單、提示、等寬文字、自動完成清單、查重表頭、捲軸與主視窗的兩個區塊。
  - 修正英文介面的 Coloso 站名仍是中文：`url_parser.py` 在載入時就取了文字。**不要在模組最外層讀 `S.欄位`**，要在函式裡讀（測試會檢查）。
- **目前狀態**：分支 `feat/fluentqt-migration`，版本仍為 v1.5.1。階段 2 到 4 都還沒提交，也沒有推送。215 個測試通過（單一行程）。12 種工作視窗與訊息視窗以繁中淺色、繁中深色、英文淺色、英文高對比在 Windows 上截圖檢查，沒有被壓縮的按鈕或橫向捲軸；三組健檢都是 0。打包後的程式實際開過新增、設定、查重、編輯與刪除確認，正常結束。
- **已知問題**：~~`i18n.py` 有約 35 個改版前就沒用到的欄位，尚未清理。~~ 已在階段 5 清掉 37 個。
- **尚未驗證**：跨螢幕縮放、螢幕閱讀器、真正的 rclone 上傳、真的下載並安裝更新。
- **下一步**：階段 5。處理上面的已知問題，更新 README 截圖，版本改為 v1.6.0，再開 PR。推送、合併與發布前先問使用者。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 3）

- **已完成**：
  - 主視窗改用 FluentQt，版面照選定的「封面書架」：標題列放搜尋框，左側導覽、中間封面卡片、右側詳細面板。工具列、篩選、批次操作列、狀態列、掃描與上傳進度也都換成 FluentQt 元件。
  - 每張卡片底部有五段保存刻度；上傳時卡片與詳細面板會顯示百分比。清單檢視維持原本的欄位，沒有刻度。
  - 連結快過期時，卡片上方出現黃色提示列，可直接切到該檢視；關掉後這次執行不再出現。
  - 視窗小於 1100 像素時詳細面板改為點課程後滑出，小於 900 像素時導覽收成圖示。最小寬度從 920 降為 760。
  - 中文介面的確認視窗按鈕與輸入框右鍵選單改為中文（啟動時載入 Qt 的繁中翻譯）。
- **與設計規格的差異**：指令列用自製的 `CommandRow`，不用 `CommandBar`；寬視窗沒選課程時，詳細面板仍固定顯示說明文字，避免版面跳動讓按兩下點到別張卡片。`locked_decisions` 沒有更動。
- **目前狀態**：分支 `feat/fluentqt-migration`，版本仍為 v1.5.1，尚未推送。161 個測試通過，三組健檢的重疊、溢出與壓縮都是 0。打包後的程式已用真正的 Windows 視窗確認啟動、標題列拖曳區、最大化、還原與結束。
- **尚未驗證**：跨螢幕縮放、螢幕閱讀器、Windows 的貼齊版面選單、真正的 rclone 上傳進度（百分比用替代資料測過）。
- **下一步**：階段 4，把各個視窗換成 FluentQt：新增／編輯課程、設定、購買、批次查重、複製選擇、錯誤訊息、資料夾工具、Rclone 上傳。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 2）

- **已完成**：
  - 啟動時初始化 FluentQt。`ThemeManager` 一次同步 FluentQt 主題、一般 Qt 元件的調色盤與樣式表，以及自繪卡片。調色盤的每個角色都有指定，淺色主題不會再混進 Windows 的深色與系統強調色。
  - 「設定 → 色彩模式」新增「高對比」。選「跟隨系統」時，Windows 開啟對比佈景主題也會切換成高對比。
  - 使用者要求加入莫蘭迪主題色系：霧藍、鼠尾草綠、乾燥玫瑰、藕紫、燕麥奶茶，淺色與深色都有，存在 `settings.json` 的 `color_family`。預設仍是圖示藍；高對比使用固定配色，不套用色系。
  - 課程卡片改用語意色：處理中用強調色、需要動手用黃色、已歸檔用綠色、連結過期與檔案損毀用紅色，標籤一律中性色。
  - `implementation_spec` 的 `semantic_tokens` 依實作更新三項；`locked_decisions` 沒有更動。
- **目前狀態**：分支 `feat/fluentqt-migration`，版本仍為 v1.5.1，尚未推送。151 個測試通過。三組健檢（繁中淺色 100%、英文深色 150%、英文高對比 125%）的重疊、溢出與壓縮都是 0。打包後的程式能啟動，也會記住色彩模式與色系。版面還是原本的，封面書架的排版從階段 3 開始換。
- **尚未驗證**：真的開啟 Windows 對比佈景主題時的切換（會改到使用者的系統設定，只用替換函式測過）。高對比是固定的黑底配色，不會讀取使用者在 Windows 自訂的對比顏色。
- **已知問題**：~~中文介面的確認視窗按鈕（Yes／No）與輸入框右鍵選單是英文。~~ 已在階段 3 修正。
- **下一步**：階段 3，主視窗。工具列、搜尋、排序、篩選、批次操作列、左側導覽與右側詳細面板換成 FluentQt 元件，版面照 `implementation_spec`。

### 2026-12-22 · Claude Code → Codex（FluentQt 遷移・階段 1）

- **已完成**：依 `build-fluentqt-gui` 技能做出三款完整視窗概念，說明見 [docs/design/fluentqt/README.md](docs/design/fluentqt/README.md)。
  - A 封面書架、B 保存流程看板、C 目錄帳本，淺色與深色各一張，都用 `concepts/fixture.py` 的同一批 501 門示範資料，在 Windows 原生視窗繪製後截圖。
  - **使用者已選定 A「封面書架」**（未說明理由，紀錄中照實註明）。`design-brief.json` 已填入 `approval` 與 `implementation_spec`，通過 `validate_design_brief.py` 正式階段檢查（PASS）。
  - README 另列出現有 Qt 元件可換成的 FluentQt 元件，以及可新增的功能。
- **目前狀態**：分支 `feat/fluentqt-migration`。設計檔案在提交 `73e9a10`，程式介面還沒改。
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
