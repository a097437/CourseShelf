---
name: courseshelf-ui-design
description: 在 CourseShelf 專案進行 PySide6 桌面介面健檢、設計、修改或驗收時使用。涵蓋課程卡片與清單、側欄、詳細面板、批次操作、表單、中英文、縮放與主題。單純資料庫、備份或發布工作不適用。
---

# 課程收藏簿介面設計

先讀專案根目錄的 AGENTS.md。健檢時先提供可重現的發現、影響範圍和修正順序，保留既有介面。實作時只改使用者指定的範圍。

## 設計與實作

- 在 main_window.py 核對工具列、篩選列、批次列和三欄分割的可用寬度。窄視窗優先保留搜尋與新增入口，其餘操作可分行或收進有文字的選單。以實際字型量測，避免用固定字數估算中英寬度。
- 保留選取課程、跨篩選勾選、詳細面板開關與分割位置的不同語意。檢查清單切換、無結果、清除篩選和重新選取後的狀態。
- 以 courseshelf/ui/theme.py 的 ThemeColors 和共用樣式為準，圖示沿用 icons.py。用 Qt Widgets 的版面配置及尺寸策略。卡片與清單共用 course_delegate.py，調整繪製時一併核對點擊範圍、文字省略和縮圖載入，保留模型與委派繪製以支援大量課程。
- 使用 courseshelf/i18n.py 的雙語字串，含標點與提示。純圖示按鈕需可辨識的無障礙名稱。逐一檢查 Tab 焦點、快捷鍵、滑鼠移入、勾選、停用及錯誤狀態，重要狀態搭配文字或圖示。以一般文字對比 4.5 比 1、重要圖示與焦點 3 比 1 為檢查目標。

## 可重複的健檢

從專案根目錄執行下列指令。腳本在獨立行程指定離屏模式、暫存資料庫與合成課程。每次會在系統暫存目錄新建輸出資料夾，列印其位置，不會自動提交截圖。

```powershell
.\.venv\Scripts\python.exe .agents/skills/courseshelf-ui-design/scripts/audit_ui.py --language zh-TW --theme light
.\.venv\Scripts\python.exe .agents/skills/courseshelf-ui-design/scripts/audit_ui.py --language en --theme dark --scale 1.5
.\.venv\Scripts\python.exe .agents/skills/courseshelf-ui-design/scripts/audit_ui.py --language en --theme high_contrast --scale 1.25
```

全面健檢時也交換主題。比較 PNG 與 metrics.json 中的實際尺寸、按鈕右界、水平捲動範圍、焦點及刷新時間。捲動範圍大於零時先核對是否有操作被裁切。離屏模擬不能證明實體高解析度螢幕、螢幕閱讀器或連續捲動的效果。

若修改介面，對照同一情境的前後截圖並跑 AGENTS.md 的完整測試。報告記錄語言、主題、視窗大小、重現方式、影響及未驗證項目，分開列出已重現問題與待查風險。
