# 申請 Google 登入代碼

課程收藏簿的「登入 Google」需要一組登入代碼，讓 Google 知道是哪個程式要登入。**整個專案只要申請一次，免費，不用綁信用卡。** 使用課程收藏簿的人不必做這些事，按「登入 Google」就好。

還沒有代碼時，程式會把 Google 雲端硬碟的功能整個藏起來，其他功能不受影響。

> Google 會把其中一個電子郵件（步驟 3 的「使用者支援電子郵件」）顯示給登入的人看。不想公開自己的信箱，先建立一個 Google 群組，用群組的地址代替：
>
> 1. 打開 [Google 網路論壇](https://groups.google.com/my-groups)，按「建立群組」。名稱和地址不要用到本名或原本的信箱帳號，例如 `courseshelf-support`。
> 2. 隱私設定：張貼選「網路上的任何人」（別人才能寄信過來），加入選「僅限受邀的使用者」，搜尋、查看會話與查看成員都選範圍最小的，別人才查不到你是擁有者。
> 3. 步驟 3 的選單就能選到這個群組。已經填了自己的信箱，也可以之後到「品牌」頁更換。

## 步驟

1. **建立專案**：打開 [建立專案](https://console.cloud.google.com/projectcreate)，用 Google 帳號登入。專案名稱填 `CourseShelf`，按「建立」。之後每個頁面的最上方都要確認選到的是這個專案。
2. **開啟兩項服務**：打開下面兩頁，各按一次「啟用」。
   - [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com)：上傳檔案、讀取資料夾。
   - [Google Picker API](https://console.cloud.google.com/apis/library/picker.googleapis.com)：讓使用者挑選現有的雲端資料夾。
3. **填寫登入畫面的資料**：打開 [品牌](https://console.cloud.google.com/auth/branding)，按「開始使用」。
   - 應用程式名稱：`課程收藏簿`
   - 使用者支援電子郵件：登入的人看得到，建議選上面建立的群組
   - 目標對象：選「外部」（選其他的，別人就不能登入）
   - 聯絡資訊：填自己的信箱（只有 Google 會用到）
   - 勾選同意政策，按「繼續」，再按「建立」。
   - 不要上傳標誌；上傳後會多一道審查。
4. **設定權限範圍**：打開 [資料存取](https://console.cloud.google.com/auth/scopes)，按「新增或移除範圍」，勾選結尾是 `/auth/drive.file` 的那一項，按「更新」，再按「儲存」。
   - 只選這一項。它屬於「非機密範圍」，不必送審。
   - 其他雲端硬碟的範圍會讓程式看到整個雲端硬碟，還要每年付費做安全性評估，不要勾選。
5. **填寫首頁與隱私權政策**：回到 [品牌](https://console.cloud.google.com/auth/branding)，填好後按「儲存」。沒有這兩個網址，下一步的發布按鈕不能按。
   - 應用程式首頁：`https://a097437.github.io/CourseShelf/`
   - 應用程式隱私權政策連結：`https://a097437.github.io/CourseShelf/privacy.html`
   - 已授權網域：`a097437.github.io`
   - 兩個網頁放在 `site/`，合併到 `main` 後會由 `.github/workflows/pages.yml` 自動更新。程式存取或使用 Google 資料的方式有改變時，三種語言的隱私權政策都要一起改。
6. **正式發布**：打開 [目標對象](https://console.cloud.google.com/auth/audience)，按「發布應用程式」，再按「確認」。
   - 沒有做這一步，登入每 7 天就會失效，而且只有列在測試名單上的人能用。
7. **下載登入代碼**：打開 [用戶端](https://console.cloud.google.com/auth/clients)，按「建立用戶端」。
   - 應用程式類型選「電腦版應用程式」（一定要選這個）。
   - 名稱填 `CourseShelf`，按「建立」，然後**立刻按「下載 JSON」**。這個檔案只有建立當下能下載，關掉視窗就看不到了；錯過時刪掉重新建立即可。
   - 半年都沒有人登入過，Google 會自動刪除這組代碼。30 天內可以在同一頁復原。

## 下載的檔案要放哪裡

**在自己的電腦測試**：把檔案改名為 `google_client.json`，放進 `courseshelf/assets/`。這個檔名已列入 `.gitignore`，不會被提交。放在其他地方也可以，用環境變數 `COURSESHELF_GOOGLE_CLIENT` 指定完整路徑。

**讓正式發布的安裝檔也有這個功能**：把檔案內容存成 GitHub 的加密設定，名稱是 `GOOGLE_CLIENT_JSON`。

1. 打開 GitHub 專案的「Settings → Secrets and variables → Actions」。
2. 按「New repository secret」，Name 填 `GOOGLE_CLIENT_JSON`。
3. 用記事本打開下載的檔案，把全部內容貼到 Secret，按「Add secret」。

發布流程會在打包前把它寫進程式。沒有設定時仍然可以發布，只是 Google 雲端硬碟的功能會藏起來，流程裡會出現一則警告。

不要把檔案內容貼到 Issue、PR 或聊天室。如果不小心公開了，到「用戶端」頁面刪除舊的，再重新建立一個；使用者要更新程式並重新登入。

## 程式能看到什麼

- 只看得到程式自己建立的，以及使用者在 Google 畫面上挑選的資料夾。
- 只會新增與更新檔案，不會刪除雲端上的檔案。
- 看不到使用者的密碼。登入憑證用 Windows 帳號加密，存在自己電腦的 `google_drive.bin`，不會放進備份。
