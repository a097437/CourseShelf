# FluentQt 遷移・階段 1：三款介面概念

這個資料夾放的是改用 FluentQt 之前的設計提案；程式做到哪個階段，請看 [AGENTS.md](../../../AGENTS.md) 的交接紀錄。三款概念都用同一批示範資料（501 門課，其中「光影與色彩敘事」正在上傳 62%，另有 3 個雲端連結快過期），在 1440×900 的 Windows 視窗中實際用 FluentQt 元件排出來，再截圖。

**2026-12-22 專案擁有者選定 A「封面書架」。** 實作規格寫在 [design-brief.json](design-brief.json) 的 `implementation_spec`，階段 2 起依此實作。B、C 保留作紀錄。

## 三款概念（排列順序不代表推薦）

| | A 封面書架 | B 保存流程看板 | C 目錄帳本 |
| :--- | :--- | :--- | :--- |
| 淺色 | [cover-shelf.png](concepts/cover-shelf.png) | [pipeline-board.png](concepts/pipeline-board.png) | [catalog-ledger.png](concepts/catalog-ledger.png) |
| 深色 | [cover-shelf-dark.png](concepts/cover-shelf-dark.png) | [pipeline-board-dark.png](concepts/pipeline-board-dark.png) | [catalog-ledger-dark.png](concepts/catalog-ledger-dark.png) |
| 主畫面 | 四欄封面卡片 | 五個保存階段並排的看板 | 密集的課程表格 |
| 左側 | 快速檢視、歸檔位置、分類標籤（含數量） | 窄圖示列 | 勾選式篩選（保存狀態、擁有、購買管道、字幕） |
| 右側 | 詳細面板：大封面、五段保存刻度、檔案位置 | 無（底部改放傳輸佇列） | 詳細面板：帳本式欄位、垂直保存歷程 |
| 最適合 | 瀏覽、挑課、用封面認課 | 批次整理：下載、解壓、上傳、歸檔 | 查重、比價、整理清單 |
| 主要風險 | 封面相似時不好分；要用虛擬化網格才撐得住 500 門以上 | 已歸檔欄有數百門，不適合瀏覽全部收藏；窄視窗要改成單欄 | 像試算表，封面的辨識度消失 |
| 強調色 | 圖示藍 #2855B8 | 青綠 #0F7C74 | 圖示深藍 #1A3578（深色主題改淺藍） |

三款共同的元素是**五段式保存刻度**（下載→解壓→上傳→歸檔→雙重備份），不管選哪款都會保留，方便一眼看出每門課停在哪一步。

比較板（含評分）：[design-board.svg](design-board.svg)；完整設計說明：[design-brief.json](design-brief.json)。

## 實作與規格的差異（階段 3）

- **指令列**：用自製的 `CommandRow` 搭配 FluentQt 按鈕，沒有用 `CommandBar`，因為它會留下重複的隱藏按鈕與英文名稱。視窗變窄時同樣由右往左收進「更多」。
- **詳細面板**：寬視窗固定顯示，沒選課程時放說明文字。若選取後才出現，卡片會重新排列，按兩下的第二下可能點到別門課。
- **欄數**：四欄從視窗寬約 1360 像素開始，1184 像素左右為三欄，1100 像素為兩欄；詳細面板改為滑出後，卡片空間變大，會回到三至四欄。
- **雙重備份**在刻度上寫成「雙備份」，五個名稱才排得下。

`locked_decisions` 沒有更動。

## 實作與規格的差異（階段 4）

- **工作視窗**：標題列維持 Windows 原生，只有內容換成 FluentQt 元件。
- **確認與提示**：`ContentDialog` 改成獨立視窗，不畫在上層視窗裡面，小視窗才不會切到內容。
- **指令、日誌、目錄樹、查重清單**：維持 `QPlainTextEdit`（`MonoText`），因為 FluentQt 的 `TextEdit` 載入大量文字太慢。
- **選檔視窗**：使用系統原生的。

`locked_decisions` 沒有更動。

## 現有元件可以換成的 FluentQt 元件（替換）

| 現在用的 Qt 元件 | 換成 FluentQt | 效果 |
| :--- | :--- | :--- |
| 主視窗 `QMainWindow` | `Window` + `TitleBar` | 背景跟著 FluentQt 主題，修正淺色主題出現深色底；搜尋框可放進標題列 |
| `QPushButton` | `Button`（主要／一般／低調三種） | 統一按鈕樣式與大小 |
| 工具按鈕「新增課程▾」 | `SplitButton` | 按左邊直接新增，按箭頭選「從網址」「從圖片辨識」 |
| 工具列 | `CommandBar` | 視窗變窄時自動收進「更多」選單 |
| 搜尋框 `QLineEdit` | `AutoSuggestBox` | 輸入時顯示課程、講師、標籤建議 |
| 一般輸入框 | `LineEdit`、`TextEdit` | Fluent 外觀與焦點效果 |
| 雲端密碼、壓縮檔密碼 | `PasswordBox` | 內建顯示／隱藏密碼按鈕 |
| 價格 | `NumberBox` | 只能輸入數字，可用上下鍵調整 |
| 購買日 `QDateEdit` | `CalendarDatePicker` | 點開就是月曆 |
| 下拉選單 `QComboBox` | `ComboBox`、`DropDownButton`、`MultiSelectComboBox` | 篩選可以一次勾多個條件 |
| 勾選框 `QCheckBox` | `CheckBox`、`ToggleSwitch` | 設定頁的開關改用切換鈕 |
| 標籤輸入（自製） | `TagInput` | 內建標籤膠囊與刪除 |
| 進度條 `QProgressBar` | `ProgressBar`、`ProgressRing` | 支援暫停與錯誤狀態 |
| 分組框 `QGroupBox`、`QFrame` | `Card`、`Divider`、`Expander` | 層次清楚，可摺疊 |
| 設定頁 | `SettingCard`、`SettingGroup` | 和 Windows 設定一樣的排版 |
| 對話框 `QMessageBox` | `ContentDialog` | Fluent 對話框 |
| 「已複製」等提示 | `Toast` | 右下角短暫提示，不打斷操作 |
| 連結快過期提示 | `InfoBar` | 黃色警示列，可關閉、可加按鈕 |
| 表格 `QTableWidget`（查重結果、上傳佇列） | `DataGrid`、`FileListView` | 可排序、固定欄位，500 門以上仍流暢 |
| 側欄清單 `QListWidget` | `ListView`、`NavigationView` | 右側顯示數量，可加數字徽章 |
| 目錄樹 `QTreeWidget` | `TreeView` + `Breadcrumb` | 顯示目前路徑 |
| 分割視窗 `QSplitter` | `SplitView` | 窄視窗時詳細面板可改用 `DrawerView` 滑出 |
| 捲動區 `QScrollArea` | `ScrollView` | Fluent 捲軸 |
| 封面拖放、放大 | `FileDropZone`、`ImageViewer` | 拖放區有提示，封面可縮放檢視 |
| 縮圖載入中 | `Shimmer` | 載入時顯示閃爍佔位 |
| 卡片清單（自繪） | **保留自繪**，配色改讀 FluentQt 主題 | 500 門以上要靠自繪清單維持流暢 |

## FluentQt 可以新增的功能（擴充）

1. **統計頁**：用 `DonutChart`、`BarChart`、`Sparkline` 顯示各分類數量、每月花費、保存進度。資料庫已有購買日與價格，不必改結構。
2. **指令面板**（Ctrl+K）：`CommandPalette`，打字就能找到任何功能或課程。
3. **保存流程步驟**：`Stepper` 在詳細面板顯示每一步完成的日期。
4. **課程歷程時間軸**：`Timeline` 顯示購買、下載、上傳、歸檔的時間點。
5. **購買日曆熱度圖**：`HeatMapChart` 看出哪幾個月買最多。
6. **捲軸標記**：`AnnotatedScrollBar` 在捲軸上標出字母或月份，快速跳轉。
7. **新手導覽**：`TeachingTip` 第一次使用時指出主要功能；`SplashScreen` 啟動畫面。
8. **課程筆記**：`MarkdownView` 顯示有格式的筆記。
9. **評分**：`RatingControl` 替課程打星（需要新增資料庫欄位，屬於結構變更）。
10. **講師頭像**：`Avatar` 用講師名字縮寫產生頭像。
11. **窄視窗抽屜**：`DrawerView` 讓詳細面板從右側滑出。

## 主題色系（階段 2 加入）

專案擁有者在 2026-12-22 要求加入莫蘭迪色系。預設仍是概念圖的圖示藍 #2855B8，另外可選霧藍、鼠尾草綠、乾燥玫瑰、藕紫、燕麥奶茶。色碼都在 `courseshelf/ui/theme.py` 的 `_FAMILIES`。

- 同一時間仍只有一個強調色，符合 `locked_decisions`。
- 視窗底與內容底也帶灰調。黃、綠、紅、藍等狀態色的意義不變，只降低彩度。
- 沒有封面的課程改用灰調底色；使用者自己的封面圖不會變色。
- 高對比使用固定配色，不套用色系。

## 製作方式與限制

- 截圖用 Windows 原生視窗繪製（不是離屏模式），所以中文字正常顯示。
- 概念圖是設計用的程式碼（`concepts/*.py`），不是正式程式；文字直接寫在裡面，正式實作時會全部移進 `courseshelf/i18n.py` 並補上英文。
- 尚未驗證：窄視窗、高對比、150% 縮放、英文介面。這些會在階段 2～5 處理。
- 重新產生截圖：

```powershell
.\.venv\Scripts\python.exe -I docs\design\fluentqt\concepts\render_concepts.py
.\.venv\Scripts\python.exe -I docs\design\fluentqt\concepts\render_concepts.py --dark
```
