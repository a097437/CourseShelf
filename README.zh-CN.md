# 课程收藏簿（CourseShelf）

[繁體中文](README.md) | [简体中文](README.zh-CN.md) | [English](README.en.md)

**课程收藏簿（CourseShelf）** 是一款专为 **Windows 10 / 11** 打造的免费、开源原生桌面软件，帮你轻松整理在各个在线学习平台购买过的绘画、3D 等各类在线课程。

所有数据都保存在你自己的电脑上，**不是网页服务，浏览课程列表不需要打开浏览器，也不依赖任何云服务账号**。无论你买了几十门还是几百门课，都能集中管理课程网址、购买价格、百度网盘／Google 云端硬盘链接、提取码、解压密码、本地文件夹和观看进度。

![课程收藏簿主窗口：左侧导航、中间课程封面卡片、右侧详细面板](docs/screenshots/cover-shelf-zh-cn.png)

---

## 功能特色

- **纯原生 Windows 桌面体验**：使用 Python 3.11～3.13、PySide6（Qt 6 Widgets）与 FluentQt 组件开发，界面符合 Windows 11 风格，完全不使用 WebView 或网页封装技术，启动快、内存占用低。
- **自动识别网页与截图**：
  - 粘贴课程网址后，会在后台自动抓取网页标题、画师／讲师名称和官方高清封面图（支持 OpenGraph、JSON-LD、`__NEXT_DATA__`，以及从 Coloso 网址结构推测）。
  - 如果网站无法提供封面图，或者手动点击“截取网页”，会自动通过 Windows 自带的 Microsoft Edge（或 Chrome）无头模式截取 `1280×720` 的真实网页画面作为封面。
- **购买价格与多币种累计花费统计**：
  - 可以填写购买金额与币种（`TWD` / `CNY` / `USD` / `JPY` / `KRW`），在卡片、列表和详细面板中清晰显示。
  - 状态栏会实时显示筛选结果中已下载的课程数，以及各币种的累计花费。
- **百度网盘／Google 云端硬盘下载与密码管理**：
  - 有专门的“云盘链接”“提取码”“解压密码”字段；直接粘贴卖家发货的整段百度分享文字（如 `链接：https://pan.baidu.com/s/... 提取码：abcd 解压密码：xxx`），就会自动拆分并填入对应字段（在主窗口按 `Ctrl+V` 也可以）。
  - 详细面板和右键菜单可以一键打开云盘链接、一键复制提取码与解压密码。
  - **防止重复购买**：除了标准化比对课程官网网址，也会标准化比对百度网盘（含 `/s/` 与 `surl=`）和 Google 云端硬盘（文件／文件夹 ID）链接。
- **绑定本地文件夹、处理进度与观看进度**：
  - 下载状态是一条处理流程：`未下载` → `下载中` → `待解压整理` → `待上传云盘` → `已上传个人云盘`／`已归档硬盘`／`云盘＋硬盘双备份`；另外还有观看进度（`未观看`／`观看中`／`已看完`）与文件完整性，在卡片和右键菜单中都能快速查看与切换。
  - 绑定本地或移动硬盘上的课程文件夹，一键用 Windows 文件资源管理器打开（移动硬盘未连接时会有友好提示）。
  - 可以标记字幕类型（繁中／简中／AI 机翻中文／原文／无字幕）与“附笔刷／工程文件／素材”，并通过上方的“筛选”按钮快速过滤。
- **卡片与列表两种视图、多选标签与异步缩略图缓存**：
  - 左侧标签栏支持多选筛选并显示课程数量，搭配延迟搜索（Debounce）与 480px 异步缩略图缓存，500 门以上的课程依然滚动流畅。
  - 封面图支持选择文件、拖放、从剪贴板粘贴、自动抓取官网图片与网页截图；大图会自动等比例缩小到 1600px 以内，没有图片时会根据讲师名称生成固定的专属色块。
- **复制纯文本清单与完整的 `.zip` 备份**：
  - 一键把当前筛选结果复制成纯文本清单（含价格与标签）。
  - 导出／导入单个 `.zip` 备份文件（含 `data.json` 与 `images/`），支持 **合并**（根据官网网址与云盘链接自动跳过重复课程）与 **全部替换**（需要再次确认，防止误删），并完全兼容旧版 v1 备份文件。

- **v1.4 工作流程**：
  - **右侧详细面板与左侧导航**：点击一门课程，右侧就会显示封面、所有链接与密码（一键复制）、本地文件夹与购买信息；左侧有快速查看（心愿单、链接即将过期、待整理、待补档…）、归档硬盘与标签。勾选多门课程，可以批量修改状态、评分、加标签、放进文件夹或移到回收站。
  - **多组云盘资源与个人归档**：除了卖家的来源链接，还能记录自己的归档链接、链接到期日，以及多组额外资源（笔刷包、字幕补丁、第二个分享链接）。
  - **本地文件夹工具**：在后台扫描文件夹大小、视频数量与目录树（硬盘没有连接也能查看）；移动硬盘的盘符变了会自动找回；按模板重命名文件夹；用 7-Zip／Bandizip 一键解压（自动填入解压密码）。
  - **拖动上传到 Google 云端硬盘**：在左侧登录 Google 后，把课程拖到云盘文件夹就会在后台上传，断线会自动接着传，完成后自动更新状态并记下网址。登录是可选的，不登录也能使用其他所有功能。
  - **用 Rclone 上传个人云盘**：生成 `rclone copy` 命令，或在后台依次上传并显示进度与日志，完成后自动更新状态并填入归档路径。
  - **购买前批量查重与心愿单**：一次粘贴卖家的课程列表，分成已拥有、疑似重复（繁简、全角半角与网址写法都会比对）、已在心愿单与未购买；心愿单里的课程购买后，可以一键转为已购买。
- **保存进度条**：每张课程卡片底部有下载、解压、上传、归档、双备份五段进度，一眼就能看出哪些课程还没有备份好。
- **排序与筛选**：按添加、修改或购买时间、名称、讲师、评分、价格与文件大小排序，也可以手动拖动或随机排列；可以用评分、封面颜色（含自定义颜色）、添加时间与文件大小等条件筛选。
- **我的文件夹与评分**：把课程拖进左侧文件夹分类，一门课程可以放进多个文件夹，不会移动电脑上的文件；每门课程可以评 1 到 5 颗星。
- **自定义外观**：点击标题就能修改视图名称，用滑块或 Ctrl＋鼠标滚轮调整卡片大小；卡片与详细面板会列出封面的主要颜色，点击颜色可以找出颜色相近的课程。
- **回收站**：删除的课程可以还原，永久删除前会先询问并自动备份。
- **数据库统计**：用条形图查看下载状态、观看进度、讲师、标签、每年花费与占用空间；左侧导航下方也会显示重点数字。
- **主题与色系**：浅色、深色、高对比度或跟随系统；另有雾蓝、鼠尾草绿、干枯玫瑰、藕紫、燕麦奶茶五种莫兰迪色系，在“设置 → 外观”中选择后立即生效。
- **课程主视觉截图**：从课程网页截取含标题与讲师名字的主视觉图（宽 1920 像素）当封面，也可以下载到电脑。
- **课程介绍与大纲快照**：识别课程网址时，把课程介绍与章节大纲保存成纯文本，网页下架后仍能查阅、复制与搜索。
- **数据库健康检查与清理**：在后台找出丢失的文件夹、疑似重复的课程与没有课程使用的图片，可以逐项处理或一次清理。
- **玻璃效果**：窗口可以改成透出壁纸色调的“柔和玻璃”，或透出后方画面的“清透玻璃”，用滑块调整透明程度（需要 Windows 11 22H2 以上）。
- **繁體中文／简体中文／English 界面**：在“设置 → 常规”中切换界面语言，重新启动后生效。

### 键盘快捷键

| 快捷键 | 功能说明 |
| :--- | :--- |
| `Ctrl+N` | 添加课程 |
| `Ctrl+V` | 快速添加（剪贴板中是课程网址、百度／Google 云端硬盘分享文字或图片时，会自动填入添加窗口） |
| `Ctrl+F`／`Ctrl+K` | 定位到上方搜索框 |
| `Ctrl+E` | 编辑当前选中的课程 |
| `Ctrl+Shift+C` | 复制当前课程的封面图片 |
| `Ctrl+I` | 显示／隐藏右侧详细面板 |
| `Ctrl+Shift+D` | 打开购买前批量查重 |
| `Ctrl+A` | 全选本页课程 |
| `F5`／`Ctrl+R` | 重新加载数据库 |
| `F2` | 修改标题名称 |
| `Ctrl` 加上 `+`／`-`／`0` | 放大、缩小卡片，或恢复默认大小 |
| `Delete` | 把当前选中的课程移到回收站 |

---

## 下载与安装方法（Windows 10 / 11）

1. 前往本项目的 **[GitHub Releases](https://github.com/a097437/CourseShelf/releases)** 页面。
2. 下载最新版本的 Windows 安装程序 `CourseShelf-Setup-x.y.z.exe`。
3. 运行安装程序，选择语言（繁体中文、简体中文或英文），再按照提示选择安装位置，以及是否创建桌面快捷方式与开始菜单快捷方式。第一次安装时，软件会直接使用你选择的语言。
4. 以后需要卸载时，可以从“Windows 设置 → 应用 → 安装的应用”或开始菜单运行卸载程序；卸载时会询问是否保留个人课程列表与图片数据。

#### 关于 Windows SmartScreen“Windows 已保护你的电脑”提示

本项目是免费开源软件，发布的 Windows 安装文件目前**没有购买商业代码签名证书（Code Signing Certificate）**。第一次运行下载的安装文件时，Windows Defender SmartScreen 可能会弹出蓝色窗口，显示“Windows 已保护你的电脑”。

如果你确认安装文件是从本项目官方 GitHub Releases 页面下载的：
1. 点击窗口中的 **“更多信息”（More info）**。
2. 点击下方出现的 **“仍要运行”（Run anyway）**，就能正常启动安装程序。
3. 如果你不放心运行预先编译的安装文件，也可以直接查看本项目的全部源代码，并按照下方“从源代码运行”的步骤自行启动。

---

## 用示例数据快速试用

项目中的 [`sample/sample-backup.zip`](sample/sample-backup.zip) 附有 **3 门虚构的示例课程**（包含价格、币种、下载／观看状态、字幕、素材与示例封面）。启动软件后：
1. 点击窗口上方的 **“备份 ▾ → 导入备份...”**。
2. 选择 `sample/sample-backup.zip` 并选择“合并”，就能体验所有筛选、花费统计与详细面板功能。

---

## 从源代码运行（Windows）

需要安装 **Python 3.11～3.13**（界面组件库 FluentQt 目前不支持 3.14 以上）：

```powershell
# 1. 获取源代码
git clone https://github.com/a097437/CourseShelf.git
cd CourseShelf

# 2. 创建并激活虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. 安装依赖包
pip install -r requirements.txt

# 4. 启动课程收藏簿
python -m courseshelf
```

---

## 打包与制作 Windows 安装文件

### 1. 用 PyInstaller 打包可执行文件

```powershell
pip install pyinstaller

# （可选）重新从原创 SVG 生成 PNG / ICO 图标与示例备份文件
python scripts/generate_assets.py
python scripts/generate_sample_backup.py

# 按照 CourseShelf.spec 打包
pyinstaller CourseShelf.spec --noconfirm --clean
```

生成的可执行文件位置：`dist\CourseShelf\CourseShelf.exe`。

### 2. 用 Inno Setup 6 制作 Windows 安装程序

1. 安装 [Inno Setup 6](https://jrsoftware.org/isinfo.php)（6.5 以上），并确认它的 `Languages` 文件夹里有 `ChineseTraditional.isl` 与 `ChineseSimplified.isl`；没有的话，可以从 [Inno Setup 官方仓库](https://github.com/jrsoftware/issrc/tree/main/Files/Languages) 获取。
2. 先完成上方的 PyInstaller 打包步骤，确认已经生成 `dist\CourseShelf\CourseShelf.exe`。
3. 在终端中运行：
   ```powershell
   & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.2.0 installer\CourseShelf.iss
   ```
4. 编译完成后，`dist\` 中会生成 `CourseShelf-Setup-1.2.0.exe`。

### 3. 用 GitHub Actions 自动构建与发布

本项目已经配置好 [`.github/workflows/release.yml`](.github/workflows/release.yml)。只要推送 `v*` 格式的版本标签（例如 `v1.2.0`）：

```bash
git tag v1.2.0
git push origin v1.2.0
```

GitHub Actions 就会自动在 Windows 环境中运行测试、打包 Windows 安装文件（`CourseShelf-Setup-1.2.0.exe`），并上传到对应的 GitHub Release。

---

## 数据保存位置与备份说明

软件使用 `platformdirs` 获取 Windows 标准的用户数据目录（也可以在软件的“设置”窗口中直接查看路径，并点击“打开文件夹”）：

- **Windows**：`%APPDATA%\CourseShelf`（即 `C:\Users\<用户名>\AppData\Roaming\CourseShelf`）

文件夹内容：
- `courses.db`：SQLite 数据库（内含结构版本号与自动无损迁移机制）
- `images/`：缩放优化后的课程封面图片，以及 `images/thumbs/` 中的 480px 缩略图缓存
- `settings.json`：主题配色、视图模式与窗口位置大小等设置
- `courseshelf.log`：运行时的错误日志文件

**隐私**：软件没有自己的服务器，也不跟踪使用情况。登录 Google 后会用到哪些数据，请看[隐私政策](https://a097437.github.io/CourseShelf/zh-cn/privacy.html)。

**备份建议**：换电脑或重装系统前，只要在软件中点击“备份 ▾ → 导出备份...”生成 `.zip` 文件，再到新电脑上通过“导入备份...”加载，就能完整还原所有课程、价格、云盘密码、标签、笔记与封面图片。

---

## 运行测试与参与贡献

```powershell
pip install pytest
pytest
```

欢迎社区贡献！所有界面文字都集中在 [`courseshelf/i18n.py`](courseshelf/i18n.py)，详情请参阅[贡献指南（CONTRIBUTING.md，繁体中文）](CONTRIBUTING.md)。更新内容请看[更新日志](CHANGELOG.zh-CN.md)。

---

## 许可协议

- 本项目源代码采用 [MIT License](LICENSE) 发布。
- 第三方依赖包（PySide6 LGPL-3.0、FluentQt、Pillow、platformdirs）的许可信息请见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
