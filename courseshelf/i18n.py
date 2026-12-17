"""所有使用者介面文字集中管理模組（繁體中文・台灣用語）。

未來若要新增其他語言翻譯，只需建立對應語系的字典或覆寫 Strings 欄位即可。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Strings:
    # 應用程式基本資訊
    app_title: str = "課程收藏簿"
    app_subtitle: str = "個人已購線上課程清單管理工具"
    about_title: str = "關於課程收藏簿"
    about_body: str = (
        "<h3>課程收藏簿（CourseShelf）v{version}</h3>"
        "<p>免費、開源的桌面應用程式，協助整理各平台的已購線上課程清單。</p>"
        "<p>授權條款：MIT License<br>"
        "介面框架：Python + PySide6 (Qt 6)</p>"
    )

    # 選單列
    menu_file: str = "檔案(&F)"
    menu_edit: str = "編輯(&E)"
    menu_view: str = "檢視(&V)"
    menu_help: str = "說明(&H)"

    action_add_course: str = "＋ 新增課程"
    action_add_course_menu: str = "新增課程(&N)..."
    action_edit_course: str = "編輯選取課程(&E)..."
    action_delete_course: str = "刪除選取課程(&D)"
    action_quick_paste: str = "從剪貼簿快速新增(&V)"
    action_copy_list: str = "複製清單"
    action_copy_list_menu: str = "複製目前清單成文字(&C)"
    action_export_backup: str = "匯出備份(&E)..."
    action_import_backup: str = "匯入備份(&I)..."
    action_settings: str = "設定(&S)..."
    action_quit: str = "結束(&Q)"
    action_view_grid: str = "卡片檢視"
    action_view_list: str = "清單檢視"
    action_focus_search: str = "搜尋課程(&F)"
    action_about: str = "關於課程收藏簿(&A)"

    # 主視窗上方工具列
    search_placeholder: str = "搜尋課程名稱、繪師／講師、標籤、筆記或路徑（Ctrl+F）..."
    sort_label: str = "排序："
    sort_recent: str = "最近加入"
    sort_instructor_az: str = "繪師／講師 A→Z"
    sort_title: str = "課程名稱"
    sort_price_desc: str = "價格：高 → 低"
    sort_price_asc: str = "價格：低 → 高"
    filter_download_all: str = "全部下載狀態"
    filter_watch_all: str = "全部觀看進度"
    filter_attr_all: str = "全部字幕／素材"
    filter_attr_any_zh: str = "有中文字幕"
    filter_attr_has_assets: str = "附筆刷／工程檔"
    btn_backup_menu: str = "備份 ▾"
    btn_settings: str = "設定"
    tooltip_view_grid: str = "切換為卡片網格檢視"
    tooltip_view_list: str = "切換為清單檢視"
    tooltip_copy_list: str = "將目前篩選結果複製成純文字清單"
    tooltip_add_course: str = "新增一門課程（Ctrl+N），或直接按 Ctrl+V 貼上網址／圖片快速新增"

    # 左側標籤欄
    sidebar_tags_title: str = "分類標籤"
    sidebar_clear_tags: str = "清除篩選"
    sidebar_all_courses: str = "全部課程（{count}）"
    sidebar_no_tags: str = "尚無標籤"
    sidebar_tag_item: str = "{name}（{count}）"
    sidebar_multi_hint: str = "點一下標籤即可篩選（可多選）"

    # 空狀態（第一次開啟／尚無任何課程）
    empty_welcome_title: str = "歡迎使用「課程收藏簿」"
    empty_welcome_body: str = (
        "這裡可以用來整理你在各個線上學習平台購買過的課程。\n\n"
        "你可以透過以下方式開始建立清單：\n"
        "• 點選右上角「＋ 新增課程」（快捷鍵 Ctrl+N）手動建立\n"
        "• 複製課程網址或封面圖片後，在主視窗直接按 Ctrl+V 快速新增\n"
        "• 點選上方「備份 ▾ → 匯入備份」載入既有的 .zip 備份檔"
    )
    empty_btn_add_first: str = "＋ 新增第一門課程"
    empty_btn_import: str = "匯入備份檔..."

    # 篩選無結果狀態
    no_match_title: str = "找不到符合條件的課程"
    no_match_body: str = "請嘗試調整搜尋關鍵字，或清除左側選取的標籤篩選條件。"
    no_match_clear_btn: str = "清除搜尋與標籤篩選"

    # 課程卡片與清單列
    card_no_instructor: str = "未填寫繪師／講師"
    card_no_site: str = "未設定網址"
    card_no_notes: str = "（尚無筆記）"
    context_open_detail: str = "檢視詳細資訊"
    context_open_url: str = "在瀏覽器開啟課程頁"
    context_open_cloud: str = "開啟雲端下載連結"
    context_open_local_folder: str = "開啟本機課程資料夾"
    context_copy_passcode: str = "複製提取碼（{code}）"
    context_copy_archive_pwd: str = "複製解壓密碼"
    context_mark_watch: str = "標記觀看進度"
    context_mark_download: str = "標記下載狀態"
    context_edit: str = "編輯課程（Ctrl+E）"
    context_delete: str = "刪除課程（Delete）"

    # 狀態與屬性名稱
    dl_not_downloaded: str = "未下載"
    dl_downloading: str = "下載中"
    dl_downloaded: str = "已下載"
    dl_archived: str = "已歸檔硬碟"

    watch_unwatched: str = "未觀看"
    watch_watching: str = "觀看中"
    watch_completed: str = "已看完"

    sub_unset: str = "未標記"
    sub_zh_tw: str = "繁中字幕"
    sub_zh_cn: str = "簡中字幕"
    sub_machine_zh: str = "AI 機翻中字"
    sub_foreign: str = "原文／英日韓字"
    sub_none: str = "無字幕"
    attr_has_assets: str = "附素材"
    attr_has_assets_full: str = "附筆刷／工程檔／素材"

    # 詳細資訊面板／對話框
    detail_window_title: str = "課程詳細資訊"
    detail_instructor_label: str = "繪師／講師："
    detail_site_label: str = "站別："
    detail_price_label: str = "購買價格："
    detail_price_unset: str = "未填寫"
    detail_download_label: str = "下載狀態："
    detail_watch_label: str = "觀看進度："
    detail_subtitle_label: str = "字幕／素材："
    detail_cloud_section: str = "雲端下載與本機檔案"
    detail_cloud_url_label: str = "雲端連結："
    detail_cloud_passcode_label: str = "提取碼："
    detail_archive_pwd_label: str = "解壓密碼："
    detail_local_folder_label: str = "本機資料夾："
    detail_btn_open_cloud: str = "開啟雲端連結"
    detail_btn_copy_passcode: str = "複製提取碼"
    detail_btn_copy_archive_pwd: str = "複製解壓密碼"
    detail_btn_open_folder: str = "開啟本機資料夾"
    detail_copied_temp: str = "已複製！"
    detail_folder_missing_title: str = "找不到本機資料夾"
    detail_folder_missing_msg: str = "目前找不到以下資料夾，請確認路徑是否正確，或外接硬碟是否已連接：\n\n{path}"
    detail_added_date_label: str = "加入日期："
    detail_updated_date_label: str = "最後更新："
    detail_url_label: str = "課程網址："
    detail_tags_label: str = "分類標籤："
    detail_notes_label: str = "課程筆記"
    detail_no_tags: str = "無標籤"
    detail_no_url: str = "未填寫網址"
    detail_btn_open_url: str = "開啟課程頁"
    detail_btn_open_url_disabled_tip: str = "僅支援開啟以 https:// 開頭的安全網址"
    detail_btn_edit: str = "編輯"
    detail_btn_delete: str = "刪除"
    detail_btn_close: str = "關閉"

    # 新增／編輯對話框
    form_add_title: str = "新增課程"
    form_edit_title: str = "編輯課程"
    form_url_label: str = "課程網址："
    form_url_placeholder: str = "貼上課程網頁網址，將自動辨識標題、繪師與封面..."
    form_btn_fetch_web: str = "自動辨識"
    form_btn_fetch_web_busy: str = "辨識中..."
    form_instructor_label: str = "繪師／講師："
    form_instructor_placeholder: str = "輸入繪師、講師或創作者名稱"
    form_price_label: str = "購買價格："
    form_price_placeholder: str = "選填金額，例如 2980 或 39.99"
    form_title_label: str = "課程名稱（必填）："
    form_title_placeholder: str = "輸入完整課程名稱"
    form_tags_label: str = "分類標籤："
    form_tags_placeholder: str = "以逗號分隔多個標籤，例如：插畫, 角色設計, 光影"
    form_cloud_url_label: str = "雲端連結："
    form_cloud_url_placeholder: str = "貼上百度網盤／Google 雲端連結（可直接貼上含提取碼的整段分享文自動拆解）"
    form_cloud_passcode_label: str = "提取碼："
    form_cloud_passcode_placeholder: str = "如百度 4 碼"
    form_archive_pwd_label: str = "解壓密碼："
    form_archive_pwd_placeholder: str = "壓縮檔解壓密碼"
    form_status_row_label: str = "下載與進度："
    form_attr_row_label: str = "字幕與素材："
    form_local_folder_label: str = "本機資料夾："
    form_local_folder_placeholder: str = "選填：已下載課程在本機或外接硬碟的資料夾路徑"
    form_btn_browse_folder: str = "選擇資料夾..."
    form_notes_label: str = "筆記："
    form_notes_placeholder: str = "記錄學習進度、重點摘要、購買帳號或備註..."
    form_image_label: str = "課程封面："
    form_btn_save: str = "儲存"
    form_btn_cancel: str = "取消"
    form_btn_delete: str = "刪除此課程"

    # 網址自動辨識與重複提醒
    url_recognized_coloso_with_instructor: str = "已自動辨識：{site}（推測繪師／講師：{instructor}）"
    url_recognized_site_only: str = "站別：{site}"
    url_non_https_hint: str = "提醒：「開啟課程頁」按鈕僅接受 https:// 網址。"
    web_fetch_loading: str = "正在背景自動讀取網頁標題、繪師、分類與主視覺封面..."
    web_fetch_screenshot_loading: str = "正在以本機瀏覽器擷取乾淨主視覺橫幅截圖..."
    web_fetch_done_og: str = "✓ 已自動辨識網頁資訊並載入官方封面圖"
    web_fetch_done_screenshot: str = "✓ 已自動辨識網頁資訊並擷取主視覺橫幅截圖"
    web_fetch_done_text_only: str = "✓ 已自動辨識網頁標題／繪師（未取得封面圖，可改用「擷取網頁截圖」）"
    web_fetch_failed: str = "無法自動讀取網頁資訊（可能需登入或網站防爬），可手動填寫或按「擷取網頁截圖」"
    web_screenshot_failed: str = "無法擷取網頁截圖（請確認網址正確且本機已安裝 Edge 或 Chrome）。"
    img_ocr_loading: str = "正在離線辨識圖片中的課程標題、繪師與分類..."
    img_ocr_done: str = "✓ 已從圖片辨識文字並自動帶入空白欄位"
    img_ocr_empty: str = "圖片中未偵測到可辨識的課程文字。"
    img_ocr_failed: str = "圖片文字辨識失敗（請確認 Windows 系統已啟用對應語系 OCR）。"
    cloud_share_parsed_hint: str = "✓ 已自動拆解{provider}連結與密碼資訊"
    duplicate_url_warning_header: str = "這門課已經在清單裡了（相同課程網址）："
    duplicate_cloud_warning_header: str = "這組雲端下載連結已經在清單裡了（防重複購買／下載）："
    duplicate_url_item: str = "• {instructor}｜{title}"
    duplicate_url_item_no_instructor: str = "• {title}"

    # 圖片拖放／選擇元件
    img_drop_hint: str = "將圖片拖曳至此處，或使用下方按鈕\n（支援 JPG、PNG、WebP、GIF）"
    img_btn_choose: str = "選擇圖片..."
    img_btn_paste: str = "從剪貼簿貼上"
    img_btn_web_screenshot: str = "擷取網頁截圖"
    img_btn_ocr: str = "辨識圖片文字"
    img_btn_ocr_busy: str = "辨識圖片中..."
    img_btn_remove: str = "移除圖片"
    img_dialog_title: str = "選擇課程封面圖片"
    img_dialog_filter: str = "圖片檔案 (*.jpg *.jpeg *.png *.webp *.gif)"
    img_unsupported_msg: str = "不支援的圖片格式，請選擇 JPG、PNG、WebP 或 GIF 圖片。"
    img_clipboard_empty_msg: str = "剪貼簿中目前沒有圖片。"

    # 網址開啟安全檢查
    url_invalid_scheme_title: str = "無法開啟網址"
    url_invalid_scheme_msg: str = "為了保護系統安全，「開啟課程頁」只接受以 https:// 開頭的網址。"

    # 表單驗證與確認對話框
    validation_title_required_title: str = "請填寫課程名稱"
    validation_title_required_msg: str = "「課程名稱」為必填欄位，請輸入名稱後再儲存。"
    confirm_delete_title: str = "確認刪除課程"
    confirm_delete_msg: str = "確定要刪除「{title}」嗎？\n相關的封面圖片也會一併刪除，此動作無法復原。"

    # 站別名稱（網址解析用）
    site_coloso_kr: str = "韓國站"
    site_coloso_global: str = "國際站"
    site_coloso_jp: str = "日本站"

    # 複製清單與狀態列訊息
    status_course_count: str = "顯示 {shown} / 共 {total} 門課程"
    status_downloaded_part: str = "已下載 {downloaded} 門"
    status_spending_part: str = "花費：{spending}"
    status_copied_list: str = "已將 {count} 門課程複製到剪貼簿"
    status_copied_text: str = "已複製至剪貼簿"
    status_copy_empty: str = "目前篩選結果沒有可複製的課程"
    status_quick_paste_nothing: str = "剪貼簿中沒有可辨識的網址、雲端分享文或圖片"
    status_added: str = "已新增課程：{title}"
    status_updated: str = "已更新課程：{title}"
    status_deleted: str = "已刪除課程：{title}"

    # 備份匯出／匯入
    export_dialog_title: str = "匯出課程收藏簿備份"
    export_dialog_filter: str = "ZIP 備份壓縮檔 (*.zip)"
    export_default_filename: str = "courseshelf-backup-{date}.zip"
    export_success_title: str = "匯出備份完成"
    export_success_msg: str = "已成功匯出 {count} 門課程與圖片至：\n{path}"

    import_dialog_title: str = "選擇要匯入的備份檔"
    import_dialog_filter: str = "ZIP 備份壓縮檔 (*.zip)"
    import_mode_title: str = "匯入備份方式"
    import_mode_prompt: str = "請選擇匯入「{filename}」的方式："
    import_mode_merge_label: str = "合併至現有清單（推薦）"
    import_mode_merge_desc: str = "保留目前的課程，並加入備份中的新課程；若網址相同則自動略過。"
    import_mode_replace_label: str = "全部取代現有清單"
    import_mode_replace_desc: str = "清除目前所有的課程與封面圖片，完全改用備份檔的內容。"
    import_btn_confirm: str = "開始匯入"
    import_btn_cancel: str = "取消"

    import_replace_confirm_title: str = "再次確認：全部取代現有資料"
    import_replace_confirm_msg: str = (
        "你選擇了「全部取代」！\n\n"
        "目前清單中的所有課程（共 {current_count} 門）與封面圖片都會被永久刪除，"
        "並替換成備份檔中的資料。\n\n"
        "確定要繼續執行全部取代嗎？"
    )
    import_success_title: str = "匯入備份完成"
    import_merge_success_msg: str = "合併完成：新增 {imported} 門課程，略過 {skipped} 門重複網址課程。"
    import_replace_success_msg: str = "全部取代完成：共載入 {imported} 門課程。"

    # 設定對話框
    settings_title: str = "設定"
    settings_data_group: str = "資料存放位置"
    settings_data_desc: str = "課程資料庫（courses.db）、封面圖片（images/）與錯誤紀錄檔皆存放於此資料夾："
    settings_btn_open_folder: str = "開啟資料夾"
    settings_appearance_group: str = "外觀主題"
    settings_theme_label: str = "色彩模式："
    settings_theme_system: str = "跟隨系統"
    settings_theme_light: str = "淺色"
    settings_theme_dark: str = "深色"
    settings_btn_close: str = "完成"

    # 錯誤提示對話框
    error_dialog_title: str = "發生錯誤"
    error_generic_header: str = "執行操作時發生未預期的問題，程式已安全攔截此錯誤。"
    error_log_hint: str = "詳細錯誤資訊已寫入紀錄檔：\n{log_path}"
    error_detail_label: str = "錯誤訊息："


S = Strings()
