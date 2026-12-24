---
name: public-audio-downloader
description: 根据音乐、歌曲、戏曲或曲艺名称搜索公开播客，核对公开元数据后下载 RSS 音频并转换为所选码率的 MP3，提供本地 HTML 工作台、命令行和 Windows EXE。用户要求按曲名、剧名或演唱者下载公开音频、选择输出码率、把播客音频保存到本地或构建可复用的音频检索下载技能时使用。不用于绕过登录、付费、DRM、会员或仅 App 播放的限制，也不抓取 QQ 音乐或网易云音乐的受保护完整音频。
---

# 公开播客音频搜索与下载

使用本技能中的 `scripts/music_sources.py`、`scripts/public_audio.py` 或本地 HTML 工作台搜索公开播客 RSS 与开放音乐 API（Jamendo、Audius、Internet Archive、SoundCloud），确认版本后试听并下载为 MP3。完整音频只使用公开 RSS 的 `enclosure` 与开放 API 明确返回且允许下载的地址，不解析受保护页面的临时音频地址。

## 入口选择

- **HTML 交互工作台**：运行 `python scripts/web_app.py` 或 `python scripts/app_entry.py`，浏览器打开 `http://127.0.0.1:8765/`。界面只保留“01 检索与设置”和“02 播放与下载”两个全屏页面，采用现代简约质朴风格，适合人工选择单个或多个音源、试听版本、设置输出码率并查看下载进度。
- **命令行 / 自动化**：使用 `python scripts/public_audio.py search|download`，适合 Agent 批量调用。
- **Windows EXE**：项目上一级 `release\PublicAudioDownloader.exe` 已内置 Python 与 FFmpeg。无参数双击会静默在后台启动 HTML 工作台，不弹出控制台窗口，重复双击会复用已运行服务；自动化命令行优先使用 `python scripts/app_entry.py` 或 `python scripts/public_audio.py`。

## 工作流程

1. **确定请求**：提取曲名或剧名、演唱者约束、完整性要求（全本、选段或分集）、输出码率及输出目录。用户只说“下载某曲”时，优先匹配公开、完整、版本证据清楚的候选。
2. **搜索候选**：先列出版本，不直接批量下载。

   ```text
   python scripts/public_audio.py search "曲名" [--artist 表演者] [--alias 别名] [--album 公开专辑ID或RSS] [--feed 公开RSS]
   ```

   - 若公开目录搜索不到中文戏曲专辑，先用普通网页搜索查找公开播客主页、RSS 或专辑 ID，再通过 `--album` 或 `--feed` 搜索。
   - 只接受公开 RSS 和公开页面；不要逆向受保护接口，不要提取仅 App 可播的音频。
   - 使用 `--json` 时可读取 `episodes` 与 `errors`，并检查命令退出码。
   - 完整曲名与节目标题互为包含关系时也会匹配，例如搜索“翠姐姐回娘家”可匹配标题“回娘家”。
   - HTML 工作台的每条结果都有“试听”按钮，可在下载前通过本地流式转发播放公开 RSS 音频，确认版本后再下载。试听不写入磁盘，也不能替代版本元数据核验。
   - 试听播放条内单行显示当前歌词，通过 `/api/lyrics` 在线检索同步 LRC（优先网易云音乐，其次 QQ 音乐与 LRCLIB），随播放进度和拖动同步切换；仅检索歌词文本与时间轴，不下载商业平台音频。
   - 检索与输出设置在第一页完成；点击搜索后自动进入第二页查看结果、试听、下载队列。
   - 搜索结果操作区直接显示当前输出码率，切换档位时同步更新，不再展示原始页面外链；来源地址仍保留在下载清单中供追溯。

- HTML 检索页可单选或多选 5 个公开音源：公开播客 RSS、Jamendo、Audius、Internet Archive、SoundCloud。后端 `POST /api/search` 接收 `sources` 数组并并行检索，按 `rss → jamendo → audius → archive → soundcloud` 合并、重新编号；网页响应不暴露上游地址或错误详情，界面仅显示结果数量，部分来源受限时只提示“当前环境下已全部列举”。
   - Jamendo 需要 `JAMENDO_CLIENT_ID` 环境变量或前端本地填写的 Client ID（仅保存在浏览器本地存储并由本地后端转发）；SoundCloud 需要 `SOUNDCLOUD_ACCESS_TOKEN` 或 `SOUNDCLOUD_CLIENT_ID` 环境变量。未配置凭证时该来源返回提示，不影响其他已选音源。
   - 结果中的 `download_allowed=false` 条目（如 Audius 未开放下载、SoundCloud 未开启下载）只能试听，前后端都会拒绝下载；不要把普通流媒体流转存为 MP3。
   - 结果卡片展示来源、序号、格式、大小/时长、可下载/仅试听、授权说明、日期与当前输出码率标签；顶部仅显示结果数量，返回检索按钮为主题色胶囊样式。
   - `web/guard.js` 在页面层屏蔽右键菜单、F12、Ctrl+U、Ctrl+S 与常见开发者工具快捷键；这只是前端防护，不能替代桌面端 WebView 禁用开发者工具等更强隔离。

3. **核对版本**：逐项查看标题、专辑、播客作者、来源类型、权利说明与分集数。不要把播客作者、上传者或 API 推广者当成演唱者；`--artist` 只做公开文本匹配。若用户指定演唱者而元数据无法确认，告知无法验证，不得把未标注版本写成该演唱者版本。对同名、节选、多个分集或仅试听的结果保留真实状态。自动结果有多个明显不同版本且用户要求指定版本时，先请用户试听或选编号。
4. **下载所选版本**：

   ```text
   python scripts/public_audio.py download "曲名" [相同搜索选项] --select 编号 --bitrate 192k --output "目标目录"
   ```

   - `--select` 支持 `1`、`1,3-5` 或 `all`。只有用户确实需要全部匹配结果时才用 `all`。
   - `--bitrate` 支持常见 MP3 码率，HTML 界面提供 `96`、`128`、`192`、`320` kbps。所有来源都会重新编码为所选码率的 MP3。
   - 指定全本时核对分集是否完整；不要默认把所有同名汇编都下载下来。
   - 不要把旧文件覆盖掉；同名文件默认跳过，仅在用户明确同意覆盖时加 `--overwrite` 或在 HTML 中勾选覆盖。
   - 使用实际用户目录，不把路径硬编码为其他人的桌面。HTML 默认目录为桌面 `SX`。

5. **校验与交付**：脚本会调用 FFmpeg 完整解码校验；失败会停止并报告。HTML 工作台下载队列会显示下载、转码、校验进度。目标音乐文件夹内应只出现 MP3 文件，不得出现 `download_manifest.json` 等额外文件；来源清单保存在用户应用数据目录（Windows：`%LOCALAPPDATA%\PublicAudioDownloader\manifests\`）。确认目标目录中的 MP3 文件大小正常。向用户报告下载数量、文件名、输出码率、版本依据，以及未下载或无法确认的部分。交付时只提供最终本地文件，不编造未成功生成的音频。

## 商业音乐平台边界

- QQ 音乐与网易云音乐的完整音频下载属于平台版权与授权范围。不得通过网页抓包、第三方非官方 API、临时媒体流或绕过登录/会员/DRM 的方式下载。
- HTML 工作台中的 QQ 音乐标签只提供官方网页搜索和官方歌曲页跳转。
- HTML 工作台中的网易云音乐标签只提供官方网页搜索和官方单曲外链播放器；VIP、版权受限或下架歌曲可能无法播放。
- 若用户提供自己的官方开放平台凭证并明确要求接入，可另建独立适配器；当前项目不包含 QQ 音乐或网易云音乐的凭证、签名或完整音频下载代码。

## HTML 工作台

- 网页资源位于 `web/`，本地后端位于 `scripts/web_app.py`，API 音源适配器位于 `scripts/music_sources.py`，统一入口为 `scripts/app_entry.py`。
- 服务仅绑定 `127.0.0.1`。默认端口 `8765`，被占用时自动选择空闲端口。
- 接口：`GET /api/config`、`GET /api/preview?url=...`、`GET /api/job/<id>`、`POST /api/search`（可选 `sources` 数组与 `jamendo_client_id`）、`POST /api/download`。
- 试听接口仅转发公开 HTTP(S) 音频并支持浏览器 Range 请求，不缓存、不落盘；浏览器不支持或来源失效时提示用户下载后本地播放。SoundCloud 媒体请求仅在对应域名附带 OAuth 头。
- 搜索结果卡片可加载 API 提供的 HTTPS 封面图；CSP `img-src` 允许 `https:`，页面不加载外部脚本或字体。
- Windows 下 FFmpeg 转码与解码校验使用隐藏窗口选项（`CREATE_NO_WINDOW` + `SW_HIDE`），窗口版 EXE 下载过程中不会弹出控制台窗口。
- 下载任务串行执行并轮询进度；不要同时发起多个浏览器标签页写入同一目录，以免同名文件竞争。
- 页面不加载外部脚本或字体；网易云官方外链播放器仅通过 CSP 白名单嵌入 `https://music.163.com`。

## 依赖与错误处理

- Python 3.10+；转换需要 FFmpeg，可通过 `FFMPEG_PATH`、系统 `PATH` 或 `python -m pip install -r requirements.txt` 提供。
- 来源返回 403/404、App 跳转页、登录页或空内容时，记录该版本不可得并继续检查其他公开来源；不要绕过访问控制。
- 《闹稽山》等别名可用 `--alias`；同名但不同题材的《包公案》等需先核对作品名称，不能只按关键词直接认定。
- 本工具记录来源，不改变音频版权。下载和后续使用需遵守法律及来源条款。

## 构建与测试

```powershell
python -m unittest discover -s tests -v
.\build.ps1
```

构建脚本使用 PyInstaller 把 `scripts/app_entry.py`、`scripts/public_audio.py`、`scripts/web_app.py`、`web/` 和 `imageio-ffmpeg` 打入单文件 EXE。未签名的本地构建可能触发 Windows SmartScreen，不得声称已签名。