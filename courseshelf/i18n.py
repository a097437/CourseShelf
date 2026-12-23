"""所有使用者介面文字集中管理模組。

- Strings 的預設值是繁體中文（台灣用語），ENGLISH 是英文，SIMPLIFIED 是簡體中文（大陸用語）。
- 介面一律透過全域 S 取字串；啟動時呼叫 set_language() 切換，S 的欄位會就地換成該語言。
  已經建立的視窗不會自動更新，所以切換語言需要重新啟動程式。
"""

from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Strings:
    # 應用程式基本資訊
    app_title: str = "課程收藏簿"
    about_title: str = "關於課程收藏簿"
    about_body: str = (
        "課程收藏簿（CourseShelf）v{version}\n\n"
        "免費、開源的桌面應用程式，協助整理各平台的已購線上課程清單。\n\n"
        "授權條款：MIT License\n"
        "介面框架：Python、PySide6（Qt 6）、FluentQt"
    )

    # 選單列
    menu_file: str = "檔案(&F)"
    menu_edit: str = "編輯(&E)"
    menu_view: str = "檢視(&V)"
    menu_help: str = "說明(&H)"

    action_add_course: str = "新增課程"
    action_add_course_menu: str = "新增課程(&N)..."
    action_edit_course: str = "編輯選取課程(&E)..."
    action_delete_course: str = "移到回收桶(&D)"
    action_quick_paste: str = "從剪貼簿快速新增(&V)"
    action_copy_list_btn: str = "複製清單"
    action_copy_url_list: str = "複製網址與標題"
    action_copy_cloud_list: str = "複製百度網盤與標題"
    action_copy_url_list_menu: str = "複製清單：網址與標題(&C)"
    action_copy_cloud_list_menu: str = "複製清單：百度網盤與標題(&B)"
    action_copy_selected_btn: str = "複製已選（{count}）"
    action_copy_all_url: str = "複製目前清單：網址與標題"
    action_copy_all_cloud: str = "複製目前清單：百度網盤與標題"
    action_copy_selected_url: str = "複製已勾選（{count} 門）：網址與標題"
    action_copy_selected_cloud: str = "複製已勾選（{count} 門）：百度網盤與標題"
    action_open_copy_picker: str = "挑選課程複製..."
    action_open_copy_picker_menu: str = "挑選課程複製(&P)..."
    btn_check_all_visible: str = "全選本頁"
    btn_clear_checked: str = "清除勾選"
    status_checked_count: str = "已勾選 {count} 門"
    context_check_course: str = "勾選此課程（用於複製清單）"
    context_uncheck_course: str = "取消勾選此課程"

    # 挑選課程複製視窗
    picker_title: str = "挑選課程複製清單"
    picker_hint: str = "勾選要複製的課程，再選擇複製格式。搜尋過濾時，已勾選但被隱藏的課程仍會一併複製。"
    picker_search_placeholder: str = "搜尋課名、繪師、標籤或筆記..."
    picker_check_visible: str = "全選目前顯示"
    picker_check_cloud: str = "只勾選有百度／雲端連結"
    picker_clear: str = "清除全部勾選"
    picker_count: str = "已勾選 {checked} / 共 {total} 門"
    picker_copy_url: str = "複製「網址與標題」"
    picker_copy_cloud: str = "複製「百度網盤與標題」"
    picker_tag_baidu: str = "百度網盤"
    picker_tag_cloud: str = "雲端"
    picker_tag_none: str = "無"
    picker_col_course: str = "課程"
    picker_col_cloud: str = "雲端連結"
    picker_col_cover: str = "封面圖片"
    picker_cover_yes: str = "有"
    picker_cover_no: str = "無"
    picker_check_images: str = "只勾選有封面圖片"
    picker_image_label: str = "圖片："
    picker_image_info: str = "已勾選中有 {with_image} 門有封面圖片"
    copy_image_mode_menu: str = "複製時附上封面圖片"
    copy_image_mode_none: str = "不含圖片（只複製文字）"
    copy_image_mode_embed: str = "圖文一起（貼到 Word、OneNote、Gmail、Notion）"
    copy_image_mode_files: str = "附上圖片檔（貼到資料夾、LINE、Discord）"
    copy_image_mode_none_tip: str = "和原本一樣，只複製文字清單。"
    copy_image_mode_embed_tip: str = (
        "每門課的封面圖會接在標題和連結下面。貼到支援格式文字的地方會圖文並茂，"
        "貼到記事本等純文字的地方則只會貼上文字。"
    )
    copy_image_mode_files_tip: str = (
        "文字之外附上封面圖檔（以「繪師｜課名」命名）。貼到資料夾會得到圖片檔，"
        "貼到聊天軟體會變成附件；只有一張圖時會直接貼成圖片。"
    )
    copy_with_images_suffix: str = "＋圖片"
    status_copied_images_part: str = "，含 {count} 張封面圖片"
    status_copied_images_missing_part: str = "（{count} 門沒有封面圖）"
    action_export_backup: str = "匯出備份(&E)..."
    action_import_backup: str = "匯入備份(&I)..."
    action_settings: str = "設定(&S)..."
    action_quit: str = "結束(&Q)"
    action_view_grid: str = "卡片檢視"
    action_view_list: str = "清單檢視"
    action_view_board: str = "流程看板檢視"
    action_collapse_sidebar: str = "收合側邊欄"
    action_focus_search: str = "搜尋課程(&F)"
    action_check_update: str = "檢查最新版本(&U)..."
    action_about: str = "關於課程收藏簿(&A)"

    # 主視窗上方工具列
    search_placeholder: str = "搜尋課程名稱、繪師／講師、標籤、筆記、路徑或課程大綱（Ctrl+F）..."
    search_short_hint: str = "搜尋課程（Ctrl+F）"
    btn_filter: str = "篩選"
    sort_recent: str = "加入時間"
    sort_instructor: str = "繪師／講師"
    sort_title: str = "課程名稱"
    sort_price: str = "價格"
    filter_download_all: str = "全部下載狀態"
    filter_watch_all: str = "全部觀看進度"
    filter_attr_all: str = "全部字幕／素材"
    filter_attr_any_zh: str = "有中文字幕"
    filter_attr_has_assets: str = "附筆刷／工程檔"
    title_folder_tools: str = "本機資料夾工具"
    title_health: str = "資料庫健檢與清理"
    title_reload: str = "重新載入（F5）"
    title_backup: str = "備份與還原"
    title_help: str = "說明與更新"
    btn_settings: str = "設定"
    tooltip_copy_list: str = "選擇一鍵複製「網址與標題」或「百度網盤與標題」清單"
    tooltip_add_course: str = "新增一門課程（Ctrl+N），或直接按 Ctrl+V 貼上網址／圖片快速新增"

    # 左側標籤欄
    sidebar_clear_tags: str = "清除篩選"
    sidebar_no_tags: str = "尚無標籤"

    # 空狀態（第一次開啟／尚無任何課程）
    empty_welcome_title: str = "歡迎使用「課程收藏簿」"
    empty_welcome_body: str = (
        "把不同平台的課程、連結與學習進度整理在一起。\n\n"
        "按 Ctrl+N 新增課程，或用 Ctrl+V 貼上課程網址或封面。"
        "已有收藏簿的話，可以匯入 .zip 備份檔。"
    )
    empty_btn_add_first: str = "＋ 新增第一門課程"
    empty_btn_import: str = "匯入備份檔..."

    # 篩選無結果狀態
    no_match_title: str = "找不到符合條件的課程"
    no_match_body: str = "請嘗試調整搜尋關鍵字，或清除左側選取的標籤篩選條件。"
    no_match_clear_btn: str = "清除搜尋與標籤篩選"

    # 課程卡片與清單列
    card_no_instructor: str = "未填寫繪師／講師"
    context_open_detail: str = "檢視詳細資訊"
    context_open_url: str = "在瀏覽器開啟課程頁"
    context_open_cloud: str = "開啟雲端下載連結"
    context_open_local_folder: str = "開啟本機課程資料夾"
    context_copy_passcode: str = "複製提取碼（{code}）"
    context_copy_archive_pwd: str = "複製解壓密碼"
    context_copy_single_url_title: str = "複製此課「網址與標題」"
    context_copy_single_cloud_title: str = "複製此課「百度網盤與標題」"
    context_mark_watch: str = "標記觀看進度"
    context_mark_download: str = "標記下載狀態"
    context_edit: str = "編輯課程（Ctrl+E）"
    context_delete: str = "移到回收桶（Delete）"

    # 狀態與屬性名稱
    dl_not_downloaded: str = "未下載"
    dl_downloading: str = "下載中"
    dl_pending_extract: str = "待解壓整理"
    dl_pending_upload: str = "待上傳雲端"
    dl_uploaded_cloud: str = "已上傳個人雲端"
    dl_archived_hdd: str = "已歸檔硬碟"
    dl_dual_backup: str = "雲端＋硬碟雙備份"
    dl_short_pending_extract: str = "待解壓"
    dl_short_pending_upload: str = "待上傳"
    dl_short_uploaded_cloud: str = "已上雲"
    dl_short_archived_hdd: str = "已歸檔"
    dl_short_dual_backup: str = "雙備份"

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
    detail_folder_missing_title: str = "找不到本機資料夾"
    detail_folder_missing_msg: str = "目前找不到以下資料夾，請確認路徑是否正確，或外接硬碟是否已連接：\n\n{path}"
    detail_no_url: str = "未填寫網址"

    # 新增／編輯對話框
    form_add_title: str = "新增課程"
    form_edit_title: str = "編輯課程"
    form_url_label: str = "課程網址："
    form_url_placeholder: str = "貼上課程網頁網址，自動帶入名稱與封面"
    form_btn_fetch_web: str = "自動辨識"
    form_btn_fetch_web_busy: str = "辨識中..."
    form_instructor_label: str = "繪師／講師："
    form_instructor_placeholder: str = "輸入繪師、講師或創作者名稱"
    form_price_label: str = "購買價格："
    form_currency_name: str = "幣別"
    form_price_placeholder: str = "選填金額，例如 2980 或 39.99"
    form_title_label: str = "課程名稱（必填）："
    form_title_placeholder: str = "輸入完整課程名稱"
    form_tags_label: str = "分類標籤："
    form_tags_placeholder: str = "以逗號分隔多個標籤，例如：插畫, 角色設計, 光影"
    form_cloud_url_label: str = "雲端連結："
    form_cloud_url_placeholder: str = "貼上連結，或含提取碼的整段分享文字"
    form_cloud_passcode_label: str = "提取碼："
    form_cloud_passcode_placeholder: str = "如百度 4 碼"
    form_archive_pwd_label: str = "解壓密碼："
    form_archive_pwd_placeholder: str = "壓縮檔解壓密碼"
    form_status_row_label: str = "下載與進度："
    form_attr_row_label: str = "字幕與素材："
    form_local_folder_label: str = "本機資料夾："
    form_local_folder_placeholder: str = "選填，已下載課程的資料夾位置"
    form_btn_browse_folder: str = "選擇資料夾..."
    form_notes_label: str = "筆記："
    form_notes_placeholder: str = "記錄學習進度、重點摘要、購買帳號或備註..."
    form_image_label: str = "課程封面："
    form_btn_save: str = "儲存"
    form_btn_cancel: str = "取消"
    form_btn_delete: str = "移到回收桶"

    # 網址自動辨識與重複提醒
    url_recognized_coloso_with_instructor: str = "已自動辨識：{site}（推測繪師／講師：{instructor}）"
    url_recognized_site_only: str = "站別：{site}"
    url_non_https_hint: str = "提醒：「開啟課程頁」按鈕僅接受 https:// 網址。"
    web_fetch_loading: str = "正在背景自動讀取網頁標題、繪師、分類與主視覺封面..."
    web_fetch_screenshot_loading: str = "正在以本機瀏覽器擷取乾淨主視覺橫幅截圖..."
    web_fetch_done_og: str = "✓ 已自動辨識網頁資訊並載入官方封面圖"
    web_fetch_done_screenshot: str = "✓ 已自動辨識網頁資訊並擷取主視覺橫幅截圖"
    web_fetch_done_text_only: str = "✓ 已自動辨識網頁標題／繪師（未取得封面圖，可改用「擷取網頁截圖」）"
    web_fetch_failed: str = "無法自動讀取網頁資訊（可能需登入或網站防爬），可改用「找課程」打開這一頁再加入收藏，或手動填寫"
    web_screenshot_failed: str = "無法擷取網頁截圖（請確認網址正確且本機已安裝 Edge 或 Chrome）。"
    web_fetch_list_page: str = "這是列出很多門課的分類頁，請點進其中一門課，再貼上那一頁的網址"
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
    img_drop_hint: str = "可以把圖片拖到這裡"
    img_btn_options: str = "更換與下載封面"
    img_btn_choose: str = "選擇圖片..."
    img_btn_paste: str = "從剪貼簿貼上"
    img_btn_web_screenshot: str = "擷取網頁截圖"
    img_btn_ocr: str = "辨識圖片文字"
    img_btn_ocr_busy: str = "辨識圖片中..."
    img_btn_remove: str = "移除圖片"
    img_btn_download: str = "下載圖片..."
    img_btn_download_tip: str = "把目前的封面圖片存到電腦"
    img_download_title: str = "下載圖片"
    img_download_done: str = "✓ 已下載到：{path}"
    img_download_failed: str = "無法儲存圖片：{error}"
    img_download_missing: str = "找不到可以下載的圖片，請重新擷取網頁截圖或選擇圖片。"
    img_dialog_title: str = "選擇課程封面圖片"
    img_dialog_filter: str = "圖片檔案 (*.jpg *.jpeg *.png *.webp *.gif)"
    img_unsupported_msg: str = "不支援的圖片格式，請選擇 JPG、PNG、WebP 或 GIF 圖片。"
    img_clipboard_empty_msg: str = "剪貼簿中目前沒有圖片。"

    # 網址開啟安全檢查
    url_invalid_scheme_title: str = "無法開啟網址"
    url_invalid_scheme_msg: str = "為了保護系統安全，「開啟課程頁」只接受以 https:// 開頭的網址。"

    # 表單驗證與確認對話框
    validation_title_required: str = "請先填寫課程名稱，再按「儲存」。"
    form_discard_title: str = "修改還沒有儲存"
    form_discard_msg: str = "現在關閉，剛才修改的內容不會保留。"
    form_discard_action: str = "不儲存"
    form_discard_cancel: str = "繼續編輯"
    confirm_delete_title: str = "永久刪除課程"
    confirm_delete_msg: str = "確定要永久刪除「{title}」嗎？\n收藏紀錄與封面圖片會一起刪除，硬碟和雲端上的課程檔案不會更動。此動作無法復原。"

    # 站別名稱（網址解析用）
    site_coloso_kr: str = "韓國站"
    site_coloso_global: str = "國際站"
    site_coloso_jp: str = "日本站"

    # 複製清單與狀態列訊息
    copy_no_url: str = "（無網址）"
    copy_no_cloud_url: str = "（無雲端連結）"
    copy_passcode_part: str = "提取碼：{code}"
    copy_archive_pwd_part: str = "解壓密碼：{pwd}"
    status_course_count: str = "顯示 {shown} / 共 {total} 門課程"
    status_downloaded_part: str = "已下載 {downloaded} 門"
    status_spending_part: str = "花費：{spending}"
    status_copied_url_list: str = "已將 {count} 門課程（網址與標題）複製到剪貼簿"
    status_copied_cloud_list: str = "已將 {count} 門課程（百度網盤與標題）複製到剪貼簿"
    status_copied_text: str = "已複製至剪貼簿"
    action_copy_cover: str = "複製封面圖片"
    status_copied_cover: str = "✓ 已複製封面圖片，可以貼到其他程式"
    status_no_cover: str = "這門課沒有可以複製的封面圖片"
    cover_copy_tip: str = "按右鍵可以複製圖片"
    status_copy_empty: str = "目前篩選結果沒有可複製的課程"
    status_quick_paste_nothing: str = "剪貼簿中沒有可辨識的網址、雲端分享文或圖片"
    status_added: str = "已新增課程：{title}"
    status_updated: str = "已更新課程：{title}"
    status_deleted: str = "已移到回收桶：{title}（可從左側「回收桶」還原）"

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
    import_replace_action: str = "全部取代"
    import_replace_confirm_msg: str = (
        "你選擇了「全部取代」！\n\n"
        "目前清單中的所有課程（共 {current_count} 門）與封面圖片都會被永久刪除，"
        "並替換成備份檔中的資料。\n"
        "（取代前會自動在資料夾的 backups 內留一份保險備份。）\n\n"
        "確定要繼續執行全部取代嗎？"
    )
    import_success_title: str = "匯入備份完成"
    import_merge_success_msg: str = "合併完成：新增 {imported} 門課程，略過 {skipped} 門重複網址課程。"
    import_replace_success_msg: str = "全部取代完成：共載入 {imported} 門課程。"

    # 設定對話框
    settings_title: str = "設定"
    settings_nav_name: str = "設定分類"
    settings_general_group: str = "一般"
    settings_data_title: str = "資料存放位置"
    settings_data_desc: str = (
        "課程資料庫（courses.db）、封面圖片（images/）與自動備份（backups/）皆獨立存放於此資料夾，"
        "升級安裝新版本時會自動完整保留，不會遺失任何資料。"
    )
    settings_btn_open_folder: str = "開啟資料夾"
    settings_btn_open_backups: str = "開啟自動備份"
    settings_appearance_group: str = "外觀"
    settings_theme_label: str = "色彩模式"
    settings_theme_system: str = "跟隨系統"
    settings_theme_light: str = "淺色"
    settings_theme_dark: str = "深色"
    settings_theme_high_contrast: str = "高對比"
    settings_family_label: str = "主題色系"
    settings_family_default: str = "圖示藍（預設）"
    settings_family_morandi_blue: str = "莫蘭迪・霧藍"
    settings_family_morandi_sage: str = "莫蘭迪・鼠尾草綠"
    settings_family_morandi_rose: str = "莫蘭迪・乾燥玫瑰"
    settings_family_morandi_mauve: str = "莫蘭迪・藕紫"
    settings_family_morandi_oat: str = "莫蘭迪・燕麥奶茶"
    settings_family_high_contrast_note: str = "高對比模式使用固定配色，不套用主題色系。"
    settings_material_label: str = "視窗材質"
    settings_material_solid: str = "實色（預設）"
    settings_material_mica: str = "柔和玻璃"
    settings_material_acrylic: str = "清透玻璃"
    settings_material_desc: str = "「柔和玻璃」透出桌布的色調，「清透玻璃」透出視窗後面的畫面。"
    settings_material_unsupported: str = "玻璃效果需要 Windows 11 22H2 以上的版本，這台電腦維持實色。"
    settings_material_high_contrast_note: str = "高對比模式固定使用實色。"
    settings_material_windows_off: str = "Windows 的透明效果關著，先顯示實色。打開下面的開關就會變成玻璃。"
    settings_material_paused: str = "省電模式與遠端桌面時，Windows 不提供透明效果，所以先顯示實色，結束後會自己恢復。"
    settings_transparency_label: str = "透明程度"
    settings_transparency_desc: str = "{percent}%。越右邊越透明，最透明時文字仍然清楚。"
    settings_transparency_off: str = "要選玻璃材質，而且看得到玻璃，才能調整。"
    settings_windows_transparency_label: str = "Windows 透明效果"
    settings_windows_transparency_desc: str = "打開才看得到玻璃。工作列與其他視窗也會一起改變。"
    settings_motion_label: str = "動畫效果"
    settings_motion_on: str = "開啟（預設）"
    settings_motion_system: str = "跟隨 Windows"
    settings_motion_off: str = "關閉"
    settings_motion_desc: str = "視窗、選單與面板打開、關閉和切換時，會平順地過場。"
    settings_motion_system_off: str = "Windows 的「動畫效果」目前是關閉的，所以不會播放動畫。"
    settings_update_group: str = "關於與更新"
    settings_current_version_label: str = "目前版本：v{version}"
    settings_auto_check_checkbox: str = "啟動程式時自動在背景檢查新版本"
    settings_privacy_title: str = "隱私權政策"
    settings_privacy_desc: str = "哪些資料存在你的電腦，登入 Google 後會用到哪些資料。"
    settings_privacy_url: str = "https://a097437.github.io/CourseShelf/privacy.html"
    settings_btn_check_now: str = "立即檢查最新版本"
    settings_btn_close: str = "完成"

    # 版本檢查與一鍵升級
    update_checking_status: str = "正在連線檢查 GitHub 最新版本..."
    update_up_to_date_title: str = "已是最新版本"
    update_up_to_date_msg: str = "您目前使用的已經是最新版本（v{version}）！"
    update_check_failed_title: str = "無法檢查更新"
    update_check_failed_msg: str = (
        "目前無法連線至 GitHub 檢查最新版本：\n{error}\n\n"
        "是否要直接用瀏覽器開啟 GitHub Releases 頁面查看？"
    )
    update_dialog_title: str = "軟體更新"
    update_dialog_header: str = "發現新版本 v{latest}"
    update_dialog_current: str = "目前使用的是 v{current}"
    update_dialog_safety_note: str = "更新前會先自動備份課程與封面，更新後所有資料都會保留。"
    update_dialog_notes_label: str = "更新內容"
    update_dialog_notes_empty: str = "這個版本沒有附上更新內容，可以到 GitHub 查看。"
    update_btn_install_now: str = "立即更新"
    update_btn_skip: str = "略過此版"
    update_btn_skip_tip: str = "不再提醒這一版，等到有更新的版本才會再通知"
    update_skipped_status: str = "已略過 v{latest}。之後想更新，可以從「更多 → 說明」檢查最新版本"
    update_btn_open_release: str = "前往 GitHub 下載頁"
    update_btn_later: str = "稍後再說"
    update_progress_backup: str = "正在建立更新前自動保護備份..."
    update_progress_downloading: str = "正在下載新版安裝程式... {percent}%（{downloaded_mb:.1f} / {total_mb:.1f} MB）"
    update_progress_downloading_unknown: str = "正在下載新版安裝程式...（已下載 {downloaded_mb:.1f} MB）"
    update_progress_launching: str = "下載與校驗完成！已建立資料備份，正在啟動安裝精靈..."
    update_download_failed_title: str = "下載更新失敗"
    update_download_failed_msg: str = (
        "自動下載新版安裝檔時發生問題：\n{error}\n\n"
        "您的現有資料未受任何影響。是否改用瀏覽器開啟 GitHub 下載頁手動下載？"
    )

    # 錯誤提示對話框
    error_dialog_title: str = "發生錯誤"
    error_generic_header: str = "執行操作時發生未預期的問題，程式已安全攔截此錯誤。"
    error_log_hint: str = "詳細錯誤資訊已寫入紀錄檔：\n{log_path}"
    error_detail_label: str = "錯誤訊息："

    # ------------------------------------------------------------------
    # v1.4 介面（右側詳細面板、左側導覽、批次操作、新欄位）
    # 這一區的每個欄位在下方 ENGLISH 字典都有對應英文。
    # ------------------------------------------------------------------
    seg_view_grid: str = "卡片"
    seg_view_list: str = "清單"
    btn_toggle_drawer: str = "詳細面板"
    tooltip_toggle_drawer: str = "顯示或收合右側詳細面板（Ctrl+I）"
    action_toggle_drawer: str = "顯示詳細面板(&D)"

    nav_section_quick: str = "快速檢視"
    nav_section_media: str = "歸檔位置"
    nav_section_tags: str = "分類標籤"
    nav_all: str = "全部課程"
    nav_board: str = "流程看板"
    nav_board_tip: str = "依保存進度分成五欄，拖曳課程就能改狀態"
    nav_browser: str = "找課程"
    nav_browser_tip: str = "在程式裡搜尋課程網站，看到喜歡的就加入收藏"
    action_view_browser: str = "找課程"
    browser_title: str = "想找什麼課程？"
    browser_intro: str = "搜尋課程網站，找到喜歡的就直接加入收藏。"
    browser_search_hint: str = "輸入關鍵字，或貼上網址"
    browser_search: str = "搜尋"
    browser_sites: str = "搜尋哪個網站"
    browser_words: str = "常用關鍵字"
    browser_word_tip: str = "搜尋「{word}」"
    browser_local_note: str = "登入狀態與瀏覽紀錄只存在這台電腦。"
    browser_site_google: str = "Google"
    fmt_browser_site: str = "{site} {area}"
    browser_site_tip: str = "換個網站找同樣的關鍵字"
    browser_address: str = "網址或關鍵字"
    browser_back: str = "上一頁"
    browser_forward: str = "下一頁"
    browser_reload: str = "重新整理"
    browser_stop: str = "停止載入"
    browser_home: str = "回到搜尋頁"
    browser_page: str = "網頁內容"
    browser_translate: str = "翻譯"
    browser_translate_tip: str = "用 Google 翻譯顯示這個網站，下次也會記得。網址和網頁內容會傳給 Google，翻譯時不能登入網站"
    browser_translate_same: str = "這個網站本來就是中文，不需要翻譯"
    browser_translate_search: str = "這個網站的搜尋結果翻譯後會是空的，請打開課程後再翻譯"
    browser_original_tip: str = "顯示原本的網頁"
    browser_add: str = "加入收藏"
    browser_add_tip: str = "用這一頁的網址新增課程"
    browser_add_list_tip: str = "先點進一門課程，再按這裡加入"
    browser_add_wishlist: str = "加入願望清單"
    browser_saved: str = "已收藏"
    browser_saved_tip: str = "收藏簿裡已經有「{title}」，按一下查看"
    browser_more: str = "更多瀏覽選項"
    browser_open_outside: str = "用我的瀏覽器開啟"
    browser_copy_address: str = "複製網址"
    browser_address_copied: str = "已複製網址"
    browser_clear: str = "清除瀏覽資料…"
    browser_clear_title: str = "清除瀏覽資料？"
    browser_clear_body: str = "會登出你在「找課程」裡登入的網站，並刪除瀏覽紀錄與暫存檔。收藏的課程不受影響。"
    browser_clear_btn: str = "清除"
    browser_cleared: str = "已清除瀏覽資料"
    browser_clear_failed: str = "現在無法清除，請重新啟動程式後再試一次"
    browser_korean: str = "韓文"
    browser_japanese: str = "日文"
    browser_english: str = "英文"
    browser_chinese: str = "中文"
    browser_word_changed: str = "已改用{language}「{words}」搜尋"
    browser_word_missing: str = "{site} 要用{language}關鍵字才找得到，請改用{language}，或回到搜尋頁點常用關鍵字。"
    browser_resume: str = "回到剛才的網頁"
    browser_unavailable: str = "這台電腦的內建瀏覽器無法使用，所以改用你平常的瀏覽器開啟。"
    browser_crashed: str = "網頁突然停止運作"
    browser_crashed_body: str = "收藏的課程不受影響，重新載入就能繼續。"
    browser_retry: str = "重新載入"
    nav_collapse: str = "收合側邊欄（Ctrl+B）"
    nav_expand: str = "展開側邊欄（Ctrl+B）"
    nav_wishlist: str = "願望清單"
    nav_expiring: str = "連結快過期"
    nav_pending_work: str = "待整理"
    nav_needs_refill: str = "待補檔"
    nav_cloud: str = "個人雲端"
    nav_wishlist_tip: str = "想買但還沒買的課程，不計入花費與已下載統計"
    nav_expiring_tip: str = "來源連結 3 天內到期或已過期、而且還沒下載完成的課程"
    nav_pending_work_tip: str = "已下載，但還沒解壓、整理或上傳的課程"
    nav_needs_refill_tip: str = "連載待補檔、缺字幕或檔案損毀的課程"
    nav_cloud_tip: str = "已上傳個人雲端，或填了個人歸檔連結的課程"
    nav_media_all: str = "全部位置"
    nav_media_empty: str = "還沒有課程設定歸檔硬碟"
    nav_tags_hint: str = "點標籤篩選，可多選"

    drawer_empty_title: str = "尚未選取課程"
    drawer_empty_body: str = "點一下課程，詳細資料會顯示在這裡。\n按兩下或 Ctrl+E 可編輯。"
    drawer_collapse_tip: str = "收合詳細面板"
    drawer_section_links: str = "連結"
    drawer_section_local: str = "本機與歸檔"
    drawer_section_notes: str = "筆記"
    drawer_source_link: str = "課程頁"
    drawer_cloud_link: str = "來源雲端"
    drawer_archive_link: str = "個人歸檔"
    drawer_resource_unnamed: str = "資源 {n}"
    drawer_passcode: str = "提取碼 {code}"
    drawer_btn_open: str = "開啟"
    drawer_btn_copy: str = "複製"
    drawer_btn_copy_passcode: str = "複製提取碼"
    drawer_btn_copy_archive_pwd: str = "複製解壓密碼"
    drawer_btn_open_folder: str = "開啟資料夾"
    drawer_copied: str = "已複製"
    drawer_folder_scan: str = "{size} · {videos} 部影片"
    drawer_folder_archives: str = "資料夾裡還有未清理的壓縮檔"
    drawer_folder_not_scanned: str = "尚未掃描資料夾內容"
    drawer_media_label: str = "歸檔硬碟"
    drawer_volume: str = "磁碟區"
    drawer_channel: str = "管道"
    drawer_date: str = "日期"
    drawer_price: str = "價格"
    drawer_expiry_expired: str = "來源連結已於 {date} 過期"
    drawer_expiry_soon: str = "來源連結 {date} 到期（剩 {days} 天），請盡快下載"
    drawer_expiry_today: str = "來源連結今天（{date}）到期，請盡快下載"
    drawer_expiry_set: str = "來源連結到期日：{date}"
    drawer_btn_edit: str = "編輯"
    drawer_no_notes: str = "沒有筆記"
    drawer_section_outline: str = "課程介紹與大綱"
    drawer_outline_show: str = "展開"
    drawer_outline_hide: str = "收合"
    drawer_outline_show_name: str = "展開課程介紹與大綱"
    drawer_outline_hide_name: str = "收合課程介紹與大綱"
    drawer_outline_none: str = "還沒有快照。編輯課程時可以從網址擷取，或自己貼上。"
    drawer_outline_copy: str = "複製純文字"
    drawer_outline_description: str = "課程介紹"
    drawer_outline_syllabus: str = "章節大綱"
    drawer_outline_match: str = "大綱中符合「{keyword}」的內容："
    drawer_open_url_disabled_tip: str = "只能開啟 https:// 開頭的網址"

    integrity_unknown: str = "未確認"
    integrity_verified: str = "完整已驗檔"
    integrity_ongoing: str = "連載待補檔"
    integrity_defective: str = "缺字幕／檔案損毀"
    ownership_owned: str = "已購買"
    ownership_wishlist: str = "願望清單"

    card_expired: str = "連結已過期"
    card_expires_in: str = "剩 {days} 天"
    card_expires_today: str = "今天到期"
    card_folder_info: str = "{size} · {videos} 部影片"
    card_folder_archives: str = "有壓縮檔未清"
    qa_open_url: str = "開啟課程頁"
    qa_open_folder: str = "開啟本機資料夾"
    qa_copy_code: str = "複製提取碼"
    qa_edit: str = "編輯"
    qa_next_step: str = "移到下一步：{lane}"

    batch_select_all: str = "全選本頁"
    batch_clear: str = "取消全選"
    batch_set_status: str = "下載狀態"
    batch_add_tags: str = "加標籤…"
    batch_organize: str = "整理"
    batch_move_owned: str = "移到已購買"
    batch_move_wishlist: str = "移到願望清單"
    batch_delete: str = "移到回收桶"
    batch_tags_title: str = "批次加標籤"
    batch_tags_action: str = "加上標籤"
    batch_tags_prompt: str = "要加到 {count} 門課程的標籤（以逗號分隔）："
    batch_delete_title: str = "移到回收桶"
    batch_delete_msg: str = "要把已勾選的 {count} 門課程移到回收桶嗎？\n之後可以從左側「回收桶」還原。"
    status_batch_updated: str = "已更新 {count} 門課程"
    status_batch_deleted: str = "已把 {count} 門課程移到回收桶"

    form_section_basic: str = "基本資料"
    form_section_cloud: str = "雲端下載"
    form_section_files: str = "檔案與備份"
    form_section_purchase: str = "購買與狀態"
    form_section_notes: str = "筆記與大綱"
    form_nav_name: str = "課程資料分類"
    form_description_label: str = "課程介紹："
    form_description_placeholder: str = "自動辨識時會一併擷取，也可以自己貼上..."
    form_syllabus_label: str = "章節大綱："
    form_syllabus_placeholder: str = "章節目錄或課表，每行一項..."
    form_btn_fetch_outline: str = "重新從網址擷取"
    form_btn_fetch_outline_busy: str = "擷取中..."
    form_btn_fetch_outline_tip: str = "從課程網址重新讀取課程介紹與章節大綱"
    outline_hint: str = "存成純文字，網頁下架後仍能查閱與搜尋。"
    outline_captured_at: str = "擷取於 {date}"
    outline_need_url: str = "請先填寫課程網址。"
    outline_loading: str = "正在背景讀取課程介紹與大綱..."
    outline_done: str = "已擷取，按「儲存」後才會保留。"
    outline_done_no_syllabus: str = "只找到課程介紹，沒有找到章節大綱。可以自己貼上。"
    outline_not_found: str = "沒有找到課程介紹或大綱（網頁可能已下架或需要登入）。原本的內容沒有變動。"
    outline_same: str = "內容和網頁上的相同。"
    outline_kept: str = "已保留原本的內容。"
    outline_overwrite_title: str = "用網頁內容覆蓋嗎？"
    outline_overwrite_msg: str = "網頁上的內容和目前的不同。覆蓋後，原本的課程介紹與大綱會被取代。"
    outline_overwrite_action: str = "覆蓋"
    form_archive_url_label: str = "個人歸檔："
    form_archive_url_placeholder: str = "自己備份的位置，例如 Google 雲端連結"
    form_expires_label: str = "連結到期："
    form_date_unset: str = "未設定"
    form_btn_clear_date: str = "清除"
    form_resources_label: str = "額外資源："
    form_resources_hint: str = "例如筆刷包、字幕補丁或第二個分享連結。貼上整段分享文字會自動拆出提取碼。"
    res_col_label: str = "名稱"
    res_col_url: str = "連結"
    res_col_passcode: str = "提取碼"
    res_col_archive: str = "解壓密碼"
    form_btn_add_resource: str = "＋ 新增資源"
    form_btn_remove_resource: str = "移除選取"
    res_empty: str = "還沒有額外資源"
    form_ownership_label: str = "擁有狀態："
    form_channel_label: str = "購買管道："
    form_channel_placeholder: str = "例如 官方、淘寶 A 店、團購"
    form_purchase_date_label: str = "購買日期："
    form_integrity_label: str = "檔案完整性："
    form_media_label: str = "歸檔硬碟："
    form_media_placeholder: str = "例如 HDD-01"

    # ---- v1.4 階段 3：本機資料夾工具 ----
    menu_tools: str = "工具"
    action_scan_all_folders: str = "掃描所有本機資料夾"
    action_scan_checked_folders: str = "掃描已勾選課程的資料夾"
    action_relocate_folders: str = "重新尋找搬移過的資料夾"
    action_rename_folders: str = "依範本重新命名資料夾…"
    action_extract_archives: str = "解壓縮資料夾內的壓縮檔…"
    action_view_tree: str = "檢視目錄樹"
    context_folder_menu: str = "本機資料夾"
    context_scan_folder: str = "掃描資料夾"
    batch_folder: str = "本機資料夾"
    scan_progress: str = "正在掃描資料夾 {done}/{total}：{title}"
    scan_btn_cancel: str = "取消"
    scan_done: str = "掃描完成：{ok} 個資料夾，{relocated} 個已更新位置，{failed} 個找不到"
    scan_cancelled: str = "已取消掃描"
    scan_none: str = "沒有設定本機資料夾的課程"
    scan_busy: str = "正在掃描中，請等目前的掃描結束"
    scan_relocated_one: str = "資料夾換了位置，已更新為：{path}"
    folder_drive_offline_title: str = "外接硬碟未接上"
    folder_drive_offline_msg: str = "這個資料夾在硬碟「{label}」上，目前沒有接上。\n\n請接上硬碟後再試一次。\n\n{path}"
    folder_unknown_drive: str = "（未命名硬碟）"
    drawer_btn_scan: str = "掃描"
    drawer_btn_rename: str = "改名"
    drawer_btn_extract: str = "解壓"
    drawer_btn_tree: str = "目錄樹"
    drawer_scanned_at: str = "掃描於 {date}"
    drawer_volume_serial: str = "硬碟序號 {serial}"
    tree_title: str = "目錄樹：{title}"
    tree_filter_placeholder: str = "篩選檔名…"
    tree_empty: str = "還沒有目錄樹，請先掃描資料夾。"
    tree_summary: str = "{size} · {videos} 部影片 · 掃描於 {date}（硬碟沒接上時也能查看）"
    tree_btn_copy: str = "複製目錄樹"
    tree_btn_close: str = "關閉"
    rename_title: str = "依範本重新命名資料夾"
    rename_template_label: str = "命名範本："
    rename_fields_hint: str = "可用欄位：{instructor} 講師、{title} 課程名稱、{platform} 平台、{channel} 購買管道、{purchase_date} 購買日期、{year} 年份、{media} 歸檔硬碟、{id} 編號"
    rename_col_course: str = "課程"
    rename_col_old: str = "目前名稱"
    rename_col_new: str = "新名稱"
    rename_status_unchanged: str = "不用改"
    rename_status_missing: str = "找不到資料夾"
    rename_status_conflict: str = "同名資料夾已存在，加上編號"
    rename_status_no_folder: str = "沒有設定資料夾"
    rename_summary: str = "會重新命名 {count} 個資料夾"
    rename_btn_apply: str = "重新命名"
    rename_btn_cancel: str = "取消"
    rename_failed: str = "以下資料夾無法改名（可能正被其他程式開啟）：\n\n{items}"
    rename_done: str = "已重新命名 {count} 個資料夾"
    extract_title: str = "解壓縮：{title}"
    extract_tool_label: str = "解壓程式："
    extract_password_label: str = "解壓密碼："
    extract_dest_label: str = "解壓到："
    extract_dest_here: str = "壓縮檔所在的資料夾"
    extract_dest_subfolder: str = "與壓縮檔同名的子資料夾"
    extract_recursive: str = "包含子資料夾裡的壓縮檔"
    extract_trash_after: str = "全部成功後，把壓縮檔移到資源回收筒"
    extract_advance_status: str = "完成後把下載狀態改成「{status}」"
    extract_files_label: str = "要解壓的檔案（分卷只列第一卷）："
    extract_no_archives: str = "這個資料夾裡沒有 .zip、.rar 或 .7z 壓縮檔。"
    extract_no_tool: str = "找不到 7-Zip 或 Bandizip。請先安裝其中一個，或在「設定 → 課程資料夾」指定 7z.exe／bz.exe 的位置。"
    extract_btn_start: str = "開始解壓"
    extract_btn_stop: str = "停止"
    extract_btn_close: str = "關閉"
    extract_running: str = "正在解壓 {index}/{total}：{name}"
    extract_wrong_password: str = "密碼錯誤：{name}\n請確認解壓密碼後再試一次。"
    extract_failed: str = "解壓失敗：{name}"
    extract_all_done: str = "全部解壓完成（{count} 個）"
    extract_partial: str = "完成 {ok} 個，失敗 {failed} 個"
    extract_stopped: str = "已停止"
    extract_trashed: str = "已把 {count} 個壓縮檔移到資源回收筒"
    settings_folder_group: str = "課程資料夾"
    settings_template_label: str = "資料夾命名範本"
    settings_extractor_label: str = "解壓程式"
    settings_extractor_auto: str = "自動偵測"
    settings_extractor_browse: str = "選擇…"
    settings_extractor_found: str = "已找到：{name}（{path}）"
    settings_extractor_missing: str = "沒有找到 7-Zip 或 Bandizip"
    settings_extractor_filter: str = "解壓程式 (7z.exe bz.exe 7za.exe)"
    action_upload_rclone: str = "以 Rclone 上傳到個人雲端…"
    action_copy_rclone_command: str = "複製 rclone 上傳指令"
    action_show_upload_log: str = "上傳進度與日誌"
    drawer_btn_upload: str = "上傳雲端"
    drawer_btn_rclone_cmd: str = "複製上傳指令"
    upload_title: str = "以 Rclone 上傳到個人雲端"
    upload_exe_label: str = "rclone："
    upload_remote_label: str = "遠端目標："
    upload_extra_label: str = "額外參數："
    upload_remote_invalid: str = "請填入 rclone 遠端目標，格式為「遠端名稱:路徑」，例如 gdrive:Courses/"
    upload_col_course: str = "課程"
    upload_col_folder: str = "本機資料夾"
    upload_col_dest: str = "上傳到"
    upload_col_state: str = "狀態"
    upload_dry_run: str = "先試跑（--dry-run，只列出會傳哪些檔案，不實際上傳）"
    upload_update_status: str = "完成後把下載狀態改成「已上傳個人雲端」（已歸檔硬碟的改成「雲端＋硬碟雙備份」）"
    upload_backfill: str = "完成後把遠端路徑填入「個人雲端歸檔連結」"
    upload_backfill_tip: str = "已經填了 https 分享連結的課程不會被覆蓋"
    upload_command_label: str = "對應的 rclone 指令（可複製到終端機自己執行）："
    upload_btn_copy_command: str = "複製指令"
    upload_btn_cancel: str = "取消"
    upload_btn_start: str = "開始上傳"
    upload_btn_dry_run: str = "開始試跑"
    upload_btn_log: str = "日誌"
    upload_btn_stop: str = "停止"
    upload_btn_stop_all: str = "停止全部"
    upload_btn_clear_finished: str = "清除已完成"
    upload_btn_copy_log: str = "複製日誌"
    upload_btn_close: str = "關閉"
    upload_log_title: str = "上傳進度與日誌"
    upload_idle: str = "目前沒有進行中的上傳"
    upload_state_queued: str = "等待中"
    upload_state_running: str = "上傳中 {percent}%"
    upload_state_ok: str = "完成"
    upload_state_dry_ok: str = "試跑完成"
    upload_state_cancelled: str = "已取消"
    upload_state_failed: str = "失敗"
    upload_eta: str = "剩 {eta}"
    upload_status_running: str = "上傳 {index}/{total}：{title}"
    upload_log_start: str = "▶ 開始上傳「{title}」→ {dest}"
    upload_log_dry_suffix: str = "（試跑）"
    upload_log_ok: str = "✔ 「{title}」完成"
    upload_log_cancelled: str = "■ 「{title}」已取消"
    upload_log_failed: str = "✖ 「{title}」失敗：{message}"
    upload_failed_start: str = "無法啟動 rclone，請確認設定裡的路徑"
    upload_failed_crash: str = "rclone 意外結束"
    upload_queued: str = "已加入上傳佇列：{count} 門課程"
    upload_already_queued: str = "這些課程已經在上傳佇列裡"
    upload_all_done: str = "上傳結束：完成 {ok}，失敗 {failed}，取消 {cancelled}"
    upload_quit_title: str = "上傳仍在進行"
    upload_quit_yes: str = "中斷並結束"
    upload_quit_no: str = "繼續上傳"
    upload_quit_msg: str = "還有 {count} 門課程正在上傳或等待上傳。\n\n現在結束會中斷上傳；下次再上傳時，會略過已經傳完的檔案。\n\n確定要結束嗎？"
    rclone_command_copied: str = "已複製 {count} 行 rclone 指令"
    rclone_remote_missing_title: str = "尚未設定遠端目標"
    rclone_remote_missing_msg: str = "請先在「設定 → 雲端上傳」填入 Rclone 的預設遠端目標，例如 gdrive:Courses/。"
    rclone_missing_title: str = "找不到 rclone"
    rclone_missing_msg: str = "上傳到個人雲端需要 rclone，這台電腦上沒有找到。\n\n可以從 rclone 官網下載，或在終端機執行：\nwinget install Rclone.Rclone\n\n安裝後先執行 rclone config 設定雲端帳號；若 rclone 不在 PATH 裡，請在「設定 → 雲端上傳」指定 rclone.exe 的位置。\n\n其他功能不受影響。"
    rclone_missing_open_settings: str = "開啟設定"
    rclone_missing_open_download: str = "前往下載頁"
    rclone_exit_1: str = "指令或參數錯誤（代碼 {code}）"
    rclone_exit_2: str = "發生錯誤（代碼 {code}），詳情請看日誌"
    rclone_exit_3: str = "找不到資料夾（代碼 {code}）"
    rclone_exit_4: str = "找不到檔案（代碼 {code}）"
    rclone_exit_5: str = "暫時性錯誤，可以稍後再試（代碼 {code}）"
    rclone_exit_6: str = "部分檔案沒有傳成功（代碼 {code}）"
    rclone_exit_7: str = "嚴重錯誤，例如帳號或設定有問題（代碼 {code}）"
    rclone_exit_8: str = "超過傳輸量上限（代碼 {code}）"
    rclone_exit_9: str = "沒有任何檔案被傳輸（代碼 {code}）"
    rclone_exit_other: str = "rclone 結束代碼 {code}"
    # Google 雲端硬碟（在瀏覽器登入、左側欄拖曳上傳）
    nav_section_cloud: str = "Google 雲端硬碟"
    cloud_sign_in: str = "登入 Google"
    cloud_sign_in_hint: str = "登入後，把課程拖到這裡的資料夾就能上傳。"
    cloud_signing_in: str = "請在瀏覽器完成登入…"
    cloud_offline_hint: str = "連不上 Google，先顯示上次的資料夾。"
    cloud_all: str = "全部雲端資料夾"
    cloud_all_tip: str = "不依雲端資料夾篩選"
    cloud_folder_tip: str = "{path}\n把課程拖到這裡就能上傳"
    cloud_folder_tip_readonly: str = "{path}\n這個資料夾沒有開放給你新增檔案"
    cloud_add_tip: str = "新增或加入雲端資料夾"
    cloud_new_folder: str = "新增雲端資料夾…"
    cloud_new_subfolder: str = "在裡面新增資料夾…"
    cloud_new_title: str = "新增雲端資料夾"
    cloud_pick_folders: str = "加入現有的雲端資料夾…"
    cloud_pick_title: str = "加入現有的雲端資料夾"
    cloud_pick_msg: str = "接下來會打開瀏覽器，請在 Google 的畫面選取資料夾，可以一次選好幾個。\n\n加入後可以把課程上傳進去，但不會列出裡面原有的檔案和子資料夾；要用到的子資料夾請一起選。"
    cloud_pick_action: str = "開啟瀏覽器"
    cloud_rename: str = "重新命名…"
    cloud_rename_title: str = "重新命名雲端資料夾"
    cloud_open_folder: str = "在瀏覽器開啟"
    cloud_refresh: str = "重新整理"
    cloud_upload_checked: str = "上傳勾選的課程到這裡（{count}）"
    cloud_upload_to: str = "上傳到 Google 雲端硬碟"
    cloud_confirm_title: str = "上傳到「{name}」"
    cloud_confirm_count: str = "要上傳 {count} 門課程的資料夾，共 {size}。"
    cloud_confirm_count_only: str = "要上傳 {count} 門課程的資料夾。"
    cloud_confirm_count_partial: str = "要上傳 {count} 門課程的資料夾。已知大小共 {size}，另外 {unknown} 門還沒掃描過。"
    cloud_confirm_skipped: str = "另外 {count} 門沒有可用的本機資料夾，或已經在上傳，這次會略過。"
    cloud_confirm_free: str = "雲端剩餘空間：{size}。"
    cloud_confirm_note: str = "只會複製，不會刪除電腦或雲端上的檔案；雲端上同名但內容不同的檔案會更新成電腦上的版本。"
    cloud_no_folder_title: str = "沒有可以上傳的資料夾"
    cloud_folder_unset: str = "「{title}」還沒有指定電腦上的課程資料夾。"
    cloud_folder_lost: str = "找不到「{title}」的課程資料夾：\n{path}"
    cloud_folder_unset_many: str = "這 {count} 門課程都沒有可用的課程資料夾，接下來會一門一門請你選。"
    cloud_folder_pick_note: str = "選好後會記到課程裡，並接著上傳到「{name}」。\n\n如果檔案還在其他網盤，請先下載到電腦。"
    cloud_folder_pick: str = "選擇資料夾…"
    cloud_folder_pick_title: str = "選擇「{title}」的資料夾"
    cloud_resource_label: str = "Google 雲端硬碟"
    cloud_signed_in: str = "已登入 Google 雲端硬碟：{email}"
    cloud_signed_out: str = "已登出，雲端上的檔案都還在。"
    cloud_sign_out: str = "登出"
    cloud_page_ok_title: str = "登入完成"
    cloud_page_ok_text: str = "可以關閉這個分頁，回到課程收藏簿。"
    cloud_page_failed_title: str = "沒有完成登入"
    cloud_page_failed_text: str = "可以關閉這個分頁，回到課程收藏簿再試一次。"
    cloud_err_offline: str = "連不上 Google，請檢查網路後再試一次"
    cloud_err_signed_out: str = "Google 登入已失效，請重新登入"
    cloud_err_full: str = "Google 雲端硬碟的空間不夠"
    cloud_err_gone: str = "找不到這個雲端資料夾，可能已經被刪除"
    cloud_err_busy: str = "Google 目前忙線，請稍後再試"
    cloud_err_denied: str = "沒有完成 Google 登入"
    cloud_err_timed_out: str = "等候登入的時間太久，已經取消"
    cloud_err_wrong_account: str = "選到了不同的 Google 帳號，請改用原本登入的帳號"
    cloud_err_browser: str = "無法開啟瀏覽器，請先設定預設瀏覽器"
    cloud_err_other: str = "Google 雲端硬碟發生錯誤，詳情請看錯誤日誌"
    cloud_err_files: str = "{count} 個檔案沒有傳成功，詳情請看上傳日誌"
    settings_cloud_desc_out: str = "登入後，可以直接把課程上傳到自己的雲端硬碟。"
    settings_rclone_section: str = "用 rclone 上傳到其他雲端（進階；只用 Google 雲端硬碟的話不必設定）"
    settings_cloud_desc_in: str = "{email}，已使用 {used}，共 {total}"
    settings_cloud_desc_in_unlimited: str = "{email}，已使用 {used}"
    settings_rclone_group: str = "雲端上傳"
    settings_rclone_path_label: str = "rclone 程式"
    settings_rclone_auto: str = "自動尋找"
    settings_rclone_filter: str = "rclone (rclone.exe)"
    settings_rclone_found: str = "已找到：{path}"
    settings_rclone_missing: str = "沒有找到 rclone（不影響其他功能）"
    settings_rclone_remote_label: str = "預設遠端目標"
    settings_rclone_remote_placeholder: str = "例如 gdrive:Courses/"
    settings_rclone_args_label: str = "額外參數"
    settings_rclone_args_placeholder: str = "例如 --transfers 4 --bwlimit 20M"
    settings_rclone_hint: str = "每門課會上傳到「遠端目標／資料夾名稱」，使用 rclone copy，不會刪除雲端上既有的檔案。"
    settings_rclone_test: str = "檢查遠端"
    settings_rclone_testing: str = "正在讀取 rclone 的遠端設定…"
    settings_rclone_remotes: str = "rclone 已設定的遠端：{names}"
    settings_rclone_no_remotes: str = "rclone 還沒有設定任何遠端，請先在終端機執行 rclone config"
    settings_rclone_remote_not_found: str = "注意：rclone 裡沒有名為「{name}」的遠端"
    settings_rclone_remote_invalid: str = "遠端目標格式應為「遠端名稱:路徑」"
    settings_rclone_test_failed: str = "無法執行 rclone：{error}"
    action_batch_check: str = "批次查重…"
    btn_batch_check: str = "批次查重"
    tooltip_batch_check: str = "貼上賣家的課程清單，一次檢查哪些已經買過（Ctrl+Shift+D）"
    batch_check_title: str = "買前批次撞課檢查"
    batch_check_hint: str = "每行一門課，可以混合貼上官網網址、百度／Google 雲端連結或課程名稱；只有提取碼的行會自動略過。"
    batch_check_placeholder: str = "例如：\nhttps://coloso.global/products/…\n链接: https://pan.baidu.com/s/1xxxx 提取码: abcd\n厚塗光影進階班"
    batch_check_paste: str = "從剪貼簿貼上"
    batch_check_clear: str = "清空"
    batch_check_run: str = "開始比對"
    batch_check_stop: str = "停止"
    batch_check_line_count: str = "{count} 門課"
    batch_check_running: str = "比對中… {done}／{total}"
    batch_check_empty: str = "沒有可以比對的課程"
    batch_check_summary: str = "共 {total} 門：已擁有 {owned}、疑似撞課 {similar}、願望清單 {wishlist}、未購買 {not_owned}"
    batch_check_cat_owned: str = "確定已擁有"
    batch_check_cat_similar: str = "疑似撞課"
    batch_check_cat_wishlist: str = "已在願望清單"
    batch_check_cat_not_owned: str = "未購買"
    batch_check_cat_count: str = "{name}（{count}）"
    batch_check_col_input: str = "貼上的內容"
    batch_check_col_match: str = "收藏中的課程"
    batch_check_col_reason: str = "比對依據"
    batch_check_reason_url: str = "課程網址相同"
    batch_check_reason_cloud: str = "雲端連結相同"
    batch_check_reason_name: str = "名稱相似 {percent}%"
    batch_check_wishlist_suffix: str = "（願望清單）"
    batch_check_copy_not_owned: str = "複製未購買清單"
    batch_check_include_wishlist: str = "包含願望清單裡的"
    batch_check_copied: str = "已複製 {count} 行未購買清單"
    batch_check_nothing_to_copy: str = "沒有未購買的課程"
    batch_check_close: str = "關閉"
    batch_check_open_tip: str = "雙擊可在主視窗選取這門課"
    batch_check_not_found_in_view: str = "這門課被目前的篩選條件隱藏了，已清除篩選"
    action_mark_purchased: str = "轉為已購買…"
    drawer_btn_mark_purchased: str = "轉為已購買"
    purchase_dialog_title: str = "轉為已購買"
    purchase_dialog_intro: str = "「{title}」會從願望清單移到已購買，開始計入花費統計。可以順手補上價格與下載連結。"
    purchase_dialog_confirm: str = "轉為已購買"
    purchase_cloud_parsed: str = "已從分享文拆出提取碼或解壓密碼"
    purchase_done: str = "已把「{title}」轉為已購買"
    filter_integrity_all: str = "全部完整性"
    filter_channel_all: str = "全部購買管道"
    filter_channel_none: str = "（未填購買管道）"
    filter_search_outlines: str = "也搜尋介紹與大綱"
    filter_search_outlines_tip: str = "搜尋時一併比對課程介紹與章節大綱"
    settings_language_label: str = "語言／Language"
    settings_language_restart: str = "重新啟動 CourseShelf 後才會套用新語言。"
    settings_autostart_label: str = "開機時自動啟動"
    settings_autostart_desc: str = "登入 Windows 後，自動打開課程收藏簿。"
    settings_autostart_unavailable: str = "安裝版才能使用這個功能。"
    settings_autostart_failed: str = "沒有設定成功：{error}"
    settings_language_changed: str = "介面語言已改為 {language}，重新啟動 CourseShelf 後套用"
    price_free: str = "免費"
    badge_sub_zh_tw: str = "繁中"
    badge_sub_zh_cn: str = "簡中"
    badge_sub_machine_zh: str = "機翻中字"
    badge_sub_foreign: str = "原文字幕"
    badge_sub_none: str = "無字幕"
    badge_baidu: str = "百度"
    cloud_provider_baidu: str = "百度網盤"
    cloud_provider_gdrive: str = "Google 雲端"
    cloud_provider_quark: str = "夸克網盤"
    cloud_provider_aliyun: str = "阿里雲盤"
    cloud_provider_other: str = "雲端連結"
    cloud_provider_generic: str = "雲端"
    cloud_share_source: str = "雲端來源：{provider}"
    fmt_paren: str = "{text}（{note}）"
    # v1.6：FluentQt 主視窗
    nav_section_expanded: str = "已展開"
    nav_section_collapsed: str = "已收合"
    btn_more: str = "更多"
    btn_window_minimize: str = "最小化"
    btn_window_maximize: str = "最大化"
    btn_window_restore: str = "還原"
    btn_window_close: str = "關閉"
    btn_dismiss: str = "關閉提示"
    severity_warning: str = "警告"
    search_clear: str = "清除搜尋文字"
    field_clear: str = "清除文字"
    msg_btn_ok: str = "知道了"
    msg_btn_close: str = "關閉"
    error_details_label: str = "詳細資訊"
    search_submit: str = "搜尋"
    filter_download_name: str = "下載狀態"
    filter_watch_name: str = "觀看進度"
    filter_attr_name: str = "字幕／素材"
    filter_integrity_name: str = "完整性"
    filter_channel_name: str = "購買管道"
    sort_name: str = "排序方式"
    view_mode_name: str = "檢視方式"
    info_expiring_title: str = "{count} 門課的來源連結快過期或已過期"
    info_expiring_message: str = "請盡快下載。"
    info_expiring_view: str = "查看"
    card_uploading: str = "上傳中 {percent}%"
    step_download: str = "下載"
    step_extract: str = "解壓"
    step_upload: str = "上傳"
    step_archive: str = "歸檔"
    step_dual_backup: str = "雙備份"
    board_lane_download: str = "待下載"
    board_hint_download: str = "下一步：下載到電腦"
    board_hint_extract: str = "下一步：解壓與整理"
    board_hint_upload: str = "下一步：上傳到雲端"
    board_hint_cloud: str = "下一步：備份到硬碟"
    board_hint_archive: str = "硬碟 {drive} · 雙備份 {dual}"
    board_lane_tip: str = "{name}：{count} 門，占 {percent}%"
    board_empty: str = "把課程拖到這裡"
    board_moved_one: str = "已把「{title}」移到「{lane}」"
    board_moved_many: str = "已把 {count} 門課移到「{lane}」"
    board_undo: str = "復原移動"
    board_undone: str = "已復原到原本的狀態"
    board_check_lane: str = "勾選這一欄的 {count} 門課"
    board_uncheck_lane: str = "取消勾選這一欄"
    step_accessible: str = "保存流程：已完成 {done}／{total} 步，目前「{name}」"
    drawer_section_steps: str = "保存流程"
    drawer_step_of: str = "第 {step} 步 · 共 {total} 步"
    drawer_steps_done: str = "全部完成"
    drawer_watch: str = "觀看進度"
    drawer_subtitle: str = "字幕"
    drawer_assets: str = "素材"
    drawer_integrity: str = "完整性"
    drawer_added_label: str = "加入日期"
    drawer_delete_course: str = "移到回收桶"
    fmt_status_separator: str = " ｜ "
    fmt_name_separator: str = "｜"
    action_health_check: str = "資料庫健檢與清理…"
    health_title: str = "資料庫健檢與清理"
    health_tabs_name: str = "檢查項目"
    health_tab_folders: str = "資料夾"
    health_tab_duplicates: str = "重複課程"
    health_tab_images: str = "孤兒圖片"
    health_btn_rerun: str = "重新檢查"
    health_btn_stop: str = "停止"
    health_btn_close: str = "關閉"
    health_checking: str = "正在檢查…"
    health_running: str = "正在讀取課程…"
    health_stage_folders: str = "正在檢查資料夾：{done} / {total}"
    health_stage_duplicates: str = "正在比對重複課程：{done} / {total}"
    health_not_checked: str = "尚未完成檢查"
    health_stopped: str = "按「重新檢查」開始。檢查不會更動任何資料。"
    health_summary: str = "發現 {count} 個問題，可釋放 {size}"
    health_all_good: str = "沒有發現問題"
    health_checked_at: str = "檢查時間 {time}"
    health_offline_note: str = "另有 {count} 門課的硬碟未連接，暫時無法驗證"
    health_folder_hint: str = "課程綁定的資料夾不見、改名，或硬碟換了代號。硬碟未連接的只列出來，不算問題。"
    health_folder_none: str = "綁定的資料夾都找得到"
    health_col_course: str = "課程"
    health_col_state: str = "狀況"
    health_col_path: str = "資料夾"
    health_state_missing: str = "已遺失或改名"
    health_state_missing_tip: str = "硬碟接著，但找不到這個資料夾"
    health_state_relocated: str = "硬碟換了代號"
    health_state_relocated_tip: str = "同一顆硬碟換了代號，已找到資料夾的新位置"
    health_state_offline: str = "外接硬碟未連接"
    health_state_offline_tip: str = "外接硬碟或網路位置未連接，暫時無法驗證"
    health_new_path: str = "{old} → {new}"
    health_btn_rebind: str = "重新選擇資料夾…"
    health_btn_use_new: str = "改用新位置"
    health_btn_clear_path: str = "清除路徑"
    health_btn_edit: str = "編輯課程"
    health_pick_folder: str = "選擇這門課現在的資料夾"
    health_clear_title: str = "清除資料夾路徑？"
    health_clear_msg: str = "會清除 {count} 門課記錄的資料夾路徑。\n先前掃描的目錄樹會保留，硬碟裡的檔案也不會更動。"
    health_clear_offline: str = "其中 {count} 門只是硬碟沒接上，資料夾可能還在。"
    health_changed_title: str = "課程已經變更"
    health_changed_msg: str = "這門課在檢查後被修改或刪除了，將重新檢查。"
    health_dup_hint: str = "選一組來並排比較。不是同一門課的話，標記後就不會再列出。"
    health_dup_none: str = "沒有疑似重複的課程"
    health_col_count: str = "課程數"
    health_col_reason: str = "原因"
    health_group_size: str = "{count} 門"
    health_reason_exact: str = "高度重複：網址或雲端連結相同"
    health_reason_similar: str = "疑似撞課：名稱相似 {percent}%"
    health_compare_name: str = "並排比較"
    health_more_courses: str = "還有 {count} 門"
    health_empty_value: str = "未填寫"
    health_field_instructor: str = "繪師／講師"
    health_field_status: str = "下載狀態"
    health_field_cloud: str = "雲端連結"
    health_field_url: str = "課程網址"
    health_btn_ignore: str = "這些不是重複的課"
    health_btn_restore: str = "重新列出已標記的（{count} 對）"
    health_btn_delete: str = "移到回收桶"
    health_image_hint: str = "沒有任何課程使用的封面與縮圖。剛建立的檔案和不是本程式產生的檔案只會列出，不會刪除。"
    health_image_none: str = "沒有多餘的圖片"
    health_col_file: str = "檔名"
    health_col_kind: str = "類型"
    health_col_size: str = "大小"
    health_kind_cover: str = "封面"
    health_kind_thumb: str = "縮圖"
    health_file_removable: str = "可以清理"
    health_file_recent: str = "剛建立，先保留"
    health_file_unknown: str = "不是本程式產生的，保留"
    health_btn_clean: str = "清理所有孤兒圖片"
    health_image_total: str = "{count} 個檔案，共 {size}"
    health_image_listed: str = "清單只列出前 {count} 個"
    health_clean_title: str = "清理孤兒圖片"
    health_clean_msg: str = "會永久刪除 {count} 個檔案，釋放 {size}。\n不會移到資源回收筒，此動作無法復原。"
    health_clean_action: str = "永久刪除"
    health_cleaning: str = "正在清理圖片…"
    health_clean_done: str = "已刪除 {count} 個檔案，釋放 {size}。"
    health_clean_failed: str = "有 {count} 個檔案正在使用中或無法刪除，已略過："
    fmt_list_separator: str = "、"
    placeholder_course_label: str = "課程"
    err_import_mode: str = "不支援的匯入模式：{mode}"
    err_backup_not_zip: str = "選擇的檔案不是有效的 ZIP 備份壓縮檔。"
    err_backup_no_data: str = "備份檔中找不到 data.json。"
    err_backup_bad_data: str = "data.json 格式不正確：缺少 courses 清單。"
    err_backup_bad_entry: str = "data.json 第 {index} 筆課程格式錯誤。"
    err_backup_entry_no_title: str = "data.json 第 {index} 筆課程缺少必填的課程名稱。"
    err_backup_read: str = "無法讀取備份檔內容：{error}"
    err_title_required: str = "課程名稱為必填欄位。"
    err_course_not_found: str = "找不到 ID 為 {course_id} 的課程。"
    err_image_not_found: str = "找不到圖片檔案：{path}"
    err_image_empty: str = "圖片資料為空。"
    err_image_format: str = "不支援的圖片格式：{format}"
    err_image_format_unknown: str = "未知"
    err_image_unreadable: str = "無法解析圖片內容，請確認檔案未損毀且為支援格式。"
    err_ocr_empty: str = "空白圖片資料"
    err_ocr_no_powershell: str = "找不到系統 PowerShell 以呼叫 Windows 離線 OCR"
    err_ocr_failed: str = "Windows OCR 執行失敗"
    err_invalid_url: str = "無效的網址"
    err_update_redirect_version: str = "無法從 GitHub 轉址解析最新版本號。"
    err_update_rate_limited: str = "GitHub API 速率限制，備援查詢亦失敗：{error}"
    err_update_http: str = "GitHub 伺服器回應錯誤（HTTP {code}）"
    err_update_bad_payload: str = "GitHub 回傳的資料格式不正確。"
    err_update_no_tag: str = "GitHub Release 未包含有效的版本標籤。"
    err_update_unsafe_url: str = "不安全的安裝檔下載網址，已中止下載。"
    err_update_not_exe: str = "下載的檔案不是有效的 Windows 執行檔（可能被網路防火牆攔截或檔案損毀）。"
    err_update_size: str = "安裝檔大小不符（預期 {expected} bytes，實際下載 {actual} bytes）。"
    err_update_sha256: str = "安裝檔 SHA-256 安全雜湊校驗失敗，已拒絕執行。"
    err_update_no_installer: str = "找不到有效的安裝程式：{path}"

    # ---- v1.9：排序、篩選、資料夾、回收桶與統計 ----
    sort_updated: str = "修改時間"
    sort_rating: str = "評分"
    sort_size: str = "檔案大小"
    sort_purchased: str = "購買日期"
    sort_manual: str = "手動排序"
    sort_random: str = "隨機排序"
    sort_is_descending: str = "由大到小、由新到舊"
    sort_is_ascending: str = "由小到大、由舊到新"
    sort_direction_name: str = "排序方向"
    sort_shuffle_again: str = "重新隨機排列"
    sort_manual_hint: str = "手動排序：直接拖曳課程就能調整順序"
    manual_move: str = "調整順序"
    manual_first: str = "移到最前面"
    manual_earlier: str = "往前移"
    manual_later: str = "往後移"
    manual_last: str = "移到最後面"
    filter_clear: str = "清除"
    filter_added_name: str = "加入時間"
    filter_added_all: str = "全部加入時間"
    filter_added_today: str = "今天加入"
    filter_added_week: str = "最近 7 天加入"
    filter_added_month: str = "最近 30 天加入"
    filter_added_year: str = "今年加入"
    filter_size_name: str = "檔案大小"
    filter_size_all: str = "全部檔案大小"
    filter_size_small: str = "小於 5 GB"
    filter_size_medium: str = "5～20 GB"
    filter_size_large: str = "20 GB 以上"
    filter_size_unknown: str = "還沒有檔案大小"
    rating_name: str = "評分"
    form_rating_label: str = "評分："
    rating_none: str = "未評分"
    rating_star: str = "★{count}"
    rating_value: str = "{count} 顆星"
    rating_tip: str = "點星星評分，再點同一顆可以清除"
    status_rated: str = "評分已更新"
    color_name: str = "封面顏色"
    color_mono: str = "黑白"
    color_black: str = "黑色"
    color_white: str = "白色"
    color_gray: str = "灰色"
    color_brown: str = "棕色"
    color_pink: str = "粉紅色"
    color_red: str = "紅色"
    color_orange: str = "橘色"
    color_yellow: str = "黃色"
    color_green: str = "綠色"
    color_teal: str = "青色"
    color_blue: str = "藍色"
    color_purple: str = "紫色"
    color_custom: str = "自訂顏色…"
    color_custom_title: str = "自訂封面顏色"
    color_custom_hint: str = "列出封面含有相近顏色的課程。"
    color_custom_apply: str = "套用"
    color_custom_cancel: str = "取消"
    color_label_hex: str = "色碼"
    color_label_red: str = "紅"
    color_label_green: str = "綠"
    color_label_blue: str = "藍"
    color_label_value: str = "亮度"
    nav_trash: str = "回收桶"
    nav_trash_tip: str = "已刪除的課程，可以還原或永久刪除"
    trash_bar_title: str = "回收桶裡的課程不會出現在其他地方"
    trash_bar_message: str = "可以還原，或永久刪除；不會自動清除。"
    trash_empty_btn: str = "清空回收桶"
    trash_page_title: str = "回收桶是空的"
    trash_page_body: str = "移到回收桶的課程會出現在這裡。"
    trash_restore: str = "還原"
    trash_delete_forever: str = "永久刪除…"
    trash_delete_action: str = "永久刪除"
    trash_delete_many: str = "確定要永久刪除這 {count} 門課程嗎？\n收藏紀錄與封面圖片會一起刪除，硬碟和雲端上的課程檔案不會更動。\n刪除前會先在備份資料夾自動留一份安全備份。"
    status_restored: str = "已還原 {count} 門課程"
    status_deleted_forever: str = "已永久刪除 {count} 門課程"
    status_trash_readonly: str = "這門課在回收桶裡，請先還原再編輯"
    severity_info: str = "說明"
    nav_section_folders: str = "我的資料夾"
    nav_folders_empty: str = "用資料夾整理課程，一門課可以放進好幾個資料夾"
    nav_folders_all: str = "全部資料夾"
    nav_folders_none: str = "未放入資料夾"
    folder_new: str = "新增資料夾…"
    folder_new_title: str = "新增資料夾"
    folder_name_prompt: str = "資料夾名稱："
    folder_new_action: str = "新增"
    folder_rename: str = "重新命名…"
    folder_rename_title: str = "重新命名資料夾"
    folder_rename_action: str = "儲存"
    folder_up: str = "往上移"
    folder_down: str = "往下移"
    folder_delete: str = "刪除資料夾…"
    folder_delete_action: str = "刪除資料夾"
    folder_delete_msg: str = "確定要刪除資料夾「{name}」嗎？\n裡面的 {count} 門課程都會保留，只是不再歸在這個資料夾。"
    folder_error_title: str = "無法儲存資料夾"
    folder_put_in: str = "加入資料夾"
    folder_take_out: str = "從「{name}」移出"
    status_foldered: str = "已把 {count} 門課程加入「{name}」"
    status_unfoldered: str = "已把 {count} 門課程從「{name}」移出"
    drawer_folders: str = "資料夾"
    drag_courses: str = "{count} 門課程"
    action_reload: str = "重新載入(&R)"
    status_reloaded: str = "已重新載入，共 {count} 門課程"
    action_stats: str = "資料庫統計…"
    stats_title: str = "資料庫統計"
    stats_close: str = "關閉"
    stats_tab_overview: str = "總覽"
    stats_tab_content: str = "講師與標籤"
    stats_tab_spending: str = "購買"
    stats_tab_storage: str = "儲存空間"
    stats_courses: str = "全部課程"
    stats_owned: str = "已購買"
    stats_wishlist: str = "願望清單"
    stats_finished: str = "已看完"
    stats_average_rating: str = "平均評分"
    stats_download: str = "下載狀態"
    stats_watch: str = "觀看進度"
    stats_rating: str = "評分"
    stats_added_year: str = "每年加入"
    stats_instructors: str = "課程最多的講師"
    stats_tags: str = "最常用的標籤"
    stats_channels: str = "購買管道"
    stats_spent: str = "總花費"
    stats_spent_year: str = "每年花費（{currency}）"
    stats_undated: str = "沒有日期"
    stats_not_set: str = "沒有填寫"
    stats_course_files: str = "課程檔案"
    stats_total_size: str = "總大小"
    stats_videos: str = "影片"
    stats_scanned: str = "已掃描資料夾"
    stats_database: str = "資料庫"
    stats_covers: str = "封面圖片"
    stats_backups: str = "自動備份"
    stats_program_files: str = "程式資料佔用的空間"
    stats_media: str = "各歸檔位置的課程檔案"
    stats_calculating: str = "計算中…"
    stats_size_note: str = "課程檔案大小來自上次掃描本機資料夾的結果。"
    stats_none: str = "還沒有資料"
    fmt_label_value: str = "{label}：{value}"
    stats_files: str = "{count} 個檔案，{size}"
    title_rename_tip: str = "點一下就能改名稱"
    action_rename_title: str = "重新命名標題"
    stats_open: str = "查看完整統計"
    stats_more_currencies: str = "另外 {count} 種幣別"
    color_swatch_tip: str = "{name}（{code}），佔 {share}%；點一下找出相近顏色的課程"
    card_size_name: str = "卡片大小"
    card_size_tip: str = "拖動調整卡片大小（Ctrl＋滑鼠滾輪也可以）"
    action_cards_larger: str = "放大卡片"
    action_cards_smaller: str = "縮小卡片"
    action_cards_reset: str = "恢復預設大小"
    err_folder_name_empty: str = "請輸入資料夾名稱。"
    err_folder_exists: str = "已經有名為「{name}」的資料夾。"

    # v2.1：使用說明與新手導覽。說明文字裡「# 」開頭的是小標題，{名稱} 會換成畫面上那個按鈕的字
    action_help: str = "使用說明(&C)"
    action_tour: str = "新手導覽(&T)"
    action_shortcuts: str = "快捷鍵一覽(&K)"
    btn_dialog_help: str = "說明（F1）"
    empty_btn_tour: str = "看看怎麼用"
    help_title: str = "使用說明"
    help_nav_name: str = "說明主題"
    help_search_hint: str = "搜尋說明"
    help_results: str = "搜尋結果"
    help_none_title: str = "找不到「{text}」的說明"
    help_none_body: str = "換個簡單一點的說法試試，例如「封面」、「備份」或「上傳」。"
    help_show_me: str = "帶我去"
    help_open_it: str = "打開"
    help_show_named: str = "{action}：{title}"
    help_back: str = "回到說明"
    help_in_more: str = "現在視窗比較窄，這個按鈕收在「{btn_more}」裡。"
    help_start_title: str = "開始使用"
    help_add_title: str = "新增課程"
    help_find_title: str = "搜尋與篩選"
    help_organize_title: str = "整理收藏"
    help_steps_title: str = "保存進度"
    help_files_title: str = "電腦裡的檔案"
    help_cloud_title: str = "上傳到雲端"
    help_safe_title: str = "備份與復原"
    help_look_title: str = "外觀與設定"
    help_keys_title: str = "快捷鍵"
    help_keys_other: str = "滑鼠與其他"
    help_key_wheel: str = "Ctrl+滑鼠滾輪"
    help_key_wheel_does: str = "放大或縮小卡片"
    help_key_double: str = "在課程上按兩下"
    help_key_double_does: str = "編輯課程"
    help_key_help_does: str = "打開這個視窗的說明"
    tour_next: str = "下一步"
    tour_back: str = "上一步"
    tour_skip: str = "略過"
    tour_done: str = "完成"
    tour_got_it: str = "知道了"
    tour_start: str = "開始導覽"
    tour_progress: str = "{now}／{total}"
    tour_add_title: str = "從這裡加入課程"
    tour_add_text: str = "複製課程頁的網址，再按 Ctrl+V 或這個按鈕，課名、講師、價格與封面會自動填好。"
    tour_browser_title: str = "在程式裡找課程"
    tour_browser_text: str = "直接搜尋課程網站，看到喜歡的按「{browser_add}」就好，不用自己複製網址。"
    tour_side_title: str = "想看哪些課程，點這裡"
    tour_side_text: str = "例如願望清單、待整理或連結快過期。往下可以建立自己的資料夾，把課程拖過去就能分類。"
    tour_search_title: str = "很快找到課程"
    tour_search_text: str = "輸入課名、講師或標籤，繁體字和簡體字會一起找。"
    tour_drawer_title: str = "詳細資料在右邊"
    tour_drawer_text: str = "點一下課程，這裡會顯示連結、評分與保存進度。按兩下課程可以編輯。"
    tour_help_title: str = "隨時都能再看一次"
    tour_help_text: str = "按這裡或 F1 打開使用說明，每個功能都有簡單的解釋。"
    guide_tip_title: str = "新增了使用說明"
    guide_tip_text: str = "不知道某個功能怎麼用時，按這裡或 F1 就能查，也可以先看一次導覽。"
    help_start: str = """\
# 花一分鐘認識畫面
導覽會一步一步告訴你每個位置是做什麼的，隨時可以離開。
# 加入第一門課程
複製課程頁的網址，回到這裡按 Ctrl+V。課名、講師、價格與封面會自動填好，看過沒問題再按「{form_btn_save}」。
# 還不知道要買什麼
打開左側的「{nav_browser}」，直接在程式裡搜尋課程網站，看到喜歡的就按「{browser_add}」。
# 換了新電腦
在舊電腦按「{action_export_backup}」，把檔案複製到新電腦，再用「{action_import_backup}」選那個檔案，課程與封面都會回來。
# 資料存在哪裡
課程資料與封面只存在這台電腦，不會自動上傳。更新或解除安裝程式時，資料都會留著。"""
    help_add: str = """\
# 貼上網址最快
複製課程頁的網址，回到這裡按 Ctrl+V。也可以按「{action_add_course}」，貼上網址後再按「{form_btn_fetch_web}」。
網站沒有寫的欄位會留空白，請自己填上。
# 網站讀不到資料
有些網站不讓程式讀取，例如 Hahow 與 Udemy。請從「{nav_browser}」打開那門課，再按「{browser_add}」。
# 換一張封面
新增或編輯課程時，可以選擇圖片、直接把圖片拖進來，或從剪貼簿貼上。
按「{img_btn_web_screenshot}」會拍下課程頁最上方的畫面，當作封面。
# 只有課程截圖
把截圖放進封面，再按「{img_btn_ocr}」，就能從圖片裡讀出課名與講師。
# 先記下想買的課程
在「{form_section_purchase}」選「{ownership_wishlist}」，就不會算進花費。買了之後按「{drawer_btn_mark_purchased}」，再填價格與日期。
# 買之前先查有沒有重複
按「{btn_batch_check}」，把課名或網址一行一行貼上，就會列出可能已經買過的課程。"""
    help_find: str = """\
# 搜尋
按 Ctrl+F，輸入課名、講師或標籤。繁體字和簡體字會一起找。
打開「{filter_search_outlines}」，連課程介紹與章節都會找。
# 加上條件
按「{btn_filter}」可以只看某種狀態、評分、封面顏色或檔案大小，也能同時用好幾個條件。
# 排序
可以依價格、評分、購買日期等排列，旁邊的箭頭會換方向。選「{sort_manual}」後，直接拖曳課程就能排順序。
# 左側的快速檢視
「{nav_expiring}」是下載連結 3 天內會失效、還沒下載完的課程。
「{nav_pending_work}」是已經下載，但還沒解壓、整理或上傳的課程。
「{nav_needs_refill}」是連載還沒完、缺字幕或檔案損毀的課程。
# 一次看多一點
拖動拉桿可以調整卡片大小，也能按住 Ctrl 再滾動滑鼠滾輪。想看得更密，可以換成「{seg_view_list}」。"""
    help_organize: str = """\
# 用資料夾分類
按「{nav_section_folders}」旁的 ＋ 新增資料夾，再把課程拖過去。一門課可以放進好幾個資料夾。
這只是程式裡的分類，不會搬動電腦裡的檔案。
# 評分
點一下課程，在右側的詳細面板點星星。再點一次同一顆，就會清除評分。
# 一次處理很多門課程
勾選課程角落的方塊，上方會出現一排按鈕，可以一起改狀態、加標籤、放進資料夾或上傳。
# 把名稱改成自己習慣的
點一下上方的標題就能改名，快速檢視和資料夾都可以。
# 複製清單給別人
按「{action_copy_list_btn}」會複製課名與網址，也可以附上封面圖片。
# 看看花了多少錢
左側的「{stats_title}」會列出花費與看完的比例，按旁邊的圖示可以看更多圖表。"""
    help_steps: str = """\
# 卡片下方的五段是什麼
由左到右是下載、解壓、上傳、歸檔、雙備份，每完成一步就多亮一段。
「{step_upload}」是放到自己的雲端，「{step_archive}」是放到硬碟，兩邊都有就是「{step_dual_backup}」。
# 更改進度
在課程上按右鍵，選「{context_mark_download}」。從程式上傳到雲端的課程，完成後會自動更新。
# 流程看板
「{nav_board}」依進度把課程分成五欄，拖到別欄就會更改進度。拖錯了，按 Ctrl+Z 就會回到原本的位置。
# 提醒我連結快過期
編輯課程時填上「{form_expires_label}」的日期，到期前 3 天會在課程上方提醒你。"""
    help_files: str = """\
# 記下檔案放在哪裡
編輯課程時，在「{form_section_files}」選擇本機資料夾。之後按「{drawer_btn_open_folder}」就能直接打開。
# 記下資料夾裡有什麼
按「{drawer_btn_scan}」會算出檔案大小，並記下裡面有哪些檔案。之後就算硬碟沒接上，也看得到。
# 外接硬碟換了代號
硬碟從 E: 變成 F: 時，程式會認出是同一顆硬碟，自動改好位置。沒有改到的，可以按「{action_relocate_folders}」。
# 資料夾一次改名
「{action_rename_folders}」會照固定的格式改名，例如「講師 - 課名」。改之前會先列出結果讓你確認。
# 解壓縮
按「{drawer_btn_extract}」會解開資料夾裡的壓縮檔。需要先安裝 7-Zip 或 Bandizip，兩個都有免費版。"""
    help_cloud: str = """\
# 登入 Google 雲端硬碟
按左側的「{cloud_sign_in}」，會打開你平常用的瀏覽器，在 Google 的網頁上登入。程式看不到你的密碼。
# 拖過去就會上傳
登入後，左側會列出雲端資料夾。把課程拖到資料夾上，確認後就在背景上傳，你可以繼續做別的事。
# 看不到雲端裡原本的資料夾
為了保護你的資料，程式只能看到它自己建立，或你親自挑選的資料夾。按 ＋ 選「{cloud_pick_folders}」就能加進來。
# 上傳會不會刪掉檔案
不會。上傳只會新增與更新檔案，不會刪除電腦或雲端上的東西。"""
    help_rclone: str = """\
# 傳到其他雲端（進階）
想傳到 Google 以外的雲端，要另外安裝並設定 rclone。不熟悉的話可以略過，不影響其他功能。"""
    help_safe: str = """\
# 匯出備份
「{action_export_backup}」會把全部的課程資料與封面存成一個檔案，建議再複製一份到別的硬碟或雲端。課程的影片不在裡面。
# 匯入備份
選「{import_mode_merge_label}」會保留現在的課程，只加入新的。
選「{import_mode_replace_label}」會換成備份裡的內容，換掉之前會自動留一份備份。
# 刪錯了怎麼辦
刪除的課程會先放在「{nav_trash}」，按「{trash_restore}」就會回來。永久刪除之前，程式會先問你，也會自動留一份備份。
# 檢查資料有沒有問題
「{title_health}」會找出不見的資料夾、重複的課程與沒有用到的圖片。清理之前都會先問你。"""
    help_look: str = """\
# 換顏色
在設定的「{settings_appearance_group}」選擇淺色、深色或高對比，也能換主題色系。
# 讓視窗透出後面的畫面
「{settings_material_label}」選玻璃，再用拉桿調整透明程度。
「{settings_windows_transparency_label}」要打開才看得到玻璃。這是 Windows 的設定，工作列與其他視窗也會一起改變。
# 關閉動畫
覺得動畫太多，或電腦比較慢時，可以把「{settings_motion_label}」關掉。
# 換語言
在設定的「{settings_general_group}」選擇語言，重新打開程式後生效。
# 開機時自動打開
打開「{settings_autostart_label}」，登入 Windows 後就會自動打開程式。
# 更新程式
有新版本時會跳出視窗，可以馬上更新、下次再說，或略過那一版。"""


S = Strings()

# 英文介面文字（以欄位名稱對應）。v1.4 新增的字串都必須在這裡有英文；
# 其餘舊字串會在語言設定上線時一併補齊。
ENGLISH: dict[str, str] = {
    # ---- v1.0～v1.3 介面 ----
    "app_title": "CourseShelf",
    "about_title": "About CourseShelf",
    "about_body": "CourseShelf v{version}\n\nA free, open-source desktop app for organizing the online courses you've bought on different platforms.\n\nLicense: MIT License\nBuilt with Python, PySide6 (Qt 6) and FluentQt",
    "menu_file": "&File",
    "menu_edit": "&Edit",
    "menu_view": "&View",
    "menu_help": "&Help",
    "action_add_course": "Add course",
    "action_add_course_menu": "&New course...",
    "action_edit_course": "&Edit selected course...",
    "action_delete_course": "Move to recycle bin (&D)",
    "action_quick_paste": "Quick add from clip&board",
    "action_copy_url_list": "Copy URLs and titles",
    "action_copy_cloud_list": "Copy Baidu links and titles",
    "action_copy_url_list_menu": "&Copy list: URLs and titles",
    "action_copy_cloud_list_menu": "Copy list: &Baidu links and titles",
    "action_copy_all_url": "Copy current list: URLs and titles",
    "action_copy_all_cloud": "Copy current list: Baidu links and titles",
    "action_copy_selected_url": "Copy checked ({count}): URLs and titles",
    "action_copy_selected_cloud": "Copy checked ({count}): Baidu links and titles",
    "action_open_copy_picker": "Choose courses to copy...",
    "action_open_copy_picker_menu": "Choose courses to co&py...",
    "btn_check_all_visible": "Check all on page",
    "btn_clear_checked": "Clear checks",
    "status_checked_count": "{count} checked",
    "context_check_course": "Check this course (for copying lists)",
    "context_uncheck_course": "Uncheck this course",
    "picker_title": "Choose courses to copy",
    "picker_hint": "Check the courses to copy, then pick a format. Checked courses hidden by the search are still copied.",
    "picker_search_placeholder": "Search titles, artists, tags or notes...",
    "picker_check_visible": "Check all shown",
    "picker_check_cloud": "Check only those with Baidu or cloud links",
    "picker_clear": "Clear all checks",
    "picker_count": "{checked} of {total} checked",
    "picker_copy_url": "Copy \"URLs and titles\"",
    "picker_copy_cloud": "Copy \"Baidu links and titles\"",
    "picker_tag_baidu": "Baidu",
    "picker_tag_cloud": "Cloud",
    "picker_tag_none": "None",
    "picker_col_course": "Course",
    "picker_col_cloud": "Cloud link",
    "picker_col_cover": "Cover",
    "picker_cover_yes": "Yes",
    "picker_cover_no": "No",
    "picker_check_images": "Check only those with covers",
    "picker_image_label": "Images:",
    "picker_image_info": "{with_image} of the checked courses have a cover image",
    "copy_image_mode_menu": "Include cover images when copying",
    "copy_image_mode_none": "No images (text only)",
    "copy_image_mode_embed": "Text with images (for Word, OneNote, Gmail, Notion)",
    "copy_image_mode_files": "Attach image files (for folders, LINE, Discord)",
    "copy_image_mode_none_tip": "Same as before: copies only the text list.",
    "copy_image_mode_embed_tip": "Each course's cover goes under its title and link. Apps that accept formatted text show the images; plain-text apps like Notepad get only the text.",
    "copy_image_mode_files_tip": "Adds the cover image files (named \"artist | title\") along with the text. Pasting into a folder gives image files, and chat apps get attachments; a single image is pasted as a picture.",
    "copy_with_images_suffix": " + images",
    "status_copied_images_part": ", with {count} cover images",
    "status_copied_images_missing_part": " ({count} without a cover)",
    "action_export_backup": "&Export backup...",
    "action_import_backup": "&Import backup...",
    "action_settings": "&Settings...",
    "action_quit": "&Quit",
    "action_view_grid": "Card view",
    "action_view_list": "List view",
    "action_view_board": "Pipeline board view",
    "action_collapse_sidebar": "Collapse sidebar",
    "action_focus_search": "&Find courses",
    "action_check_update": "Check for &updates...",
    "action_about": "&About CourseShelf",
    "search_placeholder": "Search titles, artists, tags, notes, paths or syllabuses (Ctrl+F)...",
    "search_short_hint": "Search courses (Ctrl+F)",
    "btn_filter": "Filter",
    "sort_recent": "Date added",
    "sort_instructor": "Artist",
    "sort_title": "Title",
    "sort_price": "Price",
    "filter_download_all": "All downloads",
    "filter_watch_all": "All progress",
    "filter_attr_all": "Subtitles & assets",
    "filter_attr_any_zh": "Chinese subtitles",
    "filter_attr_has_assets": "Includes brushes or project files",
    "btn_settings": "Settings",
    "tooltip_copy_list": "Copy a list of \"URLs and titles\" or \"Baidu links and titles\" in one click",
    "tooltip_add_course": "Add a course (Ctrl+N), or press Ctrl+V to add one from a copied URL or image",
    "sidebar_clear_tags": "Clear filters",
    "sidebar_no_tags": "No tags yet",
    "empty_welcome_title": "Welcome to CourseShelf",
    "empty_welcome_body": "Organize your courses, links and progress in one place.\n\nPress Ctrl+N to add a course or Ctrl+V to paste a course URL or cover image. You can also import a .zip backup.",
    "empty_btn_add_first": "+ Add your first course",
    "empty_btn_import": "Import a backup...",
    "no_match_title": "No courses match",
    "no_match_body": "Try other search words, or clear the tag filters on the left.",
    "no_match_clear_btn": "Clear search and tag filters",
    "card_no_instructor": "No artist",
    "context_open_detail": "Show details",
    "context_open_url": "Open course page in browser",
    "context_open_cloud": "Open cloud download link",
    "context_open_local_folder": "Open local course folder",
    "context_copy_passcode": "Copy passcode ({code})",
    "context_copy_archive_pwd": "Copy archive password",
    "context_copy_single_url_title": "Copy this course's URL and title",
    "context_copy_single_cloud_title": "Copy this course's Baidu link and title",
    "context_mark_watch": "Set watch progress",
    "context_mark_download": "Set download status",
    "context_edit": "Edit course (Ctrl+E)",
    "context_delete": "Move to recycle bin (Delete)",
    "dl_not_downloaded": "Not downloaded",
    "dl_downloading": "Downloading",
    "dl_pending_extract": "To extract and sort",
    "dl_pending_upload": "To upload to cloud",
    "dl_uploaded_cloud": "In my cloud",
    "dl_archived_hdd": "Archived to drive",
    "dl_dual_backup": "Cloud + drive backup",
    "dl_short_pending_extract": "To extract",
    "dl_short_pending_upload": "To upload",
    "dl_short_uploaded_cloud": "In cloud",
    "dl_short_archived_hdd": "Archived",
    "dl_short_dual_backup": "2 backups",
    "watch_unwatched": "Not started",
    "watch_watching": "Watching",
    "watch_completed": "Finished",
    "sub_unset": "Not set",
    "sub_zh_tw": "Trad. Chinese subs",
    "sub_zh_cn": "Simp. Chinese subs",
    "sub_machine_zh": "AI-translated Chinese subs",
    "sub_foreign": "Original-language subs",
    "sub_none": "No subtitles",
    "attr_has_assets": "Assets",
    "attr_has_assets_full": "Includes brushes, project files or assets",
    "detail_folder_missing_title": "Local folder not found",
    "detail_folder_missing_msg": "This folder can't be found. Check the path, or connect the external drive:\n\n{path}",
    "detail_no_url": "No URL",
    "form_add_title": "Add course",
    "form_edit_title": "Edit course",
    "form_url_label": "Course URL:",
    "form_url_placeholder": "Paste the course page URL to fill in details",
    "form_btn_fetch_web": "Auto-fill",
    "form_btn_fetch_web_busy": "Reading...",
    "form_instructor_label": "Artist:",
    "form_instructor_placeholder": "Artist, instructor or creator name",
    "form_price_label": "Price:",
    "form_currency_name": "Currency",
    "form_price_placeholder": "Optional, e.g. 2980 or 39.99",
    "form_title_label": "Title (required):",
    "form_title_placeholder": "Full course title",
    "form_tags_label": "Tags:",
    "form_tags_placeholder": "Separate with commas, e.g. illustration, lighting",
    "form_cloud_url_label": "Cloud link:",
    "form_cloud_url_placeholder": "Paste a link or the whole share text",
    "form_cloud_passcode_label": "Passcode:",
    "form_cloud_passcode_placeholder": "E.g. a 4-character code",
    "form_archive_pwd_label": "Archive password:",
    "form_archive_pwd_placeholder": "Password for the archive files",
    "form_status_row_label": "Download and progress:",
    "form_attr_row_label": "Subtitles and assets:",
    "form_local_folder_label": "Local folder:",
    "form_local_folder_placeholder": "Optional: the downloaded folder",
    "form_btn_browse_folder": "Choose folder...",
    "form_notes_label": "Notes:",
    "form_notes_placeholder": "Progress, key points, the account you bought it with, or other notes...",
    "form_image_label": "Cover:",
    "form_btn_save": "Save",
    "form_btn_cancel": "Cancel",
    "form_btn_delete": "Move to recycle bin",
    "url_recognized_coloso_with_instructor": "Recognized: {site} (artist looks like {instructor})",
    "url_recognized_site_only": "Site: {site}",
    "url_non_https_hint": "Note: \"Open course page\" only accepts https:// URLs.",
    "web_fetch_loading": "Reading the page title, artist, category and cover in the background...",
    "web_fetch_screenshot_loading": "Taking a clean banner screenshot with the local browser...",
    "web_fetch_done_og": "✓ Filled in from the web page, with its official cover",
    "web_fetch_done_screenshot": "✓ Filled in from the web page, with a banner screenshot",
    "web_fetch_done_text_only": "✓ Filled in the title and artist (no cover found; try \"Take page screenshot\")",
    "web_fetch_failed": "Couldn't read the page (it may need a login or block bots). Open it in \"Find courses\" and add it from there, or fill it in yourself",
    "web_screenshot_failed": "Couldn't take a screenshot of the page (check the URL, and that Edge or Chrome is installed).",
    "web_fetch_list_page": "This page lists many courses. Open one of them and paste the URL of that page",
    "img_ocr_loading": "Reading the title, artist and category from the image offline...",
    "img_ocr_done": "✓ Read text from the image and filled in the empty fields",
    "img_ocr_empty": "No course text found in the image.",
    "img_ocr_failed": "Couldn't read text from the image (make sure Windows OCR is installed for that language).",
    "cloud_share_parsed_hint": "✓ Split the {provider} link and passwords out of the text",
    "duplicate_url_warning_header": "This course is already in your list (same course URL):",
    "duplicate_cloud_warning_header": "This cloud link is already in your list (avoid buying or downloading twice):",
    "duplicate_url_item": "• {instructor} | {title}",
    "duplicate_url_item_no_instructor": "• {title}",
    "img_drop_hint": "Drop an image here",
    "img_btn_options": "Change or save cover",
    "img_btn_choose": "Choose image...",
    "img_btn_paste": "Paste from clipboard",
    "img_btn_web_screenshot": "Take page screenshot",
    "img_btn_ocr": "Read text from image",
    "img_btn_ocr_busy": "Reading image...",
    "img_btn_remove": "Remove image",
    "img_btn_download": "Download...",
    "img_btn_download_tip": "Save the current cover image to your computer",
    "img_download_title": "Download image",
    "img_download_done": "✓ Downloaded to: {path}",
    "img_download_failed": "Couldn't save the image: {error}",
    "img_download_missing": "There's no image to download. Take the page screenshot again or choose an image.",
    "img_dialog_title": "Choose a cover image",
    "img_dialog_filter": "Images (*.jpg *.jpeg *.png *.webp *.gif)",
    "img_unsupported_msg": "That image format isn't supported. Choose a JPG, PNG, WebP or GIF image.",
    "img_clipboard_empty_msg": "There's no image on the clipboard.",
    "url_invalid_scheme_title": "Can't open this URL",
    "url_invalid_scheme_msg": "To keep your PC safe, \"Open course page\" only opens URLs that start with https://.",
    "validation_title_required": "Enter a course title before saving.",
    "form_discard_title": "Changes not saved",
    "form_discard_msg": "If you close now, your recent changes will be lost.",
    "form_discard_action": "Don't save",
    "form_discard_cancel": "Keep editing",
    "confirm_delete_title": "Delete permanently?",
    "confirm_delete_msg": "Permanently delete \"{title}\"?\nThe record and its cover image are deleted. Course files on your drives and in the cloud aren't touched. This can't be undone.",
    "site_coloso_kr": "Korea",
    "site_coloso_global": "Global",
    "site_coloso_jp": "Japan",
    "copy_no_url": "(no URL)",
    "copy_no_cloud_url": "(no cloud link)",
    "copy_passcode_part": "Passcode: {code}",
    "copy_archive_pwd_part": "Archive password: {pwd}",
    "status_course_count": "Showing {shown} of {total} courses",
    "status_downloaded_part": "{downloaded} downloaded",
    "status_spending_part": "Spent: {spending}",
    "status_copied_url_list": "Copied {count} courses (URLs and titles) to the clipboard",
    "status_copied_cloud_list": "Copied {count} courses (Baidu links and titles) to the clipboard",
    "status_copied_text": "Copied to the clipboard",
    "action_copy_cover": "Copy cover image",
    "status_copied_cover": "✓ Cover image copied. You can paste it into other apps.",
    "status_no_cover": "This course has no cover image to copy",
    "cover_copy_tip": "Right-click to copy the image",
    "status_copy_empty": "No courses to copy in the current results",
    "status_quick_paste_nothing": "The clipboard has no URL, cloud share text or image to add",
    "status_added": "Added: {title}",
    "status_updated": "Updated: {title}",
    "status_deleted": "Moved to the recycle bin: {title} (restore it from Recycle bin on the left)",
    "export_dialog_title": "Export CourseShelf backup",
    "export_dialog_filter": "ZIP backup (*.zip)",
    "export_default_filename": "courseshelf-backup-{date}.zip",
    "export_success_title": "Backup exported",
    "export_success_msg": "Exported {count} courses and their images to:\n{path}",
    "import_dialog_title": "Choose a backup to import",
    "import_dialog_filter": "ZIP backup (*.zip)",
    "import_mode_title": "How to import",
    "import_mode_prompt": "How should \"{filename}\" be imported?",
    "import_mode_merge_label": "Merge into my list (recommended)",
    "import_mode_merge_desc": "Keeps your current courses and adds the new ones from the backup; courses with the same URL are skipped.",
    "import_mode_replace_label": "Replace my whole list",
    "import_mode_replace_desc": "Removes all current courses and covers and uses only what's in the backup.",
    "import_btn_confirm": "Import",
    "import_btn_cancel": "Cancel",
    "import_replace_confirm_title": "Replace all your data?",
    "import_replace_action": "Replace everything",
    "import_replace_confirm_msg": "You chose \"Replace my whole list\".\n\nAll {current_count} courses in your list and their covers will be permanently deleted and replaced with the backup's data.\n(A safety backup is saved in the backups folder first.)\n\nReplace everything?",
    "import_success_title": "Backup imported",
    "import_merge_success_msg": "Merged: added {imported} courses, skipped {skipped} with URLs already in your list.",
    "import_replace_success_msg": "Replaced: loaded {imported} courses.",
    "settings_title": "Settings",
    "settings_nav_name": "Settings categories",
    "settings_general_group": "General",
    "settings_data_title": "Data folder",
    "settings_data_desc": "The course database (courses.db), covers (images/) and automatic backups (backups/) are kept in this folder. Installing a new version keeps all of it.",
    "settings_btn_open_folder": "Open folder",
    "settings_btn_open_backups": "Open backups",
    "settings_appearance_group": "Appearance",
    "settings_theme_label": "Theme",
    "settings_theme_system": "Match system",
    "settings_theme_light": "Light",
    "settings_theme_dark": "Dark",
    "settings_theme_high_contrast": "High contrast",
    "settings_family_label": "Color family",
    "settings_family_default": "Icon blue (default)",
    "settings_family_morandi_blue": "Morandi mist blue",
    "settings_family_morandi_sage": "Morandi sage",
    "settings_family_morandi_rose": "Morandi dusty rose",
    "settings_family_morandi_mauve": "Morandi mauve",
    "settings_family_morandi_oat": "Morandi oat",
    "settings_family_high_contrast_note": "High contrast uses fixed colors and ignores the color family.",
    "settings_material_label": "Window material",
    "settings_material_solid": "Solid (default)",
    "settings_material_mica": "Soft glass",
    "settings_material_acrylic": "Clear glass",
    "settings_material_desc": "Soft glass picks up the wallpaper color; clear glass shows what is behind the window.",
    "settings_material_unsupported": "Glass needs Windows 11 22H2 or later. This PC keeps the solid look.",
    "settings_material_high_contrast_note": "High contrast always uses a solid background.",
    "settings_material_windows_off": "Transparency is off in Windows, so the window stays solid. Turn on the switch below to see the glass.",
    "settings_material_paused": "Windows pauses transparency during energy saver and remote desktop, so the window stays solid until that ends.",
    "settings_transparency_label": "Transparency",
    "settings_transparency_desc": "{percent}%. Drag right for more glass; text stays readable even at the maximum.",
    "settings_transparency_off": "Available once a glass material is chosen and showing.",
    "settings_windows_transparency_label": "Windows transparency effects",
    "settings_windows_transparency_desc": "Needed to see the glass. The taskbar and other windows change too.",
    "settings_motion_label": "Animations",
    "settings_motion_on": "On (default)",
    "settings_motion_system": "Follow Windows",
    "settings_motion_off": "Off",
    "settings_motion_desc": "Windows, menus and panels open, close and switch smoothly.",
    "settings_motion_system_off": "\"Animation effects\" is turned off in Windows, so nothing is animated.",
    "settings_update_group": "About and updates",
    "settings_current_version_label": "Current version: v{version}",
    "settings_auto_check_checkbox": "Check for new versions in the background at startup",
    "settings_privacy_title": "Privacy policy",
    "settings_privacy_desc": "What stays on your computer, and what is used after you sign in to Google.",
    "settings_privacy_url": "https://a097437.github.io/CourseShelf/en/privacy.html",
    "settings_btn_check_now": "Check for updates now",
    "settings_btn_close": "Done",
    "update_checking_status": "Checking GitHub for the latest version...",
    "update_up_to_date_title": "You're up to date",
    "update_up_to_date_msg": "You already have the latest version (v{version}).",
    "update_check_failed_title": "Couldn't check for updates",
    "update_check_failed_msg": "Couldn't reach GitHub to check for the latest version:\n{error}\n\nOpen the GitHub Releases page in your browser instead?",
    "update_dialog_title": "Software update",
    "update_dialog_header": "Version v{latest} is available",
    "update_dialog_current": "You have v{current}",
    "update_dialog_safety_note": "Your courses and covers are backed up before updating, and all your data is kept.",
    "update_dialog_notes_label": "What's new",
    "update_dialog_notes_empty": "This version has no release notes. You can see it on GitHub.",
    "update_btn_install_now": "Update now",
    "update_btn_skip": "Skip this version",
    "update_btn_skip_tip": "Don't remind me about this version; notify me when a newer one is out",
    "update_skipped_status": "Skipped v{latest}. To update later, check for updates from More → Help",
    "update_btn_open_release": "Open GitHub download page",
    "update_btn_later": "Later",
    "update_progress_backup": "Saving a safety backup before updating...",
    "update_progress_downloading": "Downloading the installer... {percent}% ({downloaded_mb:.1f} / {total_mb:.1f} MB)",
    "update_progress_downloading_unknown": "Downloading the installer... ({downloaded_mb:.1f} MB so far)",
    "update_progress_launching": "Downloaded and verified, and your data is backed up. Starting the installer...",
    "update_download_failed_title": "Update download failed",
    "update_download_failed_msg": "Something went wrong downloading the installer:\n{error}\n\nYour data wasn't affected. Open the GitHub download page to download it yourself?",
    "error_dialog_title": "Something went wrong",
    "error_generic_header": "Something unexpected went wrong. CourseShelf caught the error safely.",
    "error_log_hint": "Details were written to the log file:\n{log_path}",
    "error_detail_label": "Error: ",
    # ---- v1.4 ----
    "action_copy_list_btn": "Copy list",
    "action_copy_selected_btn": "Copy selected ({count})",
    "title_folder_tools": "Local folder tools",
    "title_health": "Library health check",
    "title_reload": "Reload (F5)",
    "title_backup": "Back up and restore",
    "title_help": "Help and updates",
    "seg_view_grid": "Cards",
    "seg_view_list": "List",
    "btn_toggle_drawer": "Details",
    "tooltip_toggle_drawer": "Show or hide the details panel (Ctrl+I)",
    "action_toggle_drawer": "Show &details panel",
    "nav_section_quick": "Quick views",
    "nav_section_media": "Archive location",
    "nav_section_tags": "Tags",
    "nav_all": "All courses",
    "nav_board": "Pipeline board",
    "nav_board_tip": "Five columns by backup step; drag a course to change its status",
    "nav_browser": "Find courses",
    "nav_browser_tip": "Search course sites here and save the ones you like",
    "action_view_browser": "Find courses",
    "browser_title": "What do you want to learn?",
    "browser_intro": "Search course sites and save the ones you like.",
    "browser_search_hint": "Enter keywords or paste a link",
    "browser_search": "Search",
    "browser_sites": "Where to search",
    "browser_words": "Common keywords",
    "browser_word_tip": "Search for “{word}”",
    "browser_local_note": "Sign-ins and history stay on this computer.",
    "browser_site_google": "Google",
    "fmt_browser_site": "{site} {area}",
    "browser_site_tip": "Search the same keywords on another site",
    "browser_address": "Address or keywords",
    "browser_back": "Back",
    "browser_forward": "Forward",
    "browser_reload": "Reload",
    "browser_stop": "Stop loading",
    "browser_home": "Back to search",
    "browser_page": "Web page",
    "browser_translate": "Translate",
    "browser_translate_tip": "Show this site through Google Translate and remember the choice. The address and page content are sent to Google, and you can’t sign in while translating",
    "browser_translate_same": "This site is already in English",
    "browser_translate_search": "This site’s search results come out empty when translated. Open a course, then translate it",
    "browser_original_tip": "Show the original page",
    "browser_add": "Save course",
    "browser_add_tip": "Add a course from this page",
    "browser_add_list_tip": "Open a course first, then save it here",
    "browser_add_wishlist": "Add to wishlist",
    "browser_saved": "Saved",
    "browser_saved_tip": "“{title}” is already in your library. Select to view it",
    "browser_more": "More browsing options",
    "browser_open_outside": "Open in my browser",
    "browser_copy_address": "Copy link",
    "browser_address_copied": "Link copied",
    "browser_clear": "Clear browsing data…",
    "browser_clear_title": "Clear browsing data?",
    "browser_clear_body": "This signs you out of sites you used in Find courses and removes history and cached files. Your saved courses are not affected.",
    "browser_clear_btn": "Clear",
    "browser_cleared": "Browsing data cleared",
    "browser_clear_failed": "Couldn’t clear it now. Restart the app and try again",
    "browser_korean": "Korean",
    "browser_japanese": "Japanese",
    "browser_english": "English",
    "browser_chinese": "Chinese",
    "browser_word_changed": "Searching in {language}: “{words}”",
    "browser_word_missing": "{site} needs {language} keywords. Try {language}, or pick a common keyword.",
    "browser_resume": "Return to the page",
    "browser_unavailable": "The built-in browser isn’t available on this computer, so the page opened in your usual browser.",
    "browser_crashed": "The page stopped working",
    "browser_crashed_body": "Your saved courses are not affected. Reload to continue.",
    "browser_retry": "Reload",
    "nav_collapse": "Collapse sidebar (Ctrl+B)",
    "nav_expand": "Expand sidebar (Ctrl+B)",
    "nav_wishlist": "Wishlist",
    "nav_expiring": "Links expiring",
    "nav_pending_work": "To organize",
    "nav_needs_refill": "Needs files",
    "nav_cloud": "In my cloud",
    "nav_wishlist_tip": "Courses you want but have not bought; excluded from spending and download counts",
    "nav_expiring_tip": "Source link expires within 3 days or already expired, and the download is not finished",
    "nav_pending_work_tip": "Downloaded, but not yet extracted, organized or uploaded",
    "nav_needs_refill_tip": "Ongoing series, missing subtitles or damaged files",
    "nav_cloud_tip": "Uploaded to your own cloud, or with a personal archive link",
    "nav_media_all": "All locations",
    "nav_media_empty": "No course has an archive drive yet",
    "nav_tags_hint": "Click tags to filter; you can pick several",
    "drawer_empty_title": "No course selected",
    "drawer_empty_body": "Click a course to see its details here.\nDouble-click or press Ctrl+E to edit.",
    "drawer_collapse_tip": "Hide the details panel",
    "drawer_section_links": "Links",
    "drawer_section_local": "Local files & archive",
    "drawer_section_notes": "Notes",
    "drawer_source_link": "Course page",
    "drawer_cloud_link": "Source cloud",
    "drawer_archive_link": "My archive",
    "drawer_resource_unnamed": "Resource {n}",
    "drawer_passcode": "Code {code}",
    "drawer_btn_open": "Open",
    "drawer_btn_copy": "Copy",
    "drawer_btn_copy_passcode": "Copy code",
    "drawer_btn_copy_archive_pwd": "Copy archive password",
    "drawer_btn_open_folder": "Open folder",
    "drawer_copied": "Copied",
    "drawer_folder_scan": "{size} · {videos} videos",
    "drawer_folder_archives": "The folder still has archive files to clean up",
    "drawer_folder_not_scanned": "Folder not scanned yet",
    "drawer_media_label": "Archive drive",
    "drawer_volume": "Volume",
    "drawer_channel": "Channel",
    "drawer_date": "Date",
    "drawer_price": "Price",
    "drawer_expiry_expired": "Source link expired on {date}",
    "drawer_expiry_soon": "Source link expires on {date} ({days} days left). Download it soon.",
    "drawer_expiry_today": "Source link expires today ({date}). Download it soon.",
    "drawer_expiry_set": "Source link expires on {date}",
    "drawer_btn_edit": "Edit",
    "drawer_no_notes": "No notes",
    "drawer_section_outline": "Description & syllabus",
    "drawer_outline_show": "Show",
    "drawer_outline_hide": "Hide",
    "drawer_outline_show_name": "Show description and syllabus",
    "drawer_outline_hide_name": "Hide description and syllabus",
    "drawer_outline_none": "Nothing saved yet. Edit the course to read it from the page or paste it in.",
    "drawer_outline_copy": "Copy as text",
    "drawer_outline_description": "Description",
    "drawer_outline_syllabus": "Syllabus",
    "drawer_outline_match": "Matches for \"{keyword}\":",
    "drawer_open_url_disabled_tip": "Only https:// links can be opened",
    "integrity_unknown": "Not checked",
    "integrity_verified": "Complete, verified",
    "integrity_ongoing": "Ongoing, more files due",
    "integrity_defective": "Missing subtitles / damaged",
    "ownership_owned": "Owned",
    "ownership_wishlist": "Wishlist",
    "card_expired": "Link expired",
    "card_expires_in": "{days} days left",
    "card_expires_today": "Expires today",
    "card_folder_info": "{size} · {videos} videos",
    "card_folder_archives": "Archives left",
    "qa_open_url": "Open course page",
    "qa_open_folder": "Open local folder",
    "qa_copy_code": "Copy code",
    "qa_edit": "Edit",
    "qa_next_step": "Move to next step: {lane}",
    "batch_select_all": "Select page",
    "batch_clear": "Clear selection",
    "batch_set_status": "Download status",
    "batch_add_tags": "Add tags…",
    "batch_organize": "Organize",
    "batch_move_owned": "Move to owned",
    "batch_move_wishlist": "Move to wishlist",
    "batch_delete": "Move to recycle bin",
    "batch_tags_title": "Add tags",
    "batch_tags_action": "Add tags",
    "batch_tags_prompt": "Tags to add to {count} courses (comma-separated):",
    "batch_delete_title": "Move to recycle bin",
    "batch_delete_msg": "Move the {count} selected courses to the recycle bin?\nYou can restore them from Recycle bin on the left.",
    "status_batch_updated": "Updated {count} courses",
    "status_batch_deleted": "Moved {count} courses to the recycle bin",
    "form_section_basic": "Basics",
    "form_section_cloud": "Cloud download",
    "form_section_files": "Files & backups",
    "form_section_purchase": "Purchase & status",
    "form_section_notes": "Notes & syllabus",
    "form_nav_name": "Course detail categories",
    "form_description_label": "Description:",
    "form_description_placeholder": "Saved when the page is read. You can also paste it here...",
    "form_syllabus_label": "Syllabus:",
    "form_syllabus_placeholder": "Chapters or lessons, one per line...",
    "form_btn_fetch_outline": "Read from page again",
    "form_btn_fetch_outline_busy": "Reading...",
    "form_btn_fetch_outline_tip": "Read the description and syllabus from the course page again",
    "outline_hint": "Kept as plain text, so you can still read and search it after the page is gone.",
    "outline_captured_at": "Captured {date}",
    "outline_need_url": "Enter the course link first.",
    "outline_loading": "Reading the description and syllabus in the background...",
    "outline_done": "Captured. Click Save to keep it.",
    "outline_done_no_syllabus": "Found a description but no syllabus. You can paste one in.",
    "outline_not_found": "No description or syllabus found. The page may be gone or need a login. Nothing was changed.",
    "outline_same": "This already matches the page.",
    "outline_kept": "Your existing text was kept.",
    "outline_overwrite_title": "Replace with the page's text?",
    "outline_overwrite_msg": "The page's text is different. Replacing it overwrites the current description and syllabus.",
    "outline_overwrite_action": "Replace",
    "form_archive_url_label": "My archive:",
    "form_archive_url_placeholder": "Your own copy, e.g. a Google Drive link",
    "form_expires_label": "Link expires:",
    "form_date_unset": "Not set",
    "form_btn_clear_date": "Clear",
    "form_resources_label": "Extra resources:",
    "form_resources_hint": "E.g. a brush pack, subtitle patch or a second share link. Paste a whole share message to split out the code.",
    "res_col_label": "Name",
    "res_col_url": "Link",
    "res_col_passcode": "Code",
    "res_col_archive": "Archive password",
    "form_btn_add_resource": "+ Add resource",
    "form_btn_remove_resource": "Remove selected",
    "res_empty": "No extra resources yet",
    "form_ownership_label": "Ownership:",
    "form_channel_label": "Bought from:",
    "form_channel_placeholder": "E.g. official site, a reseller, group buy",
    "form_purchase_date_label": "Bought on:",
    "form_integrity_label": "File integrity:",
    "form_media_label": "Archive drive:",
    "form_media_placeholder": "E.g. HDD-01",
    "menu_tools": "Tools",
    "action_scan_all_folders": "Scan all local folders",
    "action_scan_checked_folders": "Scan folders of checked courses",
    "action_relocate_folders": "Find moved folders again",
    "action_rename_folders": "Rename folders by template…",
    "action_extract_archives": "Extract archives in folder…",
    "action_view_tree": "View folder tree",
    "context_folder_menu": "Local folder",
    "context_scan_folder": "Scan folder",
    "batch_folder": "Local folders",
    "scan_progress": "Scanning folders {done}/{total}: {title}",
    "scan_btn_cancel": "Cancel",
    "scan_done": "Scan finished: {ok} folders, {relocated} moved, {failed} not found",
    "scan_cancelled": "Scan cancelled",
    "scan_none": "No course has a local folder set",
    "scan_busy": "A scan is already running",
    "scan_relocated_one": "The folder moved; updated to: {path}",
    "folder_drive_offline_title": "Drive not connected",
    "folder_drive_offline_msg": "This folder is on the drive \"{label}\", which isn't connected.\n\nConnect the drive and try again.\n\n{path}",
    "folder_unknown_drive": "(unnamed drive)",
    "drawer_btn_scan": "Scan",
    "drawer_btn_rename": "Rename",
    "drawer_btn_extract": "Extract",
    "drawer_btn_tree": "Tree",
    "drawer_scanned_at": "Scanned {date}",
    "drawer_volume_serial": "Drive serial {serial}",
    "tree_title": "Folder tree: {title}",
    "tree_filter_placeholder": "Filter file names…",
    "tree_empty": "No tree yet. Scan the folder first.",
    "tree_summary": "{size} · {videos} videos · scanned {date} (viewable even when the drive is unplugged)",
    "tree_btn_copy": "Copy tree",
    "tree_btn_close": "Close",
    "rename_title": "Rename folders by template",
    "rename_template_label": "Name template:",
    "rename_fields_hint": "Fields: {instructor}, {title}, {platform}, {channel} (bought from), {purchase_date}, {year}, {media} (archive drive), {id}",
    "rename_col_course": "Course",
    "rename_col_old": "Current name",
    "rename_col_new": "New name",
    "rename_status_unchanged": "Unchanged",
    "rename_status_missing": "Folder not found",
    "rename_status_conflict": "Name taken; number added",
    "rename_status_no_folder": "No folder set",
    "rename_summary": "{count} folders will be renamed",
    "rename_btn_apply": "Rename",
    "rename_btn_cancel": "Cancel",
    "rename_failed": "These folders couldn't be renamed (they may be open in another program):\n\n{items}",
    "rename_done": "Renamed {count} folders",
    "extract_title": "Extract: {title}",
    "extract_tool_label": "Extractor:",
    "extract_password_label": "Password:",
    "extract_dest_label": "Extract to:",
    "extract_dest_here": "The archive's folder",
    "extract_dest_subfolder": "A subfolder named after the archive",
    "extract_recursive": "Include archives in subfolders",
    "extract_trash_after": "Move archives to the Recycle Bin when all succeed",
    "extract_advance_status": "Set the download status to \"{status}\" when done",
    "extract_files_label": "Archives to extract (first volume only for split sets):",
    "extract_no_archives": "No .zip, .rar or .7z archives in this folder.",
    "extract_no_tool": "7-Zip or Bandizip wasn't found. Install one, or set the path to 7z.exe / bz.exe in Settings → Course folders.",
    "extract_btn_start": "Extract",
    "extract_btn_stop": "Stop",
    "extract_btn_close": "Close",
    "extract_running": "Extracting {index}/{total}: {name}",
    "extract_wrong_password": "Wrong password: {name}\nCheck the password and try again.",
    "extract_failed": "Failed to extract: {name}",
    "extract_all_done": "All {count} archives extracted",
    "extract_partial": "{ok} extracted, {failed} failed",
    "extract_stopped": "Stopped",
    "extract_trashed": "Moved {count} archives to the Recycle Bin",
    "settings_folder_group": "Course folders",
    "settings_template_label": "Folder name template",
    "settings_extractor_label": "Extractor",
    "settings_extractor_auto": "Detect automatically",
    "settings_extractor_browse": "Browse…",
    "settings_extractor_found": "Found: {name} ({path})",
    "settings_extractor_missing": "Neither 7-Zip nor Bandizip was found",
    "settings_extractor_filter": "Extractor (7z.exe bz.exe 7za.exe)",
    "action_upload_rclone": "Upload to cloud with Rclone…",
    "action_copy_rclone_command": "Copy rclone upload command",
    "action_show_upload_log": "Upload progress and log",
    "drawer_btn_upload": "Upload",
    "drawer_btn_rclone_cmd": "Copy command",
    "upload_title": "Upload to your cloud with Rclone",
    "upload_exe_label": "rclone:",
    "upload_remote_label": "Remote destination:",
    "upload_extra_label": "Extra flags:",
    "upload_remote_invalid": "Enter an rclone remote as \"remote:path\", for example gdrive:Courses/",
    "upload_col_course": "Course",
    "upload_col_folder": "Local folder",
    "upload_col_dest": "Destination",
    "upload_col_state": "Status",
    "upload_dry_run": "Dry run first (--dry-run: list what would be copied without uploading)",
    "upload_update_status": "When done, set the status to \"Uploaded to cloud\" (\"Cloud + HDD\" if already archived to a drive)",
    "upload_backfill": "When done, fill in the personal archive link with the remote path",
    "upload_backfill_tip": "Courses that already have an https share link keep it",
    "upload_command_label": "Matching rclone commands (you can run them in a terminal yourself):",
    "upload_btn_copy_command": "Copy commands",
    "upload_btn_cancel": "Cancel",
    "upload_btn_start": "Start upload",
    "upload_btn_dry_run": "Start dry run",
    "upload_btn_log": "Log",
    "upload_btn_stop": "Stop",
    "upload_btn_stop_all": "Stop all",
    "upload_btn_clear_finished": "Clear finished",
    "upload_btn_copy_log": "Copy log",
    "upload_btn_close": "Close",
    "upload_log_title": "Upload progress and log",
    "upload_idle": "No upload in progress",
    "upload_state_queued": "Queued",
    "upload_state_running": "Uploading {percent}%",
    "upload_state_ok": "Done",
    "upload_state_dry_ok": "Dry run done",
    "upload_state_cancelled": "Cancelled",
    "upload_state_failed": "Failed",
    "upload_eta": "ETA {eta}",
    "upload_status_running": "Uploading {index}/{total}: {title}",
    "upload_log_start": "▶ Uploading \"{title}\" → {dest}",
    "upload_log_dry_suffix": " (dry run)",
    "upload_log_ok": "✔ \"{title}\" done",
    "upload_log_cancelled": "■ \"{title}\" cancelled",
    "upload_log_failed": "✖ \"{title}\" failed: {message}",
    "upload_failed_start": "Could not start rclone. Check its path in Settings → Cloud upload",
    "upload_failed_crash": "rclone exited unexpectedly",
    "upload_queued": "Added {count} courses to the upload queue",
    "upload_already_queued": "These courses are already in the upload queue",
    "upload_all_done": "Uploads finished: {ok} done, {failed} failed, {cancelled} cancelled",
    "upload_quit_title": "Upload in progress",
    "upload_quit_yes": "Stop and quit",
    "upload_quit_no": "Keep uploading",
    "upload_quit_msg": "{count} courses are still uploading or waiting.\n\nQuitting now stops the upload. Next time, files that were already copied are skipped.\n\nQuit anyway?",
    "rclone_command_copied": "Copied {count} rclone commands",
    "rclone_remote_missing_title": "No remote destination set",
    "rclone_remote_missing_msg": "Set a default Rclone remote in Settings → Cloud upload first, for example gdrive:Courses/.",
    "rclone_missing_title": "rclone not found",
    "rclone_missing_msg": "Uploading to your cloud needs rclone, which wasn't found on this computer.\n\nDownload it from the rclone website, or run this in a terminal:\nwinget install Rclone.Rclone\n\nAfter installing, run rclone config to add your cloud account. If rclone isn't on PATH, set the path to rclone.exe in Settings → Cloud upload.\n\nEverything else keeps working.",
    "rclone_missing_open_settings": "Open Settings",
    "rclone_missing_open_download": "Open download page",
    "rclone_exit_1": "Syntax or usage error (code {code})",
    "rclone_exit_2": "An error occurred (code {code}). See the log",
    "rclone_exit_3": "Directory not found (code {code})",
    "rclone_exit_4": "File not found (code {code})",
    "rclone_exit_5": "Temporary error; try again later (code {code})",
    "rclone_exit_6": "Some files failed to transfer (code {code})",
    "rclone_exit_7": "Fatal error, such as an account or config problem (code {code})",
    "rclone_exit_8": "Transfer limit exceeded (code {code})",
    "rclone_exit_9": "No files were transferred (code {code})",
    "rclone_exit_other": "rclone exited with code {code}",
    "nav_section_cloud": "Google Drive",
    "cloud_sign_in": "Sign in to Google",
    "cloud_sign_in_hint": "After signing in, drag courses onto a folder here to upload them.",
    "cloud_signing_in": "Finish signing in in your browser…",
    "cloud_offline_hint": "Can't reach Google. Showing the folders from last time.",
    "cloud_all": "All Drive folders",
    "cloud_all_tip": "Don't filter by Drive folder",
    "cloud_folder_tip": "{path}\nDrag courses here to upload them",
    "cloud_folder_tip_readonly": "{path}\nYou can't add files to this folder",
    "cloud_add_tip": "Add a Drive folder",
    "cloud_new_folder": "New Drive folder…",
    "cloud_new_subfolder": "New folder inside…",
    "cloud_new_title": "New Drive folder",
    "cloud_pick_folders": "Add existing Drive folders…",
    "cloud_pick_title": "Add existing Drive folders",
    "cloud_pick_msg": "Your browser will open. Select one or more folders on Google's page.\n\nYou can then upload courses into them, but files and subfolders already inside aren't listed. Select any subfolders you need as well.",
    "cloud_pick_action": "Open browser",
    "cloud_rename": "Rename…",
    "cloud_rename_title": "Rename Drive folder",
    "cloud_open_folder": "Open in browser",
    "cloud_refresh": "Refresh",
    "cloud_upload_checked": "Upload checked courses here ({count})",
    "cloud_upload_to": "Upload to Google Drive",
    "cloud_confirm_title": "Upload to “{name}”",
    "cloud_confirm_count": "{count} course folders will be uploaded, {size} in total.",
    "cloud_confirm_count_only": "{count} course folders will be uploaded.",
    "cloud_confirm_count_partial": "{count} course folders will be uploaded. Known size: {size}. {unknown} haven't been scanned yet.",
    "cloud_confirm_skipped": "{count} more have no available local folder or are already uploading, and will be skipped.",
    "cloud_confirm_free": "Free space in Drive: {size}.",
    "cloud_confirm_note": "Files are copied; nothing is deleted from this computer or Drive. Files in Drive with the same name but different content are updated to match this computer.",
    "cloud_no_folder_title": "Nothing to upload",
    "cloud_folder_unset": "\"{title}\" doesn't have a folder on this computer yet.",
    "cloud_folder_lost": "The folder for \"{title}\" can't be found:\n{path}",
    "cloud_folder_unset_many": "None of these {count} courses has an available folder. You'll be asked to choose them one by one.",
    "cloud_folder_pick_note": "Your choice is saved to the course, then uploaded to \"{name}\".\n\nIf the files are still on another cloud service, download them to this computer first.",
    "cloud_folder_pick": "Choose folder…",
    "cloud_folder_pick_title": "Choose the folder for \"{title}\"",
    "cloud_resource_label": "Google Drive",
    "cloud_signed_in": "Signed in to Google Drive: {email}",
    "cloud_signed_out": "Signed out. Your files in Drive are still there.",
    "cloud_sign_out": "Sign out",
    "cloud_page_ok_title": "Sign-in complete",
    "cloud_page_ok_text": "You can close this tab and return to CourseShelf.",
    "cloud_page_failed_title": "Sign-in not completed",
    "cloud_page_failed_text": "You can close this tab, return to CourseShelf and try again.",
    "cloud_err_offline": "Can't reach Google. Check your connection and try again",
    "cloud_err_signed_out": "Your Google sign-in has expired. Please sign in again",
    "cloud_err_full": "Not enough space in Google Drive",
    "cloud_err_gone": "This Drive folder can't be found. It may have been deleted",
    "cloud_err_busy": "Google is busy. Please try again later",
    "cloud_err_denied": "Google sign-in wasn't completed",
    "cloud_err_timed_out": "Sign-in took too long and was canceled",
    "cloud_err_wrong_account": "You chose a different Google account. Use the one you signed in with",
    "cloud_err_browser": "Couldn't open your browser. Set a default browser first",
    "cloud_err_other": "Something went wrong with Google Drive. See the error log for details",
    "cloud_err_files": "{count} files weren't uploaded. See the upload log for details",
    "settings_cloud_desc_out": "Sign in to upload courses straight to your own Drive.",
    "settings_rclone_section": "Upload to other clouds with rclone (advanced; not needed for Google Drive)",
    "settings_cloud_desc_in": "{email}, {used} of {total} used",
    "settings_cloud_desc_in_unlimited": "{email}, {used} used",
    "settings_rclone_group": "Cloud upload",
    "settings_rclone_path_label": "rclone program",
    "settings_rclone_auto": "Find automatically",
    "settings_rclone_filter": "rclone (rclone.exe)",
    "settings_rclone_found": "Found: {path}",
    "settings_rclone_missing": "rclone not found (other features are unaffected)",
    "settings_rclone_remote_label": "Default remote",
    "settings_rclone_remote_placeholder": "E.g. gdrive:Courses/",
    "settings_rclone_args_label": "Extra flags",
    "settings_rclone_args_placeholder": "E.g. --transfers 4 --bwlimit 20M",
    "settings_rclone_hint": "Each course goes to \"remote/folder name\" with rclone copy, which never deletes files already in the cloud.",
    "settings_rclone_test": "Check remotes",
    "settings_rclone_testing": "Reading rclone remotes…",
    "settings_rclone_remotes": "Remotes configured in rclone: {names}",
    "settings_rclone_no_remotes": "rclone has no remotes yet. Run rclone config in a terminal first",
    "settings_rclone_remote_not_found": "Note: rclone has no remote named \"{name}\"",
    "settings_rclone_remote_invalid": "The remote should look like \"remote:path\"",
    "settings_rclone_test_failed": "Could not run rclone: {error}",
    "action_batch_check": "Batch duplicate check…",
    "btn_batch_check": "Batch check",
    "tooltip_batch_check": "Paste a seller's course list and see which ones you already own (Ctrl+Shift+D)",
    "batch_check_title": "Check a list before buying",
    "batch_check_hint": "One course per line. Mix course URLs, Baidu or Google Drive links and plain course names; lines that only hold a passcode are skipped.",
    "batch_check_placeholder": "For example:\nhttps://coloso.global/products/…\nhttps://pan.baidu.com/s/1xxxx passcode: abcd\nPainting light and shadow, advanced",
    "batch_check_paste": "Paste",
    "batch_check_clear": "Clear",
    "batch_check_run": "Check",
    "batch_check_stop": "Stop",
    "batch_check_line_count": "{count} courses",
    "batch_check_running": "Checking… {done} of {total}",
    "batch_check_empty": "Nothing to check",
    "batch_check_summary": "{total} courses: {owned} owned, {similar} possible duplicates, {wishlist} on wishlist, {not_owned} not owned",
    "batch_check_cat_owned": "Already owned",
    "batch_check_cat_similar": "Possible duplicate",
    "batch_check_cat_wishlist": "On your wishlist",
    "batch_check_cat_not_owned": "Not owned",
    "batch_check_cat_count": "{name} ({count})",
    "batch_check_col_input": "Your list",
    "batch_check_col_match": "Course in your library",
    "batch_check_col_reason": "Matched by",
    "batch_check_reason_url": "Same course URL",
    "batch_check_reason_cloud": "Same cloud link",
    "batch_check_reason_name": "Similar name, {percent}%",
    "batch_check_wishlist_suffix": " (wishlist)",
    "batch_check_copy_not_owned": "Copy not-owned list",
    "batch_check_include_wishlist": "Include wishlist items",
    "batch_check_copied": "Copied {count} not-owned lines",
    "batch_check_nothing_to_copy": "Nothing to copy: you own all of them",
    "batch_check_close": "Close",
    "batch_check_open_tip": "Double-click to select this course in the main window",
    "batch_check_not_found_in_view": "This course was hidden by the current filters, so the filters were cleared",
    "action_mark_purchased": "Mark as purchased…",
    "drawer_btn_mark_purchased": "Mark as purchased",
    "purchase_dialog_title": "Mark as purchased",
    "purchase_dialog_intro": "\"{title}\" moves from your wishlist to purchased and starts counting toward spending. You can fill in the price and download link now.",
    "purchase_dialog_confirm": "Mark as purchased",
    "purchase_cloud_parsed": "Passcode or archive password taken from the shared text",
    "purchase_done": "Moved \"{title}\" to purchased",
    "filter_integrity_all": "File integrity",
    "filter_channel_all": "All channels",
    "filter_channel_none": "(No channel)",
    "filter_search_outlines": "Include syllabus text",
    "filter_search_outlines_tip": "Also search course descriptions and syllabuses",
    "settings_language_label": "Language / 語言",
    "settings_language_restart": "The new language applies after you restart CourseShelf.",
    "settings_autostart_label": "Start with Windows",
    "settings_autostart_desc": "Open CourseShelf automatically after you sign in to Windows.",
    "settings_autostart_unavailable": "Only available in the installed version.",
    "settings_autostart_failed": "Couldn't change this setting: {error}",
    "settings_language_changed": "Language changed to {language}. Restart CourseShelf to apply it",
    "price_free": "Free",
    "badge_sub_zh_tw": "Trad. CN subs",
    "badge_sub_zh_cn": "Simp. CN subs",
    "badge_sub_machine_zh": "AI subs",
    "badge_sub_foreign": "Orig. subs",
    "badge_sub_none": "No subs",
    "badge_baidu": "Baidu",
    "cloud_provider_baidu": "Baidu Netdisk",
    "cloud_provider_gdrive": "Google Drive",
    "cloud_provider_quark": "Quark Drive",
    "cloud_provider_aliyun": "Aliyun Drive",
    "cloud_provider_other": "Cloud link",
    "cloud_provider_generic": "cloud",
    "cloud_share_source": "Cloud source: {provider}",
    "fmt_paren": "{text} ({note})",
    "nav_section_expanded": "Expanded",
    "nav_section_collapsed": "Collapsed",
    "btn_more": "More",
    "btn_window_minimize": "Minimize",
    "btn_window_maximize": "Maximize",
    "btn_window_restore": "Restore",
    "btn_window_close": "Close",
    "btn_dismiss": "Dismiss",
    "severity_warning": "Warning",
    "search_clear": "Clear search",
    "field_clear": "Clear text",
    "msg_btn_ok": "OK",
    "msg_btn_close": "Close",
    "error_details_label": "Details",
    "search_submit": "Search",
    "filter_download_name": "Download status",
    "filter_watch_name": "Watch progress",
    "filter_attr_name": "Subtitles and extras",
    "filter_integrity_name": "Completeness",
    "filter_channel_name": "Purchase source",
    "sort_name": "Sort by",
    "view_mode_name": "View",
    "info_expiring_title": "Links expiring or expired: {count}",
    "info_expiring_message": "Download them soon.",
    "info_expiring_view": "Show",
    "card_uploading": "Uploading {percent}%",
    "step_download": "Download",
    "step_extract": "Extract",
    "step_upload": "Upload",
    "step_archive": "Archive",
    "step_dual_backup": "2 copies",
    "board_lane_download": "To download",
    "board_hint_download": "Next: download to this PC",
    "board_hint_extract": "Next: extract and sort",
    "board_hint_upload": "Next: upload to the cloud",
    "board_hint_cloud": "Next: back up to a drive",
    "board_hint_archive": "Drive {drive} · 2 backups {dual}",
    "board_lane_tip": "{name}: {count} courses, {percent}%",
    "board_empty": "Drag courses here",
    "board_moved_one": "Moved \"{title}\" to \"{lane}\"",
    "board_moved_many": "Moved {count} courses to \"{lane}\"",
    "board_undo": "Undo move",
    "board_undone": "Moved back",
    "board_check_lane": "Check all {count} in this column",
    "board_uncheck_lane": "Uncheck this column",
    "step_accessible": "Backup steps: {done} of {total} done, now {name}",
    "drawer_section_steps": "Backup steps",
    "drawer_step_of": "Step {step} of {total}",
    "drawer_steps_done": "All done",
    "drawer_watch": "Watched",
    "drawer_subtitle": "Subtitles",
    "drawer_assets": "Extras",
    "drawer_integrity": "Completeness",
    "drawer_added_label": "Added",
    "drawer_delete_course": "Move to recycle bin",
    "fmt_status_separator": " | ",
    "fmt_name_separator": " | ",
    "action_health_check": "Library health check…",
    "health_title": "Library health check",
    "health_tabs_name": "Check categories",
    "health_tab_folders": "Folders",
    "health_tab_duplicates": "Duplicates",
    "health_tab_images": "Unused images",
    "health_btn_rerun": "Check again",
    "health_btn_stop": "Stop",
    "health_btn_close": "Close",
    "health_checking": "Checking…",
    "health_running": "Reading courses…",
    "health_stage_folders": "Checking folders: {done} / {total}",
    "health_stage_duplicates": "Comparing courses: {done} / {total}",
    "health_not_checked": "Not checked yet",
    "health_stopped": "Click Check again to start. Checking doesn't change anything.",
    "health_summary": "Problems found: {count}. Space to free: {size}",
    "health_all_good": "No problems found",
    "health_checked_at": "Checked at {time}",
    "health_offline_note": "{count} more on drives that aren't connected, so they can't be checked",
    "health_folder_hint": "Course folders that were moved, renamed or got a new drive letter. Drives that aren't connected are listed but not counted as problems.",
    "health_folder_none": "All course folders were found",
    "health_col_course": "Course",
    "health_col_state": "Status",
    "health_col_path": "Folder",
    "health_state_missing": "Missing or renamed",
    "health_state_missing_tip": "The drive is connected, but this folder isn't there",
    "health_state_relocated": "Drive letter changed",
    "health_state_relocated_tip": "The same drive has a new letter, and the folder was found there",
    "health_state_offline": "Drive not connected",
    "health_state_offline_tip": "The external drive or network location isn't connected, so it can't be checked now",
    "health_new_path": "{old} → {new}",
    "health_btn_rebind": "Choose folder…",
    "health_btn_use_new": "Use new location",
    "health_btn_clear_path": "Clear path",
    "health_btn_edit": "Edit course",
    "health_pick_folder": "Choose this course's current folder",
    "health_clear_title": "Clear folder path?",
    "health_clear_msg": "This clears the saved folder path of courses: {count}.\nScanned folder trees are kept, and files on your drives aren't touched.",
    "health_clear_offline": "The drive isn't connected for {count} of them, so the folder may still exist.",
    "health_changed_title": "Course has changed",
    "health_changed_msg": "This course was edited or deleted after the check. Checking again.",
    "health_dup_hint": "Select a group to compare side by side. If they aren't the same course, mark them and they won't be listed again.",
    "health_dup_none": "No possible duplicates",
    "health_col_count": "Courses",
    "health_col_reason": "Reason",
    "health_group_size": "{count}",
    "health_reason_exact": "Same course or cloud link",
    "health_reason_similar": "Similar name: {percent}%",
    "health_compare_name": "Side-by-side comparison",
    "health_more_courses": "{count} more",
    "health_empty_value": "Not set",
    "health_field_instructor": "Artist",
    "health_field_status": "Status",
    "health_field_cloud": "Cloud",
    "health_field_url": "Link",
    "health_btn_ignore": "Not duplicates",
    "health_btn_restore": "Show marked pairs again ({count})",
    "health_btn_delete": "Delete",
    "health_image_hint": "Covers and thumbnails that no course uses. New files and files this app didn't create are listed but never deleted.",
    "health_image_none": "No unused images",
    "health_col_file": "File",
    "health_col_kind": "Type",
    "health_col_size": "Size",
    "health_kind_cover": "Cover",
    "health_kind_thumb": "Thumbnail",
    "health_file_removable": "Can be deleted",
    "health_file_recent": "New, kept for now",
    "health_file_unknown": "Not created by this app, kept",
    "health_btn_clean": "Delete all unused images",
    "health_image_total": "Files: {count}, {size}",
    "health_image_listed": "Only the first {count} are listed",
    "health_clean_title": "Delete unused images",
    "health_clean_msg": "This permanently deletes files: {count}, freeing {size}.\nThey don't go to the Recycle Bin, and this can't be undone.",
    "health_clean_action": "Delete permanently",
    "health_cleaning": "Deleting images…",
    "health_clean_done": "Files deleted: {count}. Space freed: {size}.",
    "health_clean_failed": "Files in use or that couldn't be deleted, skipped: {count}",
    "fmt_list_separator": ", ",
    "placeholder_course_label": "Course",
    "err_import_mode": "Unsupported import mode: {mode}",
    "err_backup_not_zip": "That file isn't a valid ZIP backup.",
    "err_backup_no_data": "The backup has no data.json.",
    "err_backup_bad_data": "data.json is invalid: the courses list is missing.",
    "err_backup_bad_entry": "Course {index} in data.json is invalid.",
    "err_backup_entry_no_title": "Course {index} in data.json has no title.",
    "err_backup_read": "Couldn't read the backup: {error}",
    "err_title_required": "A course title is required.",
    "err_course_not_found": "No course with ID {course_id}.",
    "err_image_not_found": "Image file not found: {path}",
    "err_image_empty": "The image is empty.",
    "err_image_format": "Unsupported image format: {format}",
    "err_image_format_unknown": "unknown",
    "err_image_unreadable": "Couldn't read the image. Make sure the file isn't damaged and is a supported format.",
    "err_ocr_empty": "The image is empty",
    "err_ocr_no_powershell": "PowerShell wasn't found, so Windows offline OCR can't run",
    "err_ocr_failed": "Windows OCR failed",
    "err_invalid_url": "Invalid URL",
    "err_update_redirect_version": "Couldn't read the latest version number from GitHub's redirect.",
    "err_update_rate_limited": "GitHub's API rate limit was hit and the fallback check also failed: {error}",
    "err_update_http": "GitHub returned an error (HTTP {code})",
    "err_update_bad_payload": "GitHub returned data in an unexpected format.",
    "err_update_no_tag": "The GitHub release has no valid version tag.",
    "err_update_unsafe_url": "The installer URL isn't safe, so the download was stopped.",
    "err_update_not_exe": "The downloaded file isn't a valid Windows program (a firewall may have blocked it, or it's damaged).",
    "err_update_size": "The installer size doesn't match (expected {expected} bytes, got {actual} bytes).",
    "err_update_sha256": "The installer failed its SHA-256 check, so it wasn't run.",
    "err_update_no_installer": "No valid installer found: {path}",
    "sort_updated": "Date modified",
    "sort_rating": "Rating",
    "sort_size": "File size",
    "sort_purchased": "Purchase date",
    "sort_manual": "Manual order",
    "sort_random": "Random",
    "sort_is_descending": "Largest or newest first",
    "sort_is_ascending": "Smallest or oldest first",
    "sort_direction_name": "Sort direction",
    "sort_shuffle_again": "Shuffle again",
    "sort_manual_hint": "Manual order: drag courses to rearrange them",
    "manual_move": "Change position",
    "manual_first": "Move to start",
    "manual_earlier": "Move earlier",
    "manual_later": "Move later",
    "manual_last": "Move to end",
    "filter_clear": "Clear",
    "filter_added_name": "Date added",
    "filter_added_all": "Any date added",
    "filter_added_today": "Added today",
    "filter_added_week": "Added in the last 7 days",
    "filter_added_month": "Added in the last 30 days",
    "filter_added_year": "Added this year",
    "filter_size_name": "File size",
    "filter_size_all": "Any file size",
    "filter_size_small": "Under 5 GB",
    "filter_size_medium": "5–20 GB",
    "filter_size_large": "20 GB or more",
    "filter_size_unknown": "No file size yet",
    "rating_name": "Rating",
    "form_rating_label": "Rating:",
    "rating_none": "Not rated",
    "rating_star": "★{count}",
    "rating_value": "{count} of 5 stars",
    "rating_tip": "Click a star to rate; click it again to clear",
    "status_rated": "Rating updated",
    "color_name": "Cover color",
    "color_mono": "Black & white",
    "color_black": "Black",
    "color_white": "White",
    "color_gray": "Gray",
    "color_brown": "Brown",
    "color_pink": "Pink",
    "color_red": "Red",
    "color_orange": "Orange",
    "color_yellow": "Yellow",
    "color_green": "Green",
    "color_teal": "Teal",
    "color_blue": "Blue",
    "color_purple": "Purple",
    "color_custom": "Custom color…",
    "color_custom_title": "Custom cover color",
    "color_custom_hint": "Shows courses whose covers contain a similar color.",
    "color_custom_apply": "Apply",
    "color_custom_cancel": "Cancel",
    "color_label_hex": "Hex",
    "color_label_red": "Red",
    "color_label_green": "Green",
    "color_label_blue": "Blue",
    "color_label_value": "Value",
    "nav_trash": "Recycle bin",
    "nav_trash_tip": "Deleted courses you can restore or remove for good",
    "trash_bar_title": "Courses in the recycle bin are hidden everywhere else",
    "trash_bar_message": "Restore them or delete them for good. Nothing is removed automatically.",
    "trash_empty_btn": "Empty recycle bin",
    "trash_page_title": "The recycle bin is empty",
    "trash_page_body": "Courses you move to the recycle bin appear here.",
    "trash_restore": "Restore",
    "trash_delete_forever": "Delete permanently…",
    "trash_delete_action": "Delete permanently",
    "trash_delete_many": "Permanently delete these {count} courses?\nThe records and cover images are deleted. Course files on your drives and in the cloud aren't touched.\nA safety backup is saved to the backups folder first.",
    "status_restored": "Restored {count} courses",
    "status_deleted_forever": "Permanently deleted {count} courses",
    "status_trash_readonly": "This course is in the recycle bin. Restore it before editing",
    "severity_info": "Information",
    "nav_section_folders": "My folders",
    "nav_folders_empty": "Group courses into folders. A course can be in several",
    "nav_folders_all": "All folders",
    "nav_folders_none": "Not in a folder",
    "folder_new": "New folder…",
    "folder_new_title": "New folder",
    "folder_name_prompt": "Folder name:",
    "folder_new_action": "Create",
    "folder_rename": "Rename…",
    "folder_rename_title": "Rename folder",
    "folder_rename_action": "Save",
    "folder_up": "Move up",
    "folder_down": "Move down",
    "folder_delete": "Delete folder…",
    "folder_delete_action": "Delete folder",
    "folder_delete_msg": "Delete the folder \"{name}\"?\nThe {count} courses in it are kept. They just leave this folder.",
    "folder_error_title": "Couldn't save the folder",
    "folder_put_in": "Add to folder",
    "folder_take_out": "Remove from \"{name}\"",
    "status_foldered": "Added {count} courses to \"{name}\"",
    "status_unfoldered": "Removed {count} courses from \"{name}\"",
    "drawer_folders": "Folders",
    "drag_courses": "{count} courses",
    "action_reload": "&Reload",
    "status_reloaded": "Reloaded {count} courses",
    "action_stats": "Library statistics…",
    "stats_title": "Library statistics",
    "stats_close": "Close",
    "stats_tab_overview": "Overview",
    "stats_tab_content": "Artists & tags",
    "stats_tab_spending": "Purchases",
    "stats_tab_storage": "Storage",
    "stats_courses": "Courses",
    "stats_owned": "Owned",
    "stats_wishlist": "Wishlist",
    "stats_finished": "Finished",
    "stats_average_rating": "Average rating",
    "stats_download": "Download status",
    "stats_watch": "Watch progress",
    "stats_rating": "Rating",
    "stats_added_year": "Added per year",
    "stats_instructors": "Artists with the most courses",
    "stats_tags": "Most used tags",
    "stats_channels": "Where you bought them",
    "stats_spent": "Total spent",
    "stats_spent_year": "Spent per year ({currency})",
    "stats_undated": "No date",
    "stats_not_set": "Not set",
    "stats_course_files": "Course files",
    "stats_total_size": "Total size",
    "stats_videos": "Videos",
    "stats_scanned": "Folders scanned",
    "stats_database": "Database",
    "stats_covers": "Cover images",
    "stats_backups": "Automatic backups",
    "stats_program_files": "Space used by this app's data",
    "stats_media": "Course files by archive location",
    "stats_calculating": "Calculating…",
    "stats_size_note": "Course file sizes come from the last scan of your local folders.",
    "stats_none": "No data yet",
    "fmt_label_value": "{label}: {value}",
    "stats_files": "{count} files, {size}",
    "title_rename_tip": "Click to rename",
    "action_rename_title": "Rename title",
    "stats_open": "See all statistics",
    "stats_more_currencies": "+{count} more",
    "color_swatch_tip": "{name} ({code}), {share}%. Click to find courses with a similar color.",
    "card_size_name": "Card size",
    "card_size_tip": "Drag to resize cards (or Ctrl + mouse wheel)",
    "action_cards_larger": "Larger cards",
    "action_cards_smaller": "Smaller cards",
    "action_cards_reset": "Default card size",
    "err_folder_name_empty": "Enter a folder name.",
    "err_folder_exists": "A folder named \"{name}\" already exists.",
    "action_help": "User &guide",
    "action_tour": "Quick &tour",
    "action_shortcuts": "&Keyboard shortcuts",
    "btn_dialog_help": "Help (F1)",
    "empty_btn_tour": "Show me around",
    "help_title": "User guide",
    "help_nav_name": "Help topics",
    "help_search_hint": "Search help",
    "help_results": "Search results",
    "help_none_title": "No help found for “{text}”",
    "help_none_body": "Try a simpler word, such as “cover”, “backup” or “upload”.",
    "help_show_me": "Show me",
    "help_open_it": "Open",
    "help_show_named": "{action}: {title}",
    "help_back": "Back to guide",
    "help_in_more": "The window is narrow right now, so this button is inside “{btn_more}”.",
    "help_start_title": "Getting started",
    "help_add_title": "Adding courses",
    "help_find_title": "Search and filters",
    "help_organize_title": "Organizing",
    "help_steps_title": "Backup steps",
    "help_files_title": "Files on your PC",
    "help_cloud_title": "Uploading",
    "help_safe_title": "Backup and restore",
    "help_look_title": "Look and settings",
    "help_keys_title": "Shortcuts",
    "help_keys_other": "Mouse and more",
    "help_key_wheel": "Ctrl+Mouse wheel",
    "help_key_wheel_does": "Make cards larger or smaller",
    "help_key_double": "Double-click a course",
    "help_key_double_does": "Edit the course",
    "help_key_help_does": "Open help for this window",
    "tour_next": "Next",
    "tour_back": "Back",
    "tour_skip": "Skip",
    "tour_done": "Done",
    "tour_got_it": "Got it",
    "tour_start": "Start tour",
    "tour_progress": "{now} of {total}",
    "tour_add_title": "Add courses here",
    "tour_add_text": "Copy a course page's address, then press Ctrl+V or this button. The title, instructor, price and cover fill in by themselves.",
    "tour_browser_title": "Find courses in the app",
    "tour_browser_text": "Search course sites right here. When you like one, press “{browser_add}” – no need to copy the address.",
    "tour_side_title": "Choose what to see",
    "tour_side_text": "For example your wishlist, courses to organize, or links about to expire. Below, make your own folders and drag courses onto them.",
    "tour_search_title": "Find a course quickly",
    "tour_search_text": "Type a title, instructor or tag. Traditional and Simplified Chinese both match.",
    "tour_drawer_title": "Details are on the right",
    "tour_drawer_text": "Click a course to see its links, rating and backup steps here. Double-click a course to edit it.",
    "tour_help_title": "Come back any time",
    "tour_help_text": "Press this button or F1 to open the user guide. It explains every feature in plain words.",
    "guide_tip_title": "New: a user guide",
    "guide_tip_text": "Not sure how something works? Press this button or F1 to look it up, or take the quick tour first.",
    "help_start": """\
# Take a one-minute tour
The tour shows you what each part of the window does. You can leave at any time.
# Add your first course
Copy the address of a course page, come back here and press Ctrl+V. The title, instructor, price and cover fill in by themselves. Check them, then press “{form_btn_save}”.
# Not sure what to buy yet
Open “{nav_browser}” on the left to search course sites inside the app. When you like one, press “{browser_add}”.
# Moving to a new PC
Press “{action_export_backup}” on the old PC, copy the file to the new one, then choose it with “{action_import_backup}”. Your courses and covers come back.
# Where your data is kept
Course details and covers stay on this PC and are never uploaded by themselves. They are kept when you update or uninstall the app.""",
    "help_add": """\
# Pasting an address is fastest
Copy the address of a course page, come back here and press Ctrl+V. You can also press “{action_add_course}”, paste the address and press “{form_btn_fetch_web}”.
Anything the site doesn't mention stays blank for you to fill in.
# A site can't be read
Some sites, such as Hahow and Udemy, don't let apps read them. Open the course in “{nav_browser}” instead, then press “{browser_add}”.
# Change the cover
When adding or editing a course, choose an image, drag one in, or paste it from the clipboard.
“{img_btn_web_screenshot}” takes a picture of the top of the course page and uses it as the cover.
# You only have a screenshot
Use the screenshot as the cover, then press “{img_btn_ocr}” to read the title and instructor from it.
# Note courses you want to buy
Choose “{ownership_wishlist}” under “{form_section_purchase}” and the course won't count as spending. After buying it, press “{drawer_btn_mark_purchased}” and enter the price and date.
# Check for duplicates before buying
Press “{btn_batch_check}” and paste titles or addresses, one per line, to see which courses you may already own.""",
    "help_find": """\
# Search
Press Ctrl+F and type a title, instructor or tag. Traditional and Simplified Chinese both match.
Turn on “{filter_search_outlines}” to look inside descriptions and outlines too.
# Add conditions
Press “{btn_filter}” to show only certain statuses, ratings, cover colors or file sizes. You can combine several.
# Sort
Sort by price, rating, purchase date and more. The arrow next to it reverses the order. Choose “{sort_manual}” to drag courses into any order.
# Quick views on the left
“{nav_expiring}”: the download link ends within 3 days and the course isn't fully downloaded.
“{nav_pending_work}”: downloaded, but not yet extracted, organized or uploaded.
“{nav_needs_refill}”: unfinished series, missing subtitles or damaged files.
# See more at once
Drag the slider to change the card size, or hold Ctrl and turn the mouse wheel. For a denser view, switch to “{seg_view_list}”.""",
    "help_organize": """\
# Sort courses into folders
Press ＋ next to “{nav_section_folders}” to make a folder, then drag courses onto it. A course can be in several folders.
These folders exist only in the app. Files on your PC are never moved.
# Rate courses
Click a course, then click the stars in the details panel on the right. Click the same star again to clear the rating.
# Change many courses at once
Tick the box in the corner of each course. A row of buttons appears above for changing status, adding tags, filing or uploading them together.
# Use your own names
Click the title at the top to rename a quick view or folder.
# Share a list
“{action_copy_list_btn}” copies titles and addresses. You can include the cover images as well.
# See what you've spent
“{stats_title}” on the left shows spending and how much you've finished. Press the icon beside it for more charts.""",
    "help_steps": """\
# The five segments under each card
From left to right: download, extract, upload, archive, two copies. One more segment lights up after each step.
“{step_upload}” means it's in your own cloud, “{step_archive}” means it's on a hard drive, and “{step_dual_backup}” means both.
# Change the step
Right-click a course and choose “{context_mark_download}”. Courses you upload from the app are updated automatically.
# Pipeline board
“{nav_board}” sorts courses into five columns by step. Drag a course to another column to change its step. Press Ctrl+Z to undo a move.
# Remind me before a link expires
Fill in “{form_expires_label}” when editing a course. A reminder appears above your courses 3 days before that date.""",
    "help_files": """\
# Note where the files are
When editing a course, choose its folder under “{form_section_files}”. After that, “{drawer_btn_open_folder}” takes you straight there.
# Note what's inside a folder
“{drawer_btn_scan}” adds up the file sizes and lists the files. You can still see the list when the drive isn't connected.
# An external drive changed its letter
When a drive changes from E: to F:, the app recognizes it and updates the location. For anything it missed, use “{action_relocate_folders}”.
# Rename many folders
“{action_rename_folders}” renames folders in one style, such as “Instructor - Title”. You see the result and confirm before anything changes.
# Extract archives
“{drawer_btn_extract}” unpacks the archives in a course folder. Install 7-Zip or Bandizip first; both have a free version.""",
    "help_cloud": """\
# Sign in to Google Drive
Press “{cloud_sign_in}” on the left. Your usual browser opens so you can sign in on Google's own page. The app never sees your password.
# Drag to upload
After signing in, your cloud folders appear on the left. Drag a course onto one and confirm. It uploads in the background while you keep working.
# Your existing Drive folders aren't listed
To protect your data, the app sees only folders it made or folders you picked yourself. Press ＋ and choose “{cloud_pick_folders}” to add one.
# Does uploading delete files
No. Uploading only adds and updates files. Nothing is deleted from your PC or your Drive.""",
    "help_rclone": """\
# Upload to another cloud (advanced)
To use a cloud other than Google, install and set up rclone separately. If you're not familiar with it, skip this. Everything else works without it.""",
    "help_safe": """\
# Export a backup
“{action_export_backup}” saves all course details and covers to one file. Keep a second copy on another drive or in the cloud. Course videos are not included.
# Import a backup
“{import_mode_merge_label}” keeps your current courses and adds only new ones.
“{import_mode_replace_label}” switches to what's in the backup. A safety copy is saved before anything is replaced.
# You deleted something by mistake
Deleted courses go to “{nav_trash}” first. Press “{trash_restore}” to bring them back. Before deleting anything for good, the app asks you and saves a safety copy.
# Check for problems
“{title_health}” finds missing folders, duplicate courses and unused images. It asks before cleaning anything up.""",
    "help_look": """\
# Change colors
Under “{settings_appearance_group}” in Settings, choose light, dark or high contrast, and pick a color theme.
# See through the window
Choose a glass style under “{settings_material_label}”, then use the slider to set how clear it is.
Turn on “{settings_windows_transparency_label}” to see the glass. It's a Windows setting, so the taskbar and other windows change too.
# Turn off animations
If there's too much movement or your PC is slow, turn off “{settings_motion_label}”.
# Change the language
Choose a language under “{settings_general_group}” in Settings. It takes effect the next time you open the app.
# Open when you sign in
Turn on “{settings_autostart_label}” and the app opens after you sign in to Windows.
# Update the app
A window appears when there's a new version. Update now, decide later, or skip that version.""",
}

# 簡體中文介面文字。用詞採大陸習慣（軟體→软件、資料夾→文件夹、雲端→云盘），不是只換字形。
SIMPLIFIED: dict[str, str] = {
    "app_title": "课程收藏簿",
    "about_title": "关于课程收藏簿",
    "about_body": "课程收藏簿（CourseShelf）v{version}\n\n免费、开源的桌面应用程序，协助整理各平台的已购线上课程清单。\n\n授权条款：MIT License\n界面框架：Python、PySide6（Qt 6）、FluentQt",
    "menu_file": "文件(&F)",
    "menu_edit": "编辑(&E)",
    "menu_view": "查看(&V)",
    "menu_help": "帮助(&H)",
    "action_add_course": "添加课程",
    "action_add_course_menu": "添加课程(&N)...",
    "action_edit_course": "编辑选中课程(&E)...",
    "action_delete_course": "移到回收站(&D)",
    "action_quick_paste": "从剪贴板快速添加(&V)",
    "action_copy_list_btn": "复制清单",
    "action_copy_url_list": "复制网址与标题",
    "action_copy_cloud_list": "复制百度网盘与标题",
    "action_copy_url_list_menu": "复制清单：网址与标题(&C)",
    "action_copy_cloud_list_menu": "复制清单：百度网盘与标题(&B)",
    "action_copy_selected_btn": "复制已选（{count}）",
    "action_copy_all_url": "复制当前列表：网址与标题",
    "action_copy_all_cloud": "复制当前列表：百度网盘与标题",
    "action_copy_selected_url": "复制已勾选（{count} 门）：网址与标题",
    "action_copy_selected_cloud": "复制已勾选（{count} 门）：百度网盘与标题",
    "action_open_copy_picker": "选择课程复制...",
    "action_open_copy_picker_menu": "选择课程复制(&P)...",
    "btn_check_all_visible": "全选本页",
    "btn_clear_checked": "清除勾选",
    "status_checked_count": "已勾选 {count} 门",
    "context_check_course": "勾选此课程（用于复制清单）",
    "context_uncheck_course": "取消勾选此课程",
    "picker_title": "选择要复制的课程",
    "picker_hint": "勾选要复制的课程，再选择复制格式。搜索过滤时，已勾选但被隐藏的课程仍会一并复制。",
    "picker_search_placeholder": "搜索课名、画师、标签或笔记...",
    "picker_check_visible": "全选当前显示",
    "picker_check_cloud": "只勾选有百度网盘／云盘链接",
    "picker_clear": "清除全部勾选",
    "picker_count": "已勾选 {checked} / 共 {total} 门",
    "picker_copy_url": "复制“网址与标题”",
    "picker_copy_cloud": "复制“百度网盘与标题”",
    "picker_tag_baidu": "百度网盘",
    "picker_tag_cloud": "云盘",
    "picker_tag_none": "无",
    "picker_col_course": "课程",
    "picker_col_cloud": "云盘链接",
    "picker_col_cover": "封面图片",
    "picker_cover_yes": "有",
    "picker_cover_no": "无",
    "picker_check_images": "只勾选有封面图片",
    "picker_image_label": "图片：",
    "picker_image_info": "已勾选中有 {with_image} 门有封面图片",
    "copy_image_mode_menu": "复制时附带封面图片",
    "copy_image_mode_none": "不含图片（只复制文本）",
    "copy_image_mode_embed": "图文一起（粘贴到 Word、OneNote、Gmail、Notion）",
    "copy_image_mode_files": "附带图片文件（粘贴到文件夹、LINE、Discord）",
    "copy_image_mode_none_tip": "和原本一样，只复制文本清单。",
    "copy_image_mode_embed_tip": "每门课的封面图会接在标题和链接下面。粘贴到支持富文本的地方会图文并茂，粘贴到记事本等纯文本的地方则只会粘贴文本。",
    "copy_image_mode_files_tip": "除文本外还附带封面图片文件（以“画师｜课名”命名）。粘贴到文件夹会得到图片文件，粘贴到聊天软件会变成附件；只有一张图时会直接粘贴为图片。",
    "copy_with_images_suffix": "＋图片",
    "status_copied_images_part": "，含 {count} 张封面图片",
    "status_copied_images_missing_part": "（{count} 门没有封面图）",
    "action_export_backup": "导出备份(&E)...",
    "action_import_backup": "导入备份(&I)...",
    "action_settings": "设置(&S)...",
    "action_quit": "退出(&Q)",
    "action_view_grid": "卡片视图",
    "action_view_list": "列表视图",
    "action_view_board": "流程看板视图",
    "action_collapse_sidebar": "收起侧边栏",
    "action_focus_search": "搜索课程(&F)",
    "action_check_update": "检查最新版本(&U)...",
    "action_about": "关于课程收藏簿(&A)",
    "search_placeholder": "搜索课程名称、画师／讲师、标签、笔记、路径或课程大纲（Ctrl+F）...",
    "search_short_hint": "搜索课程（Ctrl+F）",
    "btn_filter": "筛选",
    "sort_recent": "添加时间",
    "sort_instructor": "画师／讲师",
    "sort_title": "课程名称",
    "sort_price": "价格",
    "filter_download_all": "全部下载状态",
    "filter_watch_all": "全部观看进度",
    "filter_attr_all": "全部字幕／素材",
    "filter_attr_any_zh": "有中文字幕",
    "filter_attr_has_assets": "附笔刷／工程文件",
    "title_folder_tools": "本地文件夹工具",
    "title_health": "数据库健康检查与清理",
    "title_reload": "重新加载（F5）",
    "title_backup": "备份与还原",
    "title_help": "帮助与更新",
    "btn_settings": "设置",
    "tooltip_copy_list": "选择一键复制“网址与标题”或“百度网盘与标题”清单",
    "tooltip_add_course": "添加一门课程（Ctrl+N），或直接按 Ctrl+V 粘贴网址／图片快速添加",
    "sidebar_clear_tags": "清除筛选",
    "sidebar_no_tags": "暂无标签",
    "empty_welcome_title": "欢迎使用“课程收藏簿”",
    "empty_welcome_body": "把不同平台的课程、链接与学习进度整理在一起。\n\n按 Ctrl+N 添加课程，或用 Ctrl+V 粘贴课程网址或封面。已有收藏簿的话，可以导入 .zip 备份文件。",
    "empty_btn_add_first": "＋ 添加第一门课程",
    "empty_btn_import": "导入备份文件...",
    "no_match_title": "找不到符合条件的课程",
    "no_match_body": "请尝试调整搜索关键词，或清除左侧已选的标签筛选条件。",
    "no_match_clear_btn": "清除搜索与标签筛选",
    "card_no_instructor": "未填写画师／讲师",
    "context_open_detail": "查看详细信息",
    "context_open_url": "在浏览器打开课程页",
    "context_open_cloud": "打开云盘下载链接",
    "context_open_local_folder": "打开本地课程文件夹",
    "context_copy_passcode": "复制提取码（{code}）",
    "context_copy_archive_pwd": "复制解压密码",
    "context_copy_single_url_title": "复制此课“网址与标题”",
    "context_copy_single_cloud_title": "复制此课“百度网盘与标题”",
    "context_mark_watch": "标记观看进度",
    "context_mark_download": "标记下载状态",
    "context_edit": "编辑课程（Ctrl+E）",
    "context_delete": "移到回收站（Delete）",
    "dl_not_downloaded": "未下载",
    "dl_downloading": "下载中",
    "dl_pending_extract": "待解压整理",
    "dl_pending_upload": "待上传云盘",
    "dl_uploaded_cloud": "已上传个人云盘",
    "dl_archived_hdd": "已归档硬盘",
    "dl_dual_backup": "云盘＋硬盘双备份",
    "dl_short_pending_extract": "待解压",
    "dl_short_pending_upload": "待上传",
    "dl_short_uploaded_cloud": "已上云",
    "dl_short_archived_hdd": "已归档",
    "dl_short_dual_backup": "双备份",
    "watch_unwatched": "未观看",
    "watch_watching": "观看中",
    "watch_completed": "已看完",
    "sub_unset": "未标记",
    "sub_zh_tw": "繁中字幕",
    "sub_zh_cn": "简中字幕",
    "sub_machine_zh": "AI 机翻中字",
    "sub_foreign": "原文／英日韩字幕",
    "sub_none": "无字幕",
    "attr_has_assets": "附素材",
    "attr_has_assets_full": "附笔刷／工程文件／素材",
    "detail_folder_missing_title": "找不到本地文件夹",
    "detail_folder_missing_msg": "目前找不到以下文件夹，请确认路径是否正确，或移动硬盘是否已连接：\n\n{path}",
    "detail_no_url": "未填写网址",
    "form_add_title": "添加课程",
    "form_edit_title": "编辑课程",
    "form_url_label": "课程网址：",
    "form_url_placeholder": "粘贴课程网页网址，自动填入名称与封面",
    "form_btn_fetch_web": "自动识别",
    "form_btn_fetch_web_busy": "识别中...",
    "form_instructor_label": "画师／讲师：",
    "form_instructor_placeholder": "输入画师、讲师或创作者名称",
    "form_price_label": "购买价格：",
    "form_currency_name": "币种",
    "form_price_placeholder": "选填金额，例如 2980 或 39.99",
    "form_title_label": "课程名称（必填）：",
    "form_title_placeholder": "输入完整课程名称",
    "form_tags_label": "分类标签：",
    "form_tags_placeholder": "以逗号分隔多个标签，例如：插画, 角色设计, 光影",
    "form_cloud_url_label": "云盘链接：",
    "form_cloud_url_placeholder": "粘贴链接，或含提取码的整段分享文本",
    "form_cloud_passcode_label": "提取码：",
    "form_cloud_passcode_placeholder": "如百度 4 位",
    "form_archive_pwd_label": "解压密码：",
    "form_archive_pwd_placeholder": "压缩包解压密码",
    "form_status_row_label": "下载与进度：",
    "form_attr_row_label": "字幕与素材：",
    "form_local_folder_label": "本地文件夹：",
    "form_local_folder_placeholder": "选填，已下载课程的文件夹位置",
    "form_btn_browse_folder": "选择文件夹...",
    "form_notes_label": "笔记：",
    "form_notes_placeholder": "记录学习进度、重点摘要、购买账号或备注...",
    "form_image_label": "课程封面：",
    "form_btn_save": "保存",
    "form_btn_cancel": "取消",
    "form_btn_delete": "移到回收站",
    "url_recognized_coloso_with_instructor": "已自动识别：{site}（推测画师／讲师：{instructor}）",
    "url_recognized_site_only": "站点：{site}",
    "url_non_https_hint": "提醒：“打开课程页”按钮仅接受 https:// 网址。",
    "web_fetch_loading": "正在后台自动读取网页标题、画师、分类与主视觉封面...",
    "web_fetch_screenshot_loading": "正在用本机浏览器截取干净的主视觉横幅...",
    "web_fetch_done_og": "✓ 已自动识别网页信息并加载官方封面图",
    "web_fetch_done_screenshot": "✓ 已自动识别网页信息并截取主视觉横幅",
    "web_fetch_done_text_only": "✓ 已自动识别网页标题／画师（未获取封面图，可改用“截取网页”）",
    "web_fetch_failed": "无法自动读取网页信息（可能需登录或网站防爬），可改用“找课程”打开这一页再加入收藏，或手动填写",
    "web_screenshot_failed": "无法截取网页（请确认网址正确且本机已安装 Edge 或 Chrome）。",
    "web_fetch_list_page": "这是列出很多门课的分类页，请点进其中一门课，再粘贴那一页的网址",
    "img_ocr_loading": "正在离线识别图片中的课程标题、画师与分类...",
    "img_ocr_done": "✓ 已从图片识别文字并自动填入空白字段",
    "img_ocr_empty": "图片中未检测到可识别的课程文字。",
    "img_ocr_failed": "图片文字识别失败（请确认 Windows 系统已启用对应语言 OCR）。",
    "cloud_share_parsed_hint": "✓ 已自动拆分{provider}链接与密码信息",
    "duplicate_url_warning_header": "这门课已经在列表里了（相同课程网址）：",
    "duplicate_cloud_warning_header": "这组云盘下载链接已经在列表里了（防重复购买／下载）：",
    "duplicate_url_item": "• {instructor}｜{title}",
    "duplicate_url_item_no_instructor": "• {title}",
    "img_drop_hint": "可以把图片拖到这里",
    "img_btn_options": "更换与下载封面",
    "img_btn_choose": "选择图片...",
    "img_btn_paste": "从剪贴板粘贴",
    "img_btn_web_screenshot": "截取网页",
    "img_btn_ocr": "识别图片文字",
    "img_btn_ocr_busy": "识别图片中...",
    "img_btn_remove": "移除图片",
    "img_btn_download": "下载图片...",
    "img_btn_download_tip": "把当前的封面图片保存到电脑",
    "img_download_title": "下载图片",
    "img_download_done": "✓ 已下载到：{path}",
    "img_download_failed": "无法保存图片：{error}",
    "img_download_missing": "找不到可以下载的图片，请重新截取网页或选择图片。",
    "img_dialog_title": "选择课程封面图片",
    "img_dialog_filter": "图片文件 (*.jpg *.jpeg *.png *.webp *.gif)",
    "img_unsupported_msg": "不支持的图片格式，请选择 JPG、PNG、WebP 或 GIF 图片。",
    "img_clipboard_empty_msg": "剪贴板中目前没有图片。",
    "url_invalid_scheme_title": "无法打开网址",
    "url_invalid_scheme_msg": "为了保护系统安全，“打开课程页”只接受以 https:// 开头的网址。",
    "validation_title_required": "请先填写课程名称，再点“保存”。",
    "form_discard_title": "修改还没有保存",
    "form_discard_msg": "现在关闭，刚才修改的内容不会保留。",
    "form_discard_action": "不保存",
    "form_discard_cancel": "继续编辑",
    "confirm_delete_title": "永久删除课程",
    "confirm_delete_msg": "确定要永久删除“{title}”吗？\n收藏记录与封面图片会一起删除，硬盘和云盘上的课程文件不会改动。此操作无法撤销。",
    "site_coloso_kr": "韩国站",
    "site_coloso_global": "国际站",
    "site_coloso_jp": "日本站",
    "copy_no_url": "（无网址）",
    "copy_no_cloud_url": "（无云盘链接）",
    "copy_passcode_part": "提取码：{code}",
    "copy_archive_pwd_part": "解压密码：{pwd}",
    "status_course_count": "显示 {shown} / 共 {total} 门课程",
    "status_downloaded_part": "已下载 {downloaded} 门",
    "status_spending_part": "花费：{spending}",
    "status_copied_url_list": "已将 {count} 门课程（网址与标题）复制到剪贴板",
    "status_copied_cloud_list": "已将 {count} 门课程（百度网盘与标题）复制到剪贴板",
    "status_copied_text": "已复制至剪贴板",
    "action_copy_cover": "复制封面图片",
    "status_copied_cover": "✓ 已复制封面图片，可以粘贴到其他程序",
    "status_no_cover": "这门课没有可以复制的封面图片",
    "cover_copy_tip": "点击右键可以复制图片",
    "status_copy_empty": "当前筛选结果没有可复制的课程",
    "status_quick_paste_nothing": "剪贴板中没有可识别的网址、云盘分享文本或图片",
    "status_added": "已添加课程：{title}",
    "status_updated": "已更新课程：{title}",
    "status_deleted": "已移到回收站：{title}（可从左侧“回收站”还原）",
    "export_dialog_title": "导出课程收藏簿备份",
    "export_dialog_filter": "ZIP 备份压缩包 (*.zip)",
    "export_default_filename": "courseshelf-backup-{date}.zip",
    "export_success_title": "导出备份完成",
    "export_success_msg": "已成功导出 {count} 门课程与图片至：\n{path}",
    "import_dialog_title": "选择要导入的备份文件",
    "import_dialog_filter": "ZIP 备份压缩包 (*.zip)",
    "import_mode_title": "导入备份方式",
    "import_mode_prompt": "请选择导入“{filename}”的方式：",
    "import_mode_merge_label": "合并至现有列表（推荐）",
    "import_mode_merge_desc": "保留当前的课程，并加入备份中的新课程；网址相同的会自动跳过。",
    "import_mode_replace_label": "全部替换现有列表",
    "import_mode_replace_desc": "清除当前所有的课程与封面图片，完全改用备份文件的内容。",
    "import_btn_confirm": "开始导入",
    "import_btn_cancel": "取消",
    "import_replace_confirm_title": "再次确认：全部替换现有数据",
    "import_replace_action": "全部替换",
    "import_replace_confirm_msg": "你选择了“全部替换”！\n\n当前列表中的所有课程（共 {current_count} 门）与封面图片都会被永久删除，并替换成备份文件中的数据。\n（替换前会自动在文件夹的 backups 内留一份保险备份。）\n\n确定要继续执行全部替换吗？",
    "import_success_title": "导入备份完成",
    "import_merge_success_msg": "合并完成：新增 {imported} 门课程，跳过 {skipped} 门网址重复的课程。",
    "import_replace_success_msg": "全部替换完成：共加载 {imported} 门课程。",
    "settings_title": "设置",
    "settings_nav_name": "设置分类",
    "settings_general_group": "常规",
    "settings_data_title": "数据存放位置",
    "settings_data_desc": "课程数据库（courses.db）、封面图片（images/）与自动备份（backups/）都单独存放在此文件夹，升级安装新版本时会自动完整保留，不会丢失任何数据。",
    "settings_btn_open_folder": "打开文件夹",
    "settings_btn_open_backups": "打开自动备份",
    "settings_appearance_group": "外观",
    "settings_theme_label": "颜色模式",
    "settings_theme_system": "跟随系统",
    "settings_theme_light": "浅色",
    "settings_theme_dark": "深色",
    "settings_theme_high_contrast": "高对比度",
    "settings_family_label": "主题色系",
    "settings_family_default": "图标蓝（默认）",
    "settings_family_morandi_blue": "莫兰迪·雾蓝",
    "settings_family_morandi_sage": "莫兰迪·鼠尾草绿",
    "settings_family_morandi_rose": "莫兰迪·干枯玫瑰",
    "settings_family_morandi_mauve": "莫兰迪·藕紫",
    "settings_family_morandi_oat": "莫兰迪·燕麦奶茶",
    "settings_family_high_contrast_note": "高对比度模式使用固定配色，不应用主题色系。",
    "settings_material_label": "窗口材质",
    "settings_material_solid": "纯色（默认）",
    "settings_material_mica": "柔和玻璃",
    "settings_material_acrylic": "清透玻璃",
    "settings_material_desc": "“柔和玻璃”透出壁纸的色调，“清透玻璃”透出窗口后面的画面。",
    "settings_material_unsupported": "玻璃效果需要 Windows 11 22H2 或更高版本，这台电脑保持纯色。",
    "settings_material_high_contrast_note": "高对比度模式固定使用纯色。",
    "settings_material_windows_off": "Windows 的透明效果关着，先显示纯色。打开下面的开关就会变成玻璃。",
    "settings_material_paused": "节电模式和远程桌面时，Windows 不提供透明效果，所以先显示纯色，结束后会自己恢复。",
    "settings_transparency_label": "透明程度",
    "settings_transparency_desc": "{percent}%。越往右越透明，最透明时文字仍然清晰。",
    "settings_transparency_off": "要选择玻璃材质，并且能看到玻璃，才能调整。",
    "settings_windows_transparency_label": "Windows 透明效果",
    "settings_windows_transparency_desc": "打开才看得到玻璃。任务栏和其他窗口也会一起改变。",
    "settings_motion_label": "动画效果",
    "settings_motion_on": "打开（默认）",
    "settings_motion_system": "跟随 Windows",
    "settings_motion_off": "关闭",
    "settings_motion_desc": "窗口、菜单和面板打开、关闭和切换时，会平滑过渡。",
    "settings_motion_system_off": "Windows 的“动画效果”目前是关闭的，所以不会播放动画。",
    "settings_update_group": "关于与更新",
    "settings_current_version_label": "当前版本：v{version}",
    "settings_auto_check_checkbox": "启动程序时自动在后台检查新版本",
    "settings_privacy_title": "隐私政策",
    "settings_privacy_desc": "哪些数据保存在你的电脑，登录 Google 后会用到哪些数据。",
    "settings_privacy_url": "https://a097437.github.io/CourseShelf/zh-cn/privacy.html",
    "settings_btn_check_now": "立即检查最新版本",
    "settings_btn_close": "完成",
    "update_checking_status": "正在连接并检查 GitHub 最新版本...",
    "update_up_to_date_title": "已是最新版本",
    "update_up_to_date_msg": "您当前使用的已经是最新版本（v{version}）！",
    "update_check_failed_title": "无法检查更新",
    "update_check_failed_msg": "目前无法连接到 GitHub 检查最新版本：\n{error}\n\n是否要直接用浏览器打开 GitHub Releases 页面查看？",
    "update_dialog_title": "软件更新",
    "update_dialog_header": "发现新版本 v{latest}",
    "update_dialog_current": "当前使用的是 v{current}",
    "update_dialog_safety_note": "更新前会先自动备份课程与封面，更新后所有数据都会保留。",
    "update_dialog_notes_label": "更新内容",
    "update_dialog_notes_empty": "这个版本没有附带更新内容，可以到 GitHub 查看。",
    "update_btn_install_now": "立即更新",
    "update_btn_skip": "跳过此版本",
    "update_btn_skip_tip": "不再提醒这一版，等有更新的版本时再通知",
    "update_skipped_status": "已跳过 v{latest}。之后想更新，可以从“更多 → 帮助”检查最新版本",
    "update_btn_open_release": "前往 GitHub 下载页",
    "update_btn_later": "稍后再说",
    "update_progress_backup": "正在创建更新前的自动保护备份...",
    "update_progress_downloading": "正在下载新版安装程序... {percent}%（{downloaded_mb:.1f} / {total_mb:.1f} MB）",
    "update_progress_downloading_unknown": "正在下载新版安装程序...（已下载 {downloaded_mb:.1f} MB）",
    "update_progress_launching": "下载与校验完成！已创建数据备份，正在启动安装向导...",
    "update_download_failed_title": "下载更新失败",
    "update_download_failed_msg": "自动下载新版安装包时出现问题：\n{error}\n\n您的现有数据未受任何影响。是否改用浏览器打开 GitHub 下载页手动下载？",
    "error_dialog_title": "出现错误",
    "error_generic_header": "执行操作时出现意外问题，程序已安全捕获此错误。",
    "error_log_hint": "详细错误信息已写入日志文件：\n{log_path}",
    "error_detail_label": "错误信息：",
    "seg_view_grid": "卡片",
    "seg_view_list": "列表",
    "btn_toggle_drawer": "详细面板",
    "tooltip_toggle_drawer": "显示或收起右侧详细面板（Ctrl+I）",
    "action_toggle_drawer": "显示详细面板(&D)",
    "nav_section_quick": "快速查看",
    "nav_section_media": "归档位置",
    "nav_section_tags": "分类标签",
    "nav_all": "全部课程",
    "nav_board": "流程看板",
    "nav_board_tip": "按保存进度分成五栏，拖动课程就能改状态",
    "nav_browser": "找课程",
    "nav_browser_tip": "在程序里搜索课程网站，看到喜欢的就加入收藏",
    "action_view_browser": "找课程",
    "browser_title": "想找什么课程？",
    "browser_intro": "搜索课程网站，找到喜欢的就直接加入收藏。",
    "browser_search_hint": "输入关键词，或粘贴网址",
    "browser_search": "搜索",
    "browser_sites": "搜索哪个网站",
    "browser_words": "常用关键词",
    "browser_word_tip": "搜索“{word}”",
    "browser_local_note": "登录状态和浏览记录只保存在这台电脑上。",
    "browser_site_google": "Google",
    "fmt_browser_site": "{site} {area}",
    "browser_site_tip": "换个网站找同样的关键词",
    "browser_address": "网址或关键词",
    "browser_back": "上一页",
    "browser_forward": "下一页",
    "browser_reload": "刷新",
    "browser_stop": "停止加载",
    "browser_home": "回到搜索页",
    "browser_page": "网页内容",
    "browser_translate": "翻译",
    "browser_translate_tip": "用 Google 翻译显示这个网站，下次也会记住。网址和网页内容会发送给 Google，翻译时不能登录网站",
    "browser_translate_same": "这个网站本来就是中文，不需要翻译",
    "browser_translate_search": "这个网站的搜索结果翻译后会是空的，请打开课程后再翻译",
    "browser_original_tip": "显示原来的网页",
    "browser_add": "加入收藏",
    "browser_add_tip": "用这一页的网址新增课程",
    "browser_add_list_tip": "先点进一门课程，再按这里加入",
    "browser_add_wishlist": "加入心愿单",
    "browser_saved": "已收藏",
    "browser_saved_tip": "收藏簿里已经有“{title}”，点击查看",
    "browser_more": "更多浏览选项",
    "browser_open_outside": "用我的浏览器打开",
    "browser_copy_address": "复制网址",
    "browser_address_copied": "已复制网址",
    "browser_clear": "清除浏览数据…",
    "browser_clear_title": "清除浏览数据？",
    "browser_clear_body": "会退出你在“找课程”里登录的网站，并删除浏览记录和缓存文件。收藏的课程不受影响。",
    "browser_clear_btn": "清除",
    "browser_cleared": "已清除浏览数据",
    "browser_clear_failed": "现在无法清除，请重新启动程序后再试一次",
    "browser_korean": "韩文",
    "browser_japanese": "日文",
    "browser_english": "英文",
    "browser_chinese": "中文",
    "browser_word_changed": "已改用{language}“{words}”搜索",
    "browser_word_missing": "{site} 要用{language}关键词才找得到，请改用{language}，或回到搜索页点常用关键词。",
    "browser_resume": "回到刚才的网页",
    "browser_unavailable": "这台电脑的内置浏览器无法使用，所以改用你平时的浏览器打开。",
    "browser_crashed": "网页突然停止运行",
    "browser_crashed_body": "收藏的课程不受影响，重新加载就能继续。",
    "browser_retry": "重新加载",
    "nav_collapse": "收起侧边栏（Ctrl+B）",
    "nav_expand": "展开侧边栏（Ctrl+B）",
    "nav_wishlist": "心愿单",
    "nav_expiring": "链接即将过期",
    "nav_pending_work": "待整理",
    "nav_needs_refill": "待补档",
    "nav_cloud": "个人云盘",
    "nav_wishlist_tip": "想买但还没买的课程，不计入花费与已下载统计",
    "nav_expiring_tip": "来源链接 3 天内到期或已过期、而且还没下载完成的课程",
    "nav_pending_work_tip": "已下载，但还没解压、整理或上传的课程",
    "nav_needs_refill_tip": "连载待补档、缺字幕或文件损坏的课程",
    "nav_cloud_tip": "已上传个人云盘，或填了个人归档链接的课程",
    "nav_media_all": "全部位置",
    "nav_media_empty": "还没有课程设置归档硬盘",
    "nav_tags_hint": "点标签筛选，可多选",
    "drawer_empty_title": "尚未选中课程",
    "drawer_empty_body": "单击课程，详细信息会显示在这里。\n双击或 Ctrl+E 可编辑。",
    "drawer_collapse_tip": "收起详细面板",
    "drawer_section_links": "链接",
    "drawer_section_local": "本地与归档",
    "drawer_section_notes": "笔记",
    "drawer_source_link": "课程页",
    "drawer_cloud_link": "来源云盘",
    "drawer_archive_link": "个人归档",
    "drawer_resource_unnamed": "资源 {n}",
    "drawer_passcode": "提取码 {code}",
    "drawer_btn_open": "打开",
    "drawer_btn_copy": "复制",
    "drawer_btn_copy_passcode": "复制提取码",
    "drawer_btn_copy_archive_pwd": "复制解压密码",
    "drawer_btn_open_folder": "打开文件夹",
    "drawer_copied": "已复制",
    "drawer_folder_scan": "{size} · {videos} 部视频",
    "drawer_folder_archives": "文件夹里还有未清理的压缩包",
    "drawer_folder_not_scanned": "尚未扫描文件夹内容",
    "drawer_media_label": "归档硬盘",
    "drawer_volume": "分区",
    "drawer_channel": "渠道",
    "drawer_date": "日期",
    "drawer_price": "价格",
    "drawer_expiry_expired": "来源链接已于 {date} 过期",
    "drawer_expiry_soon": "来源链接 {date} 到期（剩 {days} 天），请尽快下载",
    "drawer_expiry_today": "来源链接今天（{date}）到期，请尽快下载",
    "drawer_expiry_set": "来源链接到期日：{date}",
    "drawer_btn_edit": "编辑",
    "drawer_no_notes": "没有笔记",
    "drawer_section_outline": "课程介绍与大纲",
    "drawer_outline_show": "展开",
    "drawer_outline_hide": "收起",
    "drawer_outline_show_name": "展开课程介绍与大纲",
    "drawer_outline_hide_name": "收起课程介绍与大纲",
    "drawer_outline_none": "还没有快照。编辑课程时可以从网址抓取，或手动粘贴。",
    "drawer_outline_copy": "复制纯文本",
    "drawer_outline_description": "课程介绍",
    "drawer_outline_syllabus": "章节大纲",
    "drawer_outline_match": "大纲中符合“{keyword}”的内容：",
    "drawer_open_url_disabled_tip": "只能打开 https:// 开头的网址",
    "integrity_unknown": "未确认",
    "integrity_verified": "完整已校验",
    "integrity_ongoing": "连载待补档",
    "integrity_defective": "缺字幕／文件损坏",
    "ownership_owned": "已购买",
    "ownership_wishlist": "心愿单",
    "card_expired": "链接已过期",
    "card_expires_in": "剩 {days} 天",
    "card_expires_today": "今天到期",
    "card_folder_info": "{size} · {videos} 部视频",
    "card_folder_archives": "有压缩包未清理",
    "qa_open_url": "打开课程页",
    "qa_open_folder": "打开本地文件夹",
    "qa_copy_code": "复制提取码",
    "qa_edit": "编辑",
    "qa_next_step": "移到下一步：{lane}",
    "batch_select_all": "全选本页",
    "batch_clear": "取消全选",
    "batch_set_status": "下载状态",
    "batch_add_tags": "添加标签…",
    "batch_organize": "整理",
    "batch_move_owned": "移到已购买",
    "batch_move_wishlist": "移到心愿单",
    "batch_delete": "移到回收站",
    "batch_tags_title": "批量添加标签",
    "batch_tags_action": "添加标签",
    "batch_tags_prompt": "要加到 {count} 门课程的标签（以逗号分隔）：",
    "batch_delete_title": "移到回收站",
    "batch_delete_msg": "要把已勾选的 {count} 门课程移到回收站吗？\n之后可以从左侧“回收站”还原。",
    "status_batch_updated": "已更新 {count} 门课程",
    "status_batch_deleted": "已把 {count} 门课程移到回收站",
    "form_section_basic": "基本信息",
    "form_section_cloud": "云盘下载",
    "form_section_files": "文件与备份",
    "form_section_purchase": "购买与状态",
    "form_section_notes": "笔记与大纲",
    "form_nav_name": "课程资料分类",
    "form_description_label": "课程介绍：",
    "form_description_placeholder": "自动识别时会一并抓取，也可以手动粘贴...",
    "form_syllabus_label": "章节大纲：",
    "form_syllabus_placeholder": "章节目录或课表，每行一项...",
    "form_btn_fetch_outline": "重新从网址抓取",
    "form_btn_fetch_outline_busy": "抓取中...",
    "form_btn_fetch_outline_tip": "从课程网址重新读取课程介绍与章节大纲",
    "outline_hint": "存成纯文本，网页下架后仍能查阅与搜索。",
    "outline_captured_at": "抓取于 {date}",
    "outline_need_url": "请先填写课程网址。",
    "outline_loading": "正在后台读取课程介绍与大纲...",
    "outline_done": "已抓取，按“保存”后才会保留。",
    "outline_done_no_syllabus": "只找到课程介绍，没有找到章节大纲。可以手动粘贴。",
    "outline_not_found": "没有找到课程介绍或大纲（网页可能已下架或需要登录）。原本的内容没有变动。",
    "outline_same": "内容和网页上的相同。",
    "outline_kept": "已保留原本的内容。",
    "outline_overwrite_title": "用网页内容覆盖吗？",
    "outline_overwrite_msg": "网页上的内容和当前的不同。覆盖后，原本的课程介绍与大纲会被替换。",
    "outline_overwrite_action": "覆盖",
    "form_archive_url_label": "个人归档：",
    "form_archive_url_placeholder": "自己备份的位置，例如 Google 云端硬盘链接",
    "form_expires_label": "链接到期：",
    "form_date_unset": "未设置",
    "form_btn_clear_date": "清除",
    "form_resources_label": "额外资源：",
    "form_resources_hint": "例如笔刷包、字幕补丁或第二个分享链接。粘贴整段分享文本会自动拆出提取码。",
    "res_col_label": "名称",
    "res_col_url": "链接",
    "res_col_passcode": "提取码",
    "res_col_archive": "解压密码",
    "form_btn_add_resource": "＋ 添加资源",
    "form_btn_remove_resource": "移除选中",
    "res_empty": "还没有额外资源",
    "form_ownership_label": "拥有状态：",
    "form_channel_label": "购买渠道：",
    "form_channel_placeholder": "例如 官网、淘宝 A 店、团购",
    "form_purchase_date_label": "购买日期：",
    "form_integrity_label": "文件完整性：",
    "form_media_label": "归档硬盘：",
    "form_media_placeholder": "例如 HDD-01",
    "menu_tools": "工具",
    "action_scan_all_folders": "扫描所有本地文件夹",
    "action_scan_checked_folders": "扫描已勾选课程的文件夹",
    "action_relocate_folders": "重新查找移动过的文件夹",
    "action_rename_folders": "按模板重命名文件夹…",
    "action_extract_archives": "解压文件夹内的压缩包…",
    "action_view_tree": "查看目录树",
    "context_folder_menu": "本地文件夹",
    "context_scan_folder": "扫描文件夹",
    "batch_folder": "本地文件夹",
    "scan_progress": "正在扫描文件夹 {done}/{total}：{title}",
    "scan_btn_cancel": "取消",
    "scan_done": "扫描完成：{ok} 个文件夹，{relocated} 个已更新位置，{failed} 个找不到",
    "scan_cancelled": "已取消扫描",
    "scan_none": "没有设置本地文件夹的课程",
    "scan_busy": "正在扫描，请等当前的扫描结束",
    "scan_relocated_one": "文件夹换了位置，已更新为：{path}",
    "folder_drive_offline_title": "移动硬盘未连接",
    "folder_drive_offline_msg": "这个文件夹在硬盘“{label}”上，目前没有连接。\n\n请连接硬盘后再试一次。\n\n{path}",
    "folder_unknown_drive": "（未命名硬盘）",
    "drawer_btn_scan": "扫描",
    "drawer_btn_rename": "改名",
    "drawer_btn_extract": "解压",
    "drawer_btn_tree": "目录树",
    "drawer_scanned_at": "扫描于 {date}",
    "drawer_volume_serial": "硬盘序列号 {serial}",
    "tree_title": "目录树：{title}",
    "tree_filter_placeholder": "筛选文件名…",
    "tree_empty": "还没有目录树，请先扫描文件夹。",
    "tree_summary": "{size} · {videos} 部视频 · 扫描于 {date}（硬盘没连接时也能查看）",
    "tree_btn_copy": "复制目录树",
    "tree_btn_close": "关闭",
    "rename_title": "按模板重命名文件夹",
    "rename_template_label": "命名模板：",
    "rename_fields_hint": "可用字段：{instructor} 讲师、{title} 课程名称、{platform} 平台、{channel} 购买渠道、{purchase_date} 购买日期、{year} 年份、{media} 归档硬盘、{id} 编号",
    "rename_col_course": "课程",
    "rename_col_old": "当前名称",
    "rename_col_new": "新名称",
    "rename_status_unchanged": "不用改",
    "rename_status_missing": "找不到文件夹",
    "rename_status_conflict": "同名文件夹已存在，加上编号",
    "rename_status_no_folder": "没有设置文件夹",
    "rename_summary": "会重命名 {count} 个文件夹",
    "rename_btn_apply": "重命名",
    "rename_btn_cancel": "取消",
    "rename_failed": "以下文件夹无法改名（可能正被其他程序打开）：\n\n{items}",
    "rename_done": "已重命名 {count} 个文件夹",
    "extract_title": "解压：{title}",
    "extract_tool_label": "解压程序：",
    "extract_password_label": "解压密码：",
    "extract_dest_label": "解压到：",
    "extract_dest_here": "压缩包所在的文件夹",
    "extract_dest_subfolder": "与压缩包同名的子文件夹",
    "extract_recursive": "包含子文件夹里的压缩包",
    "extract_trash_after": "全部成功后，把压缩包移到回收站",
    "extract_advance_status": "完成后把下载状态改成“{status}”",
    "extract_files_label": "要解压的文件（分卷只列第一卷）：",
    "extract_no_archives": "这个文件夹里没有 .zip、.rar 或 .7z 压缩包。",
    "extract_no_tool": "找不到 7-Zip 或 Bandizip。请先安装其中一个，或在“设置 → 课程文件夹”指定 7z.exe／bz.exe 的位置。",
    "extract_btn_start": "开始解压",
    "extract_btn_stop": "停止",
    "extract_btn_close": "关闭",
    "extract_running": "正在解压 {index}/{total}：{name}",
    "extract_wrong_password": "密码错误：{name}\n请确认解压密码后再试一次。",
    "extract_failed": "解压失败：{name}",
    "extract_all_done": "全部解压完成（{count} 个）",
    "extract_partial": "完成 {ok} 个，失败 {failed} 个",
    "extract_stopped": "已停止",
    "extract_trashed": "已把 {count} 个压缩包移到回收站",
    "settings_folder_group": "课程文件夹",
    "settings_template_label": "文件夹命名模板",
    "settings_extractor_label": "解压程序",
    "settings_extractor_auto": "自动检测",
    "settings_extractor_browse": "选择…",
    "settings_extractor_found": "已找到：{name}（{path}）",
    "settings_extractor_missing": "没有找到 7-Zip 或 Bandizip",
    "settings_extractor_filter": "解压程序 (7z.exe bz.exe 7za.exe)",
    "action_upload_rclone": "用 Rclone 上传到个人云盘…",
    "action_copy_rclone_command": "复制 rclone 上传命令",
    "action_show_upload_log": "上传进度与日志",
    "drawer_btn_upload": "上传云盘",
    "drawer_btn_rclone_cmd": "复制上传命令",
    "upload_title": "用 Rclone 上传到个人云盘",
    "upload_exe_label": "rclone：",
    "upload_remote_label": "远程目标：",
    "upload_extra_label": "额外参数：",
    "upload_remote_invalid": "请填入 rclone 远程目标，格式为“远程名称:路径”，例如 gdrive:Courses/",
    "upload_col_course": "课程",
    "upload_col_folder": "本地文件夹",
    "upload_col_dest": "上传到",
    "upload_col_state": "状态",
    "upload_dry_run": "先试运行（--dry-run，只列出会上传哪些文件，不实际上传）",
    "upload_update_status": "完成后把下载状态改成“已上传个人云盘”（已归档硬盘的改成“云盘＋硬盘双备份”）",
    "upload_backfill": "完成后把远程路径填入“个人云盘归档链接”",
    "upload_backfill_tip": "已经填了 https 分享链接的课程不会被覆盖",
    "upload_command_label": "对应的 rclone 命令（可复制到终端自行运行）：",
    "upload_btn_copy_command": "复制命令",
    "upload_btn_cancel": "取消",
    "upload_btn_start": "开始上传",
    "upload_btn_dry_run": "开始试运行",
    "upload_btn_log": "日志",
    "upload_btn_stop": "停止",
    "upload_btn_stop_all": "停止全部",
    "upload_btn_clear_finished": "清除已完成",
    "upload_btn_copy_log": "复制日志",
    "upload_btn_close": "关闭",
    "upload_log_title": "上传进度与日志",
    "upload_idle": "目前没有进行中的上传",
    "upload_state_queued": "等待中",
    "upload_state_running": "上传中 {percent}%",
    "upload_state_ok": "完成",
    "upload_state_dry_ok": "试运行完成",
    "upload_state_cancelled": "已取消",
    "upload_state_failed": "失败",
    "upload_eta": "剩 {eta}",
    "upload_status_running": "上传 {index}/{total}：{title}",
    "upload_log_start": "▶ 开始上传“{title}”→ {dest}",
    "upload_log_dry_suffix": "（试运行）",
    "upload_log_ok": "✔ “{title}”完成",
    "upload_log_cancelled": "■ “{title}”已取消",
    "upload_log_failed": "✖ “{title}”失败：{message}",
    "upload_failed_start": "无法启动 rclone，请确认设置里的路径",
    "upload_failed_crash": "rclone 意外结束",
    "upload_queued": "已加入上传队列：{count} 门课程",
    "upload_already_queued": "这些课程已经在上传队列里",
    "upload_all_done": "上传结束：完成 {ok}，失败 {failed}，取消 {cancelled}",
    "upload_quit_title": "上传仍在进行",
    "upload_quit_yes": "中断并退出",
    "upload_quit_no": "继续上传",
    "upload_quit_msg": "还有 {count} 门课程正在上传或等待上传。\n\n现在退出会中断上传；下次再上传时，会跳过已经传完的文件。\n\n确定要退出吗？",
    "rclone_command_copied": "已复制 {count} 行 rclone 命令",
    "rclone_remote_missing_title": "尚未设置远程目标",
    "rclone_remote_missing_msg": "请先在“设置 → 云盘上传”填入 Rclone 的默认远程目标，例如 gdrive:Courses/。",
    "rclone_missing_title": "找不到 rclone",
    "rclone_missing_msg": "上传到个人云盘需要 rclone，这台电脑上没有找到。\n\n可以从 rclone 官网下载，或在终端运行：\nwinget install Rclone.Rclone\n\n安装后先运行 rclone config 配置云盘账号；若 rclone 不在 PATH 里，请在“设置 → 云盘上传”指定 rclone.exe 的位置。\n\n其他功能不受影响。",
    "rclone_missing_open_settings": "打开设置",
    "rclone_missing_open_download": "前往下载页",
    "rclone_exit_1": "命令或参数错误（代码 {code}）",
    "rclone_exit_2": "发生错误（代码 {code}），详情请看日志",
    "rclone_exit_3": "找不到文件夹（代码 {code}）",
    "rclone_exit_4": "找不到文件（代码 {code}）",
    "rclone_exit_5": "暂时性错误，可以稍后再试（代码 {code}）",
    "rclone_exit_6": "部分文件没有上传成功（代码 {code}）",
    "rclone_exit_7": "严重错误，例如账号或设置有问题（代码 {code}）",
    "rclone_exit_8": "超过流量上限（代码 {code}）",
    "rclone_exit_9": "没有任何文件被传输（代码 {code}）",
    "rclone_exit_other": "rclone 退出代码 {code}",
    "nav_section_cloud": "Google 云端硬盘",
    "cloud_sign_in": "登录 Google",
    "cloud_sign_in_hint": "登录后，把课程拖到这里的文件夹就能上传。",
    "cloud_signing_in": "请在浏览器中完成登录…",
    "cloud_offline_hint": "连不上 Google，先显示上次的文件夹。",
    "cloud_all": "全部云盘文件夹",
    "cloud_all_tip": "不按云盘文件夹筛选",
    "cloud_folder_tip": "{path}\n把课程拖到这里就能上传",
    "cloud_folder_tip_readonly": "{path}\n这个文件夹没有开放给你添加文件",
    "cloud_add_tip": "新建或加入云盘文件夹",
    "cloud_new_folder": "新建云盘文件夹…",
    "cloud_new_subfolder": "在里面新建文件夹…",
    "cloud_new_title": "新建云盘文件夹",
    "cloud_pick_folders": "加入现有的云盘文件夹…",
    "cloud_pick_title": "加入现有的云盘文件夹",
    "cloud_pick_msg": "接下来会打开浏览器，请在 Google 的页面选择文件夹，可以一次选好几个。\n\n加入后可以把课程上传进去，但不会列出里面原有的文件和子文件夹；要用到的子文件夹请一起选择。",
    "cloud_pick_action": "打开浏览器",
    "cloud_rename": "重命名…",
    "cloud_rename_title": "重命名云盘文件夹",
    "cloud_open_folder": "在浏览器中打开",
    "cloud_refresh": "刷新",
    "cloud_upload_checked": "上传勾选的课程到这里（{count}）",
    "cloud_upload_to": "上传到 Google 云端硬盘",
    "cloud_confirm_title": "上传到“{name}”",
    "cloud_confirm_count": "要上传 {count} 门课程的文件夹，共 {size}。",
    "cloud_confirm_count_only": "要上传 {count} 门课程的文件夹。",
    "cloud_confirm_count_partial": "要上传 {count} 门课程的文件夹。已知大小共 {size}，另外 {unknown} 门还没扫描过。",
    "cloud_confirm_skipped": "另外 {count} 门没有可用的本地文件夹，或已经在上传，这次会跳过。",
    "cloud_confirm_free": "云盘剩余空间：{size}。",
    "cloud_confirm_note": "只会复制，不会删除电脑或云盘上的文件；云盘上同名但内容不同的文件会更新成电脑上的版本。",
    "cloud_no_folder_title": "没有可以上传的文件夹",
    "cloud_folder_unset": "“{title}”还没有指定电脑上的课程文件夹。",
    "cloud_folder_lost": "找不到“{title}”的课程文件夹：\n{path}",
    "cloud_folder_unset_many": "这 {count} 门课程都没有可用的课程文件夹，接下来会一门一门请你选。",
    "cloud_folder_pick_note": "选好后会记到课程里，并接着上传到“{name}”。\n\n如果文件还在其他网盘，请先下载到电脑。",
    "cloud_folder_pick": "选择文件夹…",
    "cloud_folder_pick_title": "选择“{title}”的文件夹",
    "cloud_resource_label": "Google 云端硬盘",
    "cloud_signed_in": "已登录 Google 云端硬盘：{email}",
    "cloud_signed_out": "已退出登录，云盘上的文件都还在。",
    "cloud_sign_out": "退出登录",
    "cloud_page_ok_title": "登录完成",
    "cloud_page_ok_text": "可以关闭这个标签页，回到课程收藏簿。",
    "cloud_page_failed_title": "没有完成登录",
    "cloud_page_failed_text": "可以关闭这个标签页，回到课程收藏簿再试一次。",
    "cloud_err_offline": "连不上 Google，请检查网络后再试一次",
    "cloud_err_signed_out": "Google 登录已失效，请重新登录",
    "cloud_err_full": "Google 云端硬盘的空间不够",
    "cloud_err_gone": "找不到这个云盘文件夹，可能已经被删除",
    "cloud_err_busy": "Google 目前繁忙，请稍后再试",
    "cloud_err_denied": "没有完成 Google 登录",
    "cloud_err_timed_out": "等待登录的时间太久，已经取消",
    "cloud_err_wrong_account": "选到了不同的 Google 账号，请改用原本登录的账号",
    "cloud_err_browser": "无法打开浏览器，请先设置默认浏览器",
    "cloud_err_other": "Google 云端硬盘发生错误，详情请看错误日志",
    "cloud_err_files": "{count} 个文件没有传成功，详情请看上传日志",
    "settings_cloud_desc_out": "登录后，可以直接把课程上传到自己的云端硬盘。",
    "settings_rclone_section": "用 rclone 上传到其他云盘（进阶；只用 Google 云端硬盘的话不必设置）",
    "settings_cloud_desc_in": "{email}，已使用 {used}，共 {total}",
    "settings_cloud_desc_in_unlimited": "{email}，已使用 {used}",
    "settings_rclone_group": "云盘上传",
    "settings_rclone_path_label": "rclone 程序",
    "settings_rclone_auto": "自动查找",
    "settings_rclone_filter": "rclone (rclone.exe)",
    "settings_rclone_found": "已找到：{path}",
    "settings_rclone_missing": "没有找到 rclone（不影响其他功能）",
    "settings_rclone_remote_label": "默认远程目标",
    "settings_rclone_remote_placeholder": "例如 gdrive:Courses/",
    "settings_rclone_args_label": "额外参数",
    "settings_rclone_args_placeholder": "例如 --transfers 4 --bwlimit 20M",
    "settings_rclone_hint": "每门课会上传到“远程目标／文件夹名称”，使用 rclone copy，不会删除云盘上已有的文件。",
    "settings_rclone_test": "检查远程配置",
    "settings_rclone_testing": "正在读取 rclone 的远程配置…",
    "settings_rclone_remotes": "rclone 已有的远程配置：{names}",
    "settings_rclone_no_remotes": "rclone 还没有远程配置，请先在终端运行 rclone config",
    "settings_rclone_remote_not_found": "注意：rclone 里没有名为“{name}”的远程配置",
    "settings_rclone_remote_invalid": "远程目标格式应为“远程名称:路径”",
    "settings_rclone_test_failed": "无法运行 rclone：{error}",
    "action_batch_check": "批量查重…",
    "btn_batch_check": "批量查重",
    "tooltip_batch_check": "粘贴卖家的课程列表，一次检查哪些已经买过（Ctrl+Shift+D）",
    "batch_check_title": "买前批量查重",
    "batch_check_hint": "每行一门课，可以混合粘贴官网网址、百度网盘／Google 云端硬盘链接或课程名称；只有提取码的行会自动跳过。",
    "batch_check_placeholder": "例如：\nhttps://coloso.global/products/…\n链接: https://pan.baidu.com/s/1xxxx 提取码: abcd\n厚涂光影进阶班",
    "batch_check_paste": "从剪贴板粘贴",
    "batch_check_clear": "清空",
    "batch_check_run": "开始对比",
    "batch_check_stop": "停止",
    "batch_check_line_count": "{count} 门课",
    "batch_check_running": "对比中… {done}／{total}",
    "batch_check_empty": "没有可以对比的课程",
    "batch_check_summary": "共 {total} 门：已拥有 {owned}、疑似重复 {similar}、心愿单 {wishlist}、未购买 {not_owned}",
    "batch_check_cat_owned": "确定已拥有",
    "batch_check_cat_similar": "疑似重复",
    "batch_check_cat_wishlist": "已在心愿单",
    "batch_check_cat_not_owned": "未购买",
    "batch_check_cat_count": "{name}（{count}）",
    "batch_check_col_input": "粘贴的内容",
    "batch_check_col_match": "收藏中的课程",
    "batch_check_col_reason": "对比依据",
    "batch_check_reason_url": "课程网址相同",
    "batch_check_reason_cloud": "云盘链接相同",
    "batch_check_reason_name": "名称相似 {percent}%",
    "batch_check_wishlist_suffix": "（心愿单）",
    "batch_check_copy_not_owned": "复制未购买清单",
    "batch_check_include_wishlist": "包含心愿单里的",
    "batch_check_copied": "已复制 {count} 行未购买清单",
    "batch_check_nothing_to_copy": "没有未购买的课程",
    "batch_check_close": "关闭",
    "batch_check_open_tip": "双击可在主窗口选中这门课",
    "batch_check_not_found_in_view": "这门课被当前的筛选条件隐藏了，已清除筛选",
    "action_mark_purchased": "转为已购买…",
    "drawer_btn_mark_purchased": "转为已购买",
    "purchase_dialog_title": "转为已购买",
    "purchase_dialog_intro": "“{title}”会从心愿单移到已购买，开始计入花费统计。可以顺手补上价格与下载链接。",
    "purchase_dialog_confirm": "转为已购买",
    "purchase_cloud_parsed": "已从分享文本拆出提取码或解压密码",
    "purchase_done": "已把“{title}”转为已购买",
    "filter_integrity_all": "全部完整性",
    "filter_channel_all": "全部购买渠道",
    "filter_channel_none": "（未填购买渠道）",
    "filter_search_outlines": "也搜索介绍与大纲",
    "filter_search_outlines_tip": "搜索时一并对比课程介绍与章节大纲",
    "settings_language_label": "语言／Language",
    "settings_language_restart": "重启 CourseShelf 后才会应用新语言。",
    "settings_autostart_label": "开机时自动启动",
    "settings_autostart_desc": "登录 Windows 后，自动打开课程收藏簿。",
    "settings_autostart_unavailable": "安装版才能使用这个功能。",
    "settings_autostart_failed": "没有设置成功：{error}",
    "settings_language_changed": "界面语言已改为 {language}，重启 CourseShelf 后应用",
    "price_free": "免费",
    "badge_sub_zh_tw": "繁中",
    "badge_sub_zh_cn": "简中",
    "badge_sub_machine_zh": "机翻中字",
    "badge_sub_foreign": "原文字幕",
    "badge_sub_none": "无字幕",
    "badge_baidu": "百度",
    "cloud_provider_baidu": "百度网盘",
    "cloud_provider_gdrive": "Google 云端硬盘",
    "cloud_provider_quark": "夸克网盘",
    "cloud_provider_aliyun": "阿里云盘",
    "cloud_provider_other": "云盘链接",
    "cloud_provider_generic": "云盘",
    "cloud_share_source": "云盘来源：{provider}",
    "fmt_paren": "{text}（{note}）",
    "nav_section_expanded": "已展开",
    "nav_section_collapsed": "已收起",
    "btn_more": "更多",
    "btn_window_minimize": "最小化",
    "btn_window_maximize": "最大化",
    "btn_window_restore": "还原",
    "btn_window_close": "关闭",
    "btn_dismiss": "关闭提示",
    "severity_warning": "警告",
    "search_clear": "清除搜索文字",
    "field_clear": "清除文字",
    "msg_btn_ok": "知道了",
    "msg_btn_close": "关闭",
    "error_details_label": "详细信息",
    "search_submit": "搜索",
    "filter_download_name": "下载状态",
    "filter_watch_name": "观看进度",
    "filter_attr_name": "字幕／素材",
    "filter_integrity_name": "完整性",
    "filter_channel_name": "购买渠道",
    "sort_name": "排序方式",
    "view_mode_name": "视图模式",
    "info_expiring_title": "{count} 门课的来源链接即将过期或已过期",
    "info_expiring_message": "请尽快下载。",
    "info_expiring_view": "查看",
    "card_uploading": "上传中 {percent}%",
    "step_download": "下载",
    "step_extract": "解压",
    "step_upload": "上传",
    "step_archive": "归档",
    "step_dual_backup": "双备份",
    "board_lane_download": "待下载",
    "board_hint_download": "下一步：下载到电脑",
    "board_hint_extract": "下一步：解压与整理",
    "board_hint_upload": "下一步：上传到云盘",
    "board_hint_cloud": "下一步：备份到硬盘",
    "board_hint_archive": "硬盘 {drive} · 双备份 {dual}",
    "board_lane_tip": "{name}：{count} 门，占 {percent}%",
    "board_empty": "把课程拖到这里",
    "board_moved_one": "已把“{title}”移到“{lane}”",
    "board_moved_many": "已把 {count} 门课移到“{lane}”",
    "board_undo": "撤销移动",
    "board_undone": "已恢复到原来的状态",
    "board_check_lane": "勾选这一栏的 {count} 门课",
    "board_uncheck_lane": "取消勾选这一栏",
    "step_accessible": "保存流程：已完成 {done}／{total} 步，当前“{name}”",
    "drawer_section_steps": "保存流程",
    "drawer_step_of": "第 {step} 步 · 共 {total} 步",
    "drawer_steps_done": "全部完成",
    "drawer_watch": "观看进度",
    "drawer_subtitle": "字幕",
    "drawer_assets": "素材",
    "drawer_integrity": "完整性",
    "drawer_added_label": "加入日期",
    "drawer_delete_course": "移到回收站",
    "fmt_status_separator": " ｜ ",
    "fmt_name_separator": "｜",
    "action_health_check": "数据库健康检查与清理…",
    "health_title": "数据库健康检查与清理",
    "health_tabs_name": "检查项目",
    "health_tab_folders": "文件夹",
    "health_tab_duplicates": "重复课程",
    "health_tab_images": "孤立图片",
    "health_btn_rerun": "重新检查",
    "health_btn_stop": "停止",
    "health_btn_close": "关闭",
    "health_checking": "正在检查…",
    "health_running": "正在读取课程…",
    "health_stage_folders": "正在检查文件夹：{done} / {total}",
    "health_stage_duplicates": "正在对比重复课程：{done} / {total}",
    "health_not_checked": "尚未完成检查",
    "health_stopped": "按“重新检查”开始。检查不会改动任何数据。",
    "health_summary": "发现 {count} 个问题，可释放 {size}",
    "health_all_good": "没有发现问题",
    "health_checked_at": "检查时间 {time}",
    "health_offline_note": "另有 {count} 门课的硬盘未连接，暂时无法验证",
    "health_folder_hint": "课程绑定的文件夹不见了、改名了，或硬盘换了盘符。硬盘未连接的只列出来，不算问题。",
    "health_folder_none": "绑定的文件夹都能找到",
    "health_col_course": "课程",
    "health_col_state": "状况",
    "health_col_path": "文件夹",
    "health_state_missing": "已丢失或改名",
    "health_state_missing_tip": "硬盘已连接，但找不到这个文件夹",
    "health_state_relocated": "硬盘换了盘符",
    "health_state_relocated_tip": "同一块硬盘换了盘符，已找到文件夹的新位置",
    "health_state_offline": "移动硬盘未连接",
    "health_state_offline_tip": "移动硬盘或网络位置未连接，暂时无法验证",
    "health_new_path": "{old} → {new}",
    "health_btn_rebind": "重新选择文件夹…",
    "health_btn_use_new": "改用新位置",
    "health_btn_clear_path": "清除路径",
    "health_btn_edit": "编辑课程",
    "health_pick_folder": "选择这门课现在的文件夹",
    "health_clear_title": "清除文件夹路径？",
    "health_clear_msg": "会清除 {count} 门课记录的文件夹路径。\n先前扫描的目录树会保留，硬盘里的文件也不会改动。",
    "health_clear_offline": "其中 {count} 门只是硬盘没连接，文件夹可能还在。",
    "health_changed_title": "课程已经更改",
    "health_changed_msg": "这门课在检查后被修改或删除了，将重新检查。",
    "health_dup_hint": "选一组来并排比较。不是同一门课的话，标记后就不会再列出。",
    "health_dup_none": "没有疑似重复的课程",
    "health_col_count": "课程数",
    "health_col_reason": "原因",
    "health_group_size": "{count} 门",
    "health_reason_exact": "高度重复：网址或云盘链接相同",
    "health_reason_similar": "疑似重复：名称相似 {percent}%",
    "health_compare_name": "并排比较",
    "health_more_courses": "还有 {count} 门",
    "health_empty_value": "未填写",
    "health_field_instructor": "画师／讲师",
    "health_field_status": "下载状态",
    "health_field_cloud": "云盘链接",
    "health_field_url": "课程网址",
    "health_btn_ignore": "这些不是重复的课",
    "health_btn_restore": "重新列出已标记的（{count} 对）",
    "health_btn_delete": "移到回收站",
    "health_image_hint": "没有任何课程使用的封面与缩略图。刚创建的文件和不是本程序产生的文件只会列出，不会删除。",
    "health_image_none": "没有多余的图片",
    "health_col_file": "文件名",
    "health_col_kind": "类型",
    "health_col_size": "大小",
    "health_kind_cover": "封面",
    "health_kind_thumb": "缩略图",
    "health_file_removable": "可以清理",
    "health_file_recent": "刚创建，先保留",
    "health_file_unknown": "不是本程序产生的，保留",
    "health_btn_clean": "清理所有孤立图片",
    "health_image_total": "{count} 个文件，共 {size}",
    "health_image_listed": "列表只列出前 {count} 个",
    "health_clean_title": "清理孤立图片",
    "health_clean_msg": "会永久删除 {count} 个文件，释放 {size}。\n不会移到回收站，此操作无法撤销。",
    "health_clean_action": "永久删除",
    "health_cleaning": "正在清理图片…",
    "health_clean_done": "已删除 {count} 个文件，释放 {size}。",
    "health_clean_failed": "有 {count} 个文件正在使用中或无法删除，已跳过：",
    "fmt_list_separator": "、",
    "placeholder_course_label": "课程",
    "err_import_mode": "不支持的导入模式：{mode}",
    "err_backup_not_zip": "选择的文件不是有效的 ZIP 备份压缩包。",
    "err_backup_no_data": "备份文件中找不到 data.json。",
    "err_backup_bad_data": "data.json 格式不正确：缺少 courses 列表。",
    "err_backup_bad_entry": "data.json 第 {index} 条课程格式错误。",
    "err_backup_entry_no_title": "data.json 第 {index} 条课程缺少必填的课程名称。",
    "err_backup_read": "无法读取备份文件内容：{error}",
    "err_title_required": "课程名称为必填项。",
    "err_course_not_found": "找不到 ID 为 {course_id} 的课程。",
    "err_image_not_found": "找不到图片文件：{path}",
    "err_image_empty": "图片数据为空。",
    "err_image_format": "不支持的图片格式：{format}",
    "err_image_format_unknown": "未知",
    "err_image_unreadable": "无法解析图片内容，请确认文件未损坏且为支持格式。",
    "err_ocr_empty": "空白图片数据",
    "err_ocr_no_powershell": "找不到系统 PowerShell，无法调用 Windows 离线 OCR",
    "err_ocr_failed": "Windows OCR 运行失败",
    "err_invalid_url": "无效的网址",
    "err_update_redirect_version": "无法从 GitHub 重定向中解析最新版本号。",
    "err_update_rate_limited": "已达到 GitHub API 速率限制，备用查询也失败：{error}",
    "err_update_http": "GitHub 服务器返回错误（HTTP {code}）",
    "err_update_bad_payload": "GitHub 返回的数据格式不正确。",
    "err_update_no_tag": "GitHub Release 未包含有效的版本标签。",
    "err_update_unsafe_url": "安装包下载网址不安全，已停止下载。",
    "err_update_not_exe": "下载的文件不是有效的 Windows 可执行文件（可能被网络防火墙拦截或文件损坏）。",
    "err_update_size": "安装包大小不一致（预计 {expected} bytes，实际下载 {actual} bytes）。",
    "err_update_sha256": "安装包 SHA-256 安全哈希校验失败，已拒绝运行。",
    "err_update_no_installer": "找不到有效的安装程序：{path}",
    "sort_updated": "修改时间",
    "sort_rating": "评分",
    "sort_size": "文件大小",
    "sort_purchased": "购买日期",
    "sort_manual": "手动排序",
    "sort_random": "随机排序",
    "sort_is_descending": "从大到小、从新到旧",
    "sort_is_ascending": "从小到大、从旧到新",
    "sort_direction_name": "排序方向",
    "sort_shuffle_again": "重新随机排列",
    "sort_manual_hint": "手动排序：直接拖动课程就能调整顺序",
    "manual_move": "调整顺序",
    "manual_first": "移到最前面",
    "manual_earlier": "往前移",
    "manual_later": "往后移",
    "manual_last": "移到最后面",
    "filter_clear": "清除",
    "filter_added_name": "添加时间",
    "filter_added_all": "全部添加时间",
    "filter_added_today": "今天添加",
    "filter_added_week": "最近 7 天添加",
    "filter_added_month": "最近 30 天添加",
    "filter_added_year": "今年添加",
    "filter_size_name": "文件大小",
    "filter_size_all": "全部文件大小",
    "filter_size_small": "小于 5 GB",
    "filter_size_medium": "5～20 GB",
    "filter_size_large": "20 GB 以上",
    "filter_size_unknown": "还没有文件大小",
    "rating_name": "评分",
    "form_rating_label": "评分：",
    "rating_none": "未评分",
    "rating_star": "★{count}",
    "rating_value": "{count} 颗星",
    "rating_tip": "点星星评分，再点同一颗可以清除",
    "status_rated": "评分已更新",
    "color_name": "封面颜色",
    "color_mono": "黑白",
    "color_black": "黑色",
    "color_white": "白色",
    "color_gray": "灰色",
    "color_brown": "棕色",
    "color_pink": "粉色",
    "color_red": "红色",
    "color_orange": "橙色",
    "color_yellow": "黄色",
    "color_green": "绿色",
    "color_teal": "青色",
    "color_blue": "蓝色",
    "color_purple": "紫色",
    "color_custom": "自定义颜色…",
    "color_custom_title": "自定义封面颜色",
    "color_custom_hint": "列出封面含有相近颜色的课程。",
    "color_custom_apply": "应用",
    "color_custom_cancel": "取消",
    "color_label_hex": "色码",
    "color_label_red": "红",
    "color_label_green": "绿",
    "color_label_blue": "蓝",
    "color_label_value": "亮度",
    "nav_trash": "回收站",
    "nav_trash_tip": "已删除的课程，可以还原或永久删除",
    "trash_bar_title": "回收站里的课程不会出现在其他地方",
    "trash_bar_message": "可以还原，或永久删除；不会自动清除。",
    "trash_empty_btn": "清空回收站",
    "trash_page_title": "回收站是空的",
    "trash_page_body": "移到回收站的课程会出现在这里。",
    "trash_restore": "还原",
    "trash_delete_forever": "永久删除…",
    "trash_delete_action": "永久删除",
    "trash_delete_many": "确定要永久删除这 {count} 门课程吗？\n收藏记录与封面图片会一起删除，硬盘和云盘上的课程文件不会改动。\n删除前会先在备份文件夹自动留一份安全备份。",
    "status_restored": "已还原 {count} 门课程",
    "status_deleted_forever": "已永久删除 {count} 门课程",
    "status_trash_readonly": "这门课在回收站里，请先还原再编辑",
    "severity_info": "说明",
    "nav_section_folders": "我的文件夹",
    "nav_folders_empty": "用文件夹整理课程，一门课可以放进好几个文件夹",
    "nav_folders_all": "全部文件夹",
    "nav_folders_none": "未放入文件夹",
    "folder_new": "新建文件夹…",
    "folder_new_title": "新建文件夹",
    "folder_name_prompt": "文件夹名称：",
    "folder_new_action": "新建",
    "folder_rename": "重命名…",
    "folder_rename_title": "重命名文件夹",
    "folder_rename_action": "保存",
    "folder_up": "上移",
    "folder_down": "下移",
    "folder_delete": "删除文件夹…",
    "folder_delete_action": "删除文件夹",
    "folder_delete_msg": "确定要删除文件夹“{name}”吗？\n里面的 {count} 门课程都会保留，只是不再归在这个文件夹。",
    "folder_error_title": "无法保存文件夹",
    "folder_put_in": "加入文件夹",
    "folder_take_out": "从“{name}”移出",
    "status_foldered": "已把 {count} 门课程加入“{name}”",
    "status_unfoldered": "已把 {count} 门课程从“{name}”移出",
    "drawer_folders": "文件夹",
    "drag_courses": "{count} 门课程",
    "action_reload": "重新加载(&R)",
    "status_reloaded": "已重新加载，共 {count} 门课程",
    "action_stats": "数据库统计…",
    "stats_title": "数据库统计",
    "stats_close": "关闭",
    "stats_tab_overview": "总览",
    "stats_tab_content": "讲师与标签",
    "stats_tab_spending": "购买",
    "stats_tab_storage": "存储空间",
    "stats_courses": "全部课程",
    "stats_owned": "已购买",
    "stats_wishlist": "心愿单",
    "stats_finished": "已看完",
    "stats_average_rating": "平均评分",
    "stats_download": "下载状态",
    "stats_watch": "观看进度",
    "stats_rating": "评分",
    "stats_added_year": "每年添加",
    "stats_instructors": "课程最多的讲师",
    "stats_tags": "最常用的标签",
    "stats_channels": "购买渠道",
    "stats_spent": "总花费",
    "stats_spent_year": "每年花费（{currency}）",
    "stats_undated": "没有日期",
    "stats_not_set": "没有填写",
    "stats_course_files": "课程文件",
    "stats_total_size": "总大小",
    "stats_videos": "视频",
    "stats_scanned": "已扫描文件夹",
    "stats_database": "数据库",
    "stats_covers": "封面图片",
    "stats_backups": "自动备份",
    "stats_program_files": "程序数据占用的空间",
    "stats_media": "各归档位置的课程文件",
    "stats_calculating": "计算中…",
    "stats_size_note": "课程文件大小来自上次扫描本地文件夹的结果。",
    "stats_none": "还没有数据",
    "fmt_label_value": "{label}：{value}",
    "stats_files": "{count} 个文件，{size}",
    "title_rename_tip": "点击即可修改名称",
    "action_rename_title": "重命名标题",
    "stats_open": "查看完整统计",
    "stats_more_currencies": "另外 {count} 种货币",
    "color_swatch_tip": "{name}（{code}），占 {share}%；点击查找颜色相近的课程",
    "card_size_name": "卡片大小",
    "card_size_tip": "拖动调整卡片大小（也可以按 Ctrl 并滚动鼠标滚轮）",
    "action_cards_larger": "放大卡片",
    "action_cards_smaller": "缩小卡片",
    "action_cards_reset": "恢复默认大小",
    "err_folder_name_empty": "请输入文件夹名称。",
    "err_folder_exists": "已经有名为“{name}”的文件夹。",
    "action_help": "使用说明(&C)",
    "action_tour": "新手导览(&T)",
    "action_shortcuts": "快捷键一览(&K)",
    "btn_dialog_help": "说明（F1）",
    "empty_btn_tour": "看看怎么用",
    "help_title": "使用说明",
    "help_nav_name": "说明主题",
    "help_search_hint": "搜索说明",
    "help_results": "搜索结果",
    "help_none_title": "找不到“{text}”的说明",
    "help_none_body": "换个简单一点的说法试试，例如“封面”、“备份”或“上传”。",
    "help_show_me": "带我去",
    "help_open_it": "打开",
    "help_show_named": "{action}：{title}",
    "help_back": "回到说明",
    "help_in_more": "现在窗口比较窄，这个按钮收在“{btn_more}”里。",
    "help_start_title": "开始使用",
    "help_add_title": "添加课程",
    "help_find_title": "搜索与筛选",
    "help_organize_title": "整理收藏",
    "help_steps_title": "保存进度",
    "help_files_title": "电脑里的文件",
    "help_cloud_title": "上传到云盘",
    "help_safe_title": "备份与还原",
    "help_look_title": "外观与设置",
    "help_keys_title": "快捷键",
    "help_keys_other": "鼠标与其他",
    "help_key_wheel": "Ctrl+鼠标滚轮",
    "help_key_wheel_does": "放大或缩小卡片",
    "help_key_double": "双击课程",
    "help_key_double_does": "编辑课程",
    "help_key_help_does": "打开这个窗口的说明",
    "tour_next": "下一步",
    "tour_back": "上一步",
    "tour_skip": "跳过",
    "tour_done": "完成",
    "tour_got_it": "知道了",
    "tour_start": "开始导览",
    "tour_progress": "{now}／{total}",
    "tour_add_title": "从这里添加课程",
    "tour_add_text": "复制课程页的网址，再按 Ctrl+V 或点击这个按钮，课名、讲师、价格与封面会自动填好。",
    "tour_browser_title": "在程序里找课程",
    "tour_browser_text": "直接搜索课程网站，看到喜欢的点击“{browser_add}”就好，不用自己复制网址。",
    "tour_side_title": "想看哪些课程，点这里",
    "tour_side_text": "例如心愿单、待整理或链接快过期。往下可以创建自己的文件夹，把课程拖过去就能分类。",
    "tour_search_title": "很快找到课程",
    "tour_search_text": "输入课名、讲师或标签，简体字和繁体字会一起找。",
    "tour_drawer_title": "详细信息在右边",
    "tour_drawer_text": "点一下课程，这里会显示链接、评分与保存进度。双击课程可以编辑。",
    "tour_help_title": "随时都能再看一次",
    "tour_help_text": "点击这里或按 F1 打开使用说明，每个功能都有简单的解释。",
    "guide_tip_title": "新增了使用说明",
    "guide_tip_text": "不知道某个功能怎么用时，点击这里或按 F1 就能查，也可以先看一次导览。",
    "help_start": """\
# 花一分钟认识界面
导览会一步一步告诉你每个位置是做什么的，随时可以离开。
# 添加第一门课程
复制课程页的网址，回到这里按 Ctrl+V。课名、讲师、价格与封面会自动填好，看过没问题再点击“{form_btn_save}”。
# 还不知道要买什么
打开左侧的“{nav_browser}”，直接在程序里搜索课程网站，看到喜欢的就点击“{browser_add}”。
# 换了新电脑
在旧电脑上点击“{action_export_backup}”，把文件复制到新电脑，再用“{action_import_backup}”选择那个文件，课程与封面都会回来。
# 数据存在哪里
课程数据与封面只保存在这台电脑上，不会自动上传。更新或卸载程序时，数据都会留着。""",
    "help_add": """\
# 粘贴网址最快
复制课程页的网址，回到这里按 Ctrl+V。也可以点击“{action_add_course}”，粘贴网址后再点击“{form_btn_fetch_web}”。
网站没有写的内容会留空白，请自己填上。
# 网站读不到数据
有些网站不让程序读取，例如 Hahow 与 Udemy。请从“{nav_browser}”打开那门课，再点击“{browser_add}”。
# 换一张封面
添加或编辑课程时，可以选择图片、直接把图片拖进来，或从剪贴板粘贴。
点击“{img_btn_web_screenshot}”会拍下课程页最上方的画面，当作封面。
# 只有课程截图
把截图放进封面，再点击“{img_btn_ocr}”，就能从图片里读出课名与讲师。
# 先记下想买的课程
在“{form_section_purchase}”选择“{ownership_wishlist}”，就不会算进花费。买了之后点击“{drawer_btn_mark_purchased}”，再填价格与日期。
# 买之前先查有没有重复
点击“{btn_batch_check}”，把课名或网址一行一行粘贴进去，就会列出可能已经买过的课程。""",
    "help_find": """\
# 搜索
按 Ctrl+F，输入课名、讲师或标签。简体字和繁体字会一起找。
打开“{filter_search_outlines}”，连课程介绍与章节都会找。
# 加上条件
点击“{btn_filter}”可以只看某种状态、评分、封面颜色或文件大小，也能同时用好几个条件。
# 排序
可以按价格、评分、购买日期等排列，旁边的箭头会换方向。选择“{sort_manual}”后，直接拖动课程就能排顺序。
# 左侧的快速查看
“{nav_expiring}”是下载链接 3 天内会失效、还没下载完的课程。
“{nav_pending_work}”是已经下载，但还没解压、整理或上传的课程。
“{nav_needs_refill}”是连载还没完、缺字幕或文件损坏的课程。
# 一次看多一点
拖动滑块可以调整卡片大小，也能按住 Ctrl 再滚动鼠标滚轮。想看得更密，可以换成“{seg_view_list}”。""",
    "help_organize": """\
# 用文件夹分类
点击“{nav_section_folders}”旁的 ＋ 新建文件夹，再把课程拖过去。一门课可以放进好几个文件夹。
这只是程序里的分类，不会移动电脑里的文件。
# 评分
点一下课程，在右侧的详细面板点星星。再点一次同一颗，就会清除评分。
# 一次处理很多门课程
勾选课程角落的方块，上方会出现一排按钮，可以一起改状态、加标签、放进文件夹或上传。
# 把名称改成自己习惯的
点一下上方的标题就能改名，快速查看和文件夹都可以。
# 复制清单给别人
点击“{action_copy_list_btn}”会复制课名与网址，也可以附上封面图片。
# 看看花了多少钱
左侧的“{stats_title}”会列出花费与看完的比例，点击旁边的图标可以看更多图表。""",
    "help_steps": """\
# 卡片下方的五段是什么
由左到右是下载、解压、上传、归档、双备份，每完成一步就多亮一段。
“{step_upload}”是放到自己的云盘，“{step_archive}”是放到硬盘，两边都有就是“{step_dual_backup}”。
# 更改进度
右键点击课程，选择“{context_mark_download}”。从程序上传到云盘的课程，完成后会自动更新。
# 流程看板
“{nav_board}”按进度把课程分成五栏，拖到别的栏就会更改进度。拖错了，按 Ctrl+Z 就会回到原来的位置。
# 提醒我链接快过期
编辑课程时填上“{form_expires_label}”的日期，到期前 3 天会在课程上方提醒你。""",
    "help_files": """\
# 记下文件放在哪里
编辑课程时，在“{form_section_files}”选择本地文件夹。之后点击“{drawer_btn_open_folder}”就能直接打开。
# 记下文件夹里有什么
点击“{drawer_btn_scan}”会算出文件大小，并记下里面有哪些文件。之后就算硬盘没接上，也看得到。
# 移动硬盘换了盘符
硬盘从 E: 变成 F: 时，程序会认出是同一个硬盘，自动改好位置。没有改到的，可以点击“{action_relocate_folders}”。
# 文件夹一次改名
“{action_rename_folders}”会按固定的格式改名，例如“讲师 - 课名”。改之前会先列出结果让你确认。
# 解压缩
点击“{drawer_btn_extract}”会解开文件夹里的压缩包。需要先安装 7-Zip 或 Bandizip，两个都有免费版。""",
    "help_cloud": """\
# 登录 Google 云端硬盘
点击左侧的“{cloud_sign_in}”，会打开你平常用的浏览器，在 Google 的网页上登录。程序看不到你的密码。
# 拖过去就会上传
登录后，左侧会列出云端硬盘里的文件夹。把课程拖到文件夹上，确认后就在后台上传，你可以继续做别的事。
# 看不到云端硬盘里原来的文件夹
为了保护你的数据，程序只能看到它自己创建，或你亲自挑选的文件夹。点击 ＋ 选择“{cloud_pick_folders}”就能加进来。
# 上传会不会删掉文件
不会。上传只会添加与更新文件，不会删除电脑或云端硬盘上的东西。""",
    "help_rclone": """\
# 传到其他云盘（高级）
想传到 Google 以外的云盘，要另外安装并设置 rclone。不熟悉的话可以跳过，不影响其他功能。""",
    "help_safe": """\
# 导出备份
“{action_export_backup}”会把全部的课程数据与封面存成一个文件，建议再复制一份到别的硬盘或云盘。课程的视频不在里面。
# 导入备份
选择“{import_mode_merge_label}”会保留现在的课程，只加入新的。
选择“{import_mode_replace_label}”会换成备份里的内容，换掉之前会自动留一份备份。
# 删错了怎么办
删除的课程会先放在“{nav_trash}”，点击“{trash_restore}”就会回来。永久删除之前，程序会先问你，也会自动留一份备份。
# 检查数据有没有问题
“{title_health}”会找出不见的文件夹、重复的课程与没有用到的图片。清理之前都会先问你。""",
    "help_look": """\
# 换颜色
在设置的“{settings_appearance_group}”选择浅色、深色或高对比度，也能换主题色系。
# 让窗口透出后面的画面
“{settings_material_label}”选择玻璃，再用滑块调整透明程度。
“{settings_windows_transparency_label}”要打开才看得到玻璃。这是 Windows 的设置，任务栏和其他窗口也会一起改变。
# 关闭动画
觉得动画太多，或电脑比较慢时，可以把“{settings_motion_label}”关掉。
# 换语言
在设置的“{settings_general_group}”选择语言，重新打开程序后生效。
# 开机时自动打开
打开“{settings_autostart_label}”，登录 Windows 后就会自动打开程序。
# 更新程序
有新版本时会弹出窗口，可以马上更新、下次再说，或跳过那一版。""",
}

# v1.4 起新增的區段起點（保留給舊測試使用；現在所有欄位都必須有英文）
V14_KEYS_START = "seg_view_grid"

LANG_ZH_TW = "zh_TW"
LANG_ZH_CN = "zh_CN"
LANG_EN = "en"
DEFAULT_LANGUAGE = LANG_ZH_TW
# 語言選單用該語言自己的名稱顯示，不跟著介面語言翻譯
LANGUAGE_CHOICES: tuple[tuple[str, str], ...] = (
    (LANG_ZH_TW, "繁體中文"), (LANG_ZH_CN, "简体中文"), (LANG_EN, "English"),
)
_TABLES: dict[str, dict[str, str]] = {LANG_ZH_CN: SIMPLIFIED, LANG_EN: ENGLISH}

_ZH_TW_VALUES: dict[str, str] = {f.name: f.default for f in fields(Strings)}
_current_language = LANG_ZH_TW


def normalize_language(code: object) -> str:
    """把設定檔裡的語言代碼整理成支援的值；不認得的一律回到繁體中文。"""
    raw = str(code or "").strip().replace("-", "_").lower()
    if raw.startswith("en"):
        return LANG_EN
    if raw.startswith(("zh_cn", "zh_hans", "zh_sg")):
        return LANG_ZH_CN
    return LANG_ZH_TW


def set_language(code: object) -> str:
    """把全域 S 換成指定語言（缺漏的欄位退回繁體中文），回傳實際套用的語言代碼。"""
    global _current_language
    lang = normalize_language(code)
    table = _TABLES.get(lang, {})
    for name, zh in _ZH_TW_VALUES.items():
        object.__setattr__(S, name, table.get(name, zh))
    _current_language = lang
    _apply_qt_locale(lang)
    return lang


def _apply_qt_locale(lang: str) -> None:
    """日期欄位的月份、星期名稱跟著介面語言（只影響之後才建立的元件）。"""
    try:
        from PySide6.QtCore import QLocale
    except ImportError:  # pragma: no cover - 純資料層測試不一定載入 Qt
        return
    if lang == LANG_EN:
        QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    elif lang == LANG_ZH_CN:
        QLocale.setDefault(QLocale(QLocale.Language.Chinese, QLocale.Script.SimplifiedHanScript, QLocale.Country.China))
    else:
        QLocale.setDefault(QLocale.system())


def current_language() -> str:
    return _current_language


def language_display_name(code: object) -> str:
    lang = normalize_language(code)
    return next(name for key, name in LANGUAGE_CHOICES if key == lang)


def install_qt_translation(app) -> bool:
    """中文介面載入 Qt 內建元件（確認視窗的是／否、輸入框右鍵選單）的翻譯。

    建立 QApplication 之後呼叫一次；英文是 Qt 的預設文字，不必載入。
    """
    if _current_language == LANG_EN:
        return False
    from PySide6.QtCore import QLibraryInfo, QTranslator

    translator = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    return translator.load(f"qtbase_{_current_language}", folder) and app.installTranslator(translator)
