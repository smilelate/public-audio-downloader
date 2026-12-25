# Public Audio Downloader

[![Tests](https://github.com/smilelate/public-audio-downloader/actions/workflows/tests.yml/badge.svg)](https://github.com/smilelate/public-audio-downloader/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**GitHub 仓库：** <https://github.com/smilelate/public-audio-downloader>

一个面向 AI Agent 与桌面用户的开源公开音频工具：根据音乐、歌曲、戏曲或曲艺名称检索公开播客与开放音乐 API，确认版本后试听或下载并转码为 MP3，同时生成可追溯的来源清单。

项目提供三种使用方式：

- **HTML 交互工作台**：两页式现代简约界面，可选择 96 / 128 / 192 / 320 kbps 输出码率，可自由拉伸适配窗口。
- **Python 命令行 / 终端交互**：适合批处理与 Agent 自动化。
- **Windows 单文件 EXE**：内置 Python 运行时与 FFmpeg，静默后台运行，双击只打开浏览器工作台，不弹出黑色控制台窗口。

> 完整音频下载仅处理公开 RSS `enclosure`、开放 API 明确返回且允许下载的音频（Jamendo、Audius、Internet Archive、SoundCloud 官方接口）以及悦听音源解析出的可用 MP3；网盘资源仅展示、打开或复制夸克 / 百度分享链接，不替代网盘客户端下载。QQ 音乐与网易云音乐只提供官方网页搜索、官方歌曲页或官方外链试听入口；不绕过登录、会员、付费、DRM 或平台访问限制。

## 功能

- 检索页可单选或多选 7 个音源：公开播客 RSS、Jamendo、Audius、Internet Archive、SoundCloud、网盘资源与悦听音源，结果合并后按来源标注。
- 网盘资源：按关键词检索夸克网盘 / 百度网盘分享资源，将其作为独立结果行附在列表末尾；解析成功后显示绿色“可下载”标签（点击打开），未解析时点击“获取链接”内联补全，并可一键复制。
- 悦听音源：检索并解析 MP3 直链，结果行内以“可在线试听”标签替代网址显示，点击即可在线试听，也可直接下载完整曲目；自动过滤 12 秒试听片段与不可用曲目。
- 所有界面只显示“可下载 / 可在线试听 / 获取链接”等状态文案与结果数量，不展示音频直链、网盘网址、上游接口地址或错误详情。
- 每条结果展示来源、序号、格式、大小/时长、可下载/仅试听、授权说明、日期与当前输出码率等详细标签；仅对允许下载的曲目开放下载按钮。

- 按曲名、别名、演唱者和公开专辑搜索音频版本。
- 支持 Apple Podcasts 公开目录搜索，也支持直接传入公开 RSS 地址或喜马拉雅公开 RSS 专辑 ID。
- 搜索时先列出候选版本，再按编号选择下载，避免误下同名内容。
- HTML 搜索结果提供“试听”按钮，可在下载前流式试听公开 RSS 音频，确认是否为所需版本。
- 试听条内单行显示当前歌词：在线检索公开同步歌词（优先网易云音乐，其次 QQ 音乐与 LRCLIB），随播放进度和拖动自动切换；仅获取歌词文本与时间轴，不下载商业平台音频。
- HTML 界面仅保留两个全屏页面：“01 检索与设置”和“02 结果与下载”，采用现代简约质朴风格，窗口可自由拉伸。
- 每条搜索结果直接显示当前输出码率，切换四档码率时同步更新；结果操作区不再显示原始页面外链。
- HTML 界面提供四档输出码率：96、128、192、320 kbps。
- 所有下载结果统一按所选码率重新编码为 MP3，并执行 FFmpeg 完整解码校验。
- FFmpeg 转码与校验子进程在 Windows 上以无窗口、隐藏方式运行，不会闪出黑色控制台窗口。
- 下载队列显示下载、转码、校验进度；失败不会留下看似完成的 MP3。
- 下载文件夹内只保存 MP3 文件；来源清单不写入音乐目录，而是保存在用户本地应用数据目录（Windows 为 `%LOCALAPPDATA%\PublicAudioDownloader\manifests\`），记录专辑、作者、页面地址、RSS 地址、来源音频地址与输出码率。
- 默认跳过同名文件；只有显式选择“覆盖同名文件”或传入 `--overwrite` 才覆盖。
- 内置本地 HTTP 服务只监听 `127.0.0.1`，不向局域网或公网开放。

## 音源范围

| 音源 | 搜索 | 播放 | 下载完整音频 | 说明 |
| --- | --- | --- | --- | --- |
| 公开播客 / RSS | 支持 | 本地流式转发试听 | 支持 | 仅限 RSS `enclosure` 明确公开的音频 |
| Jamendo | 支持 | 支持 | 仅 `audiodownload_allowed=true` | 需要免费 `client_id`；只保存在本机浏览器或环境变量，由本地后端转发 |
| Audius | 支持 | 支持 | 仅作者开放下载且返回下载地址 | 使用公开 REST API；普通流媒体曲目仅试听，不转存为 MP3 |
| Internet Archive | 支持 | 支持 | 支持公开音频文件 | 无需密钥；逐条读取元数据与权利说明，优先选择 MP3 文件 |
| SoundCloud | 支持 | 支持 | 仅作者开启下载且返回 `download_url` | 需要官方应用凭证 `SOUNDCLOUD_ACCESS_TOKEN`（推荐）或 `SOUNDCLOUD_CLIENT_ID` |
| 网盘资源 | 支持 | 不适用 | 不适用（打开 / 复制网盘链接） | 仅保留夸克与百度网盘分享资源；仅展示、复制或打开链接，不显示网址文本 |
| 悦听音源 | 支持 | 支持 | 支持 | 解析站点公开搜索链路并附带可用 MP3 直链；自动过滤试听片段，仅展示完整曲目 |
| QQ 音乐 | 跳转官方网页搜索 | 跳转官方歌曲页 | 不支持 | 官方开放平台需要 AppID 与授权，本工具不抓取网页媒体流 |
| 网易云音乐 | 跳转官方网页搜索 | 官方单曲外链播放器试听 | 不支持 | 需要用户粘贴歌曲链接或数字 ID；VIP/版权受限歌曲可能无法播放 |

商业平台的完整歌曲下载需要平台官方授权。项目不包含、也不会内置绕过授权或 DRM 的接口。API 凭证不会写入前端代码：Jamendo Client ID 仅保存在浏览器本地存储，SoundCloud 凭证通过启动前的环境变量提供。

### 可选的 API 凭证配置

```powershell
# Jamendo：在检索页勾选 Jamendo 后填写 Client ID，或设置环境变量后重启
$env:JAMENDO_CLIENT_ID = "你的 Client ID"

# SoundCloud：官方应用 OAuth Token（推荐）或 client_id，仅在作者允许下载时提供下载
$env:SOUNDCLOUD_ACCESS_TOKEN = "你的 OAuth Token"
# 或 $env:SOUNDCLOUD_CLIENT_ID = "你的 Client ID"
```

未配置凭证时，勾选对应音源仍会继续检索其他已选音源，并在结果页显示该来源的提示信息。

## 环境要求

- Python 3.10 或更高版本。
- 转换音频需要 FFmpeg。任选一种方式：
  - 安装系统 FFmpeg，并确保 `ffmpeg` 在 `PATH` 中；或
  - 安装 Python 包：`python -m pip install -r requirements.txt`；或
  - 设置环境变量 `FFMPEG_PATH` 指向可执行文件。

Windows 发布版 EXE 已内置 Python 与 FFmpeg，无需额外安装。

## HTML 交互工作台

在项目根目录执行：

```powershell
python -m pip install -r requirements.txt
python scripts/web_app.py
```

或使用统一入口：

```powershell
python scripts/app_entry.py
```

程序会启动仅限本机的服务并自动打开 `http://127.0.0.1:8765/`；如果端口被占用，会自动改用空闲端口并在终端打印实际地址。Windows 下采用独占绑定，旧版本或其它程序无法与当前实例共享同一端口；再次启动同版本程序时会直接打开已运行的工作台。

操作流程：

1. 在“01 检索与设置”的“检索音源”中单选或多选公开音源（默认勾选公开播客 RSS、Audius、Internet Archive、网盘资源、悦听音源），填写曲名、演唱者或公开专辑 ID；如使用 Jamendo，可展开填写 Client ID。在右侧“输出与保存”选择四档输出码率之一，确认保存目录（默认桌面 `SX`）。
2. 点击“搜索公开音频”后自动进入“02 播放与下载”，顶部仅显示结果数量，不展示上游来源地址或错误详情；若当前环境只能取得部分结果，也仅以“当前环境下已全部列举”概括。可点击结果上的“试听”，通过底部全宽播放条播放、暂停、拖动进度，确认版本后再决定是否下载；仅支持试听的来源会禁用下载按钮。试听时底部播放条会单行居中显示当前同步歌词，随进度自动切换；未收录同步歌词时会显示相应提示。
3. 勾选一个或多个结果，点击“连播所选”可连续播放多首，或点击“下载所选”批量下载；也可直接点击单条结果上的试听或下载按钮。也可以点顶部主题色胶囊按钮“返回检索”随时修改条件。
4. 在“下载队列”查看下载、转码和校验进度；完成后文件保存在所选目录，来源记录自动写入本地应用数据目录，不会在音乐文件夹内生成 `download_manifest.json` 或其他额外文件。
5. 切换到“QQ 音乐”或“网易云音乐”标签，可使用官方搜索、打开官方歌曲页，或加载网易云官方外链播放器；在“02 播放与下载”可查看官方入口说明。这些入口不提供完整音频下载。

关于码率：96 kbps 适合语音和长节目，128 kbps 适合日常收听，192 kbps 兼顾细节与体积，320 kbps 适合本地留存。重新编码无法恢复源文件已经丢失的细节，因此高码率只表示输出文件的码率更高，不代表音质必然提升。

可选参数：

```powershell
python scripts/web_app.py --port 9000
python scripts/web_app.py --no-browser
```

## Windows 单文件 EXE

发布目录中的 `PublicAudioDownloader.exe` 是自包含的 Windows x64 单文件程序，已内置 Python 运行时、网页资源与 FFmpeg，并带有绿色音乐符号应用图标。

### 双击使用（静默后台）

1. 双击 `PublicAudioDownloader.exe`。
2. 程序在后台启动本地 HTML 工作台，并自动在默认浏览器打开页面；不会弹出黑色控制台窗口。
3. 下载与转码均在本机完成，FFmpeg 转码和校验也在后台静默执行，不会闪出黑色窗口；关闭浏览器不会停止后台服务。
4. 再次双击会复用已经运行的服务并直接打开工作台，不会重复启动后台进程。
5. 需要彻底结束时，可在任务管理器中结束 `PublicAudioDownloader.exe`。

单文件程序首次启动时需要把内置组件解压到系统临时目录，启动速度会比普通程序稍慢。程序未进行商业代码签名，Windows 可能显示“未知发布者”；请核对文件来源后再运行。

### 命令行入口

带明确参数运行时会进入命令行模式，不会启动网页服务；窗口版 EXE 为静默 GUI 程序，如需稳定读取终端输出，建议使用 `python scripts/public_audio.py` 或 `python scripts/app_entry.py`（EXE 也接受相同参数）：

```powershell
python scripts/app_entry.py search "回娘家" --artist "胡兆海" --album 12743057
python scripts/app_entry.py download "回娘家" --album 12743057 --select 1 --output "$HOME\Desktop\SX"
python scripts/app_entry.py download "回娘家" --album 12743057 --select 1 --bitrate 192k --output "$HOME\Desktop\SX"
```

其他入口：

```powershell
python scripts/app_entry.py serve --port 8765
python scripts/app_entry.py interactive
python scripts/app_entry.py --help
```

`interactive` 保留旧版终端问答模式；自动化调用应使用 `search`、`download` 等明确参数，不要解析交互提示。

### 从源码重新构建

需要 Windows x64、Python 3.10+ 和 PowerShell：

```powershell
.\build.ps1
```

脚本会创建隔离的 `.build-venv` 构建环境，安装 PyInstaller 和转换依赖，把 `web/` 目录打入程序，并输出到项目上一级的 `release\PublicAudioDownloader.exe`。构建配置位于 `PublicAudioDownloader.spec`，其中 `console=False` 保证双击运行时不会出现控制台窗口。

## 命令行快速开始

```powershell
# 1. 搜索，只列出候选版本，不下载
python scripts/public_audio.py search "翠姐姐回娘家" --artist "胡兆海" --alias "回娘家" --album 12743057

# 2. 以 192 kbps 下载编号 1 到桌面 SX 文件夹
python scripts/public_audio.py download "翠姐姐回娘家" --alias "回娘家" --album 12743057 --select 1 --bitrate 192k --output "$HOME\Desktop\SX"
```

只使用公开播客目录搜索：

```powershell
python scripts/public_audio.py search "绍兴莲花落"
```

使用公开 RSS 地址：

```powershell
python scripts/public_audio.py search "何文秀" --feed "https://example.com/public-podcast.xml"
```

一次选择多个版本或分集：

```powershell
python scripts/public_audio.py download "闹稽山" --alias "智擒章如安" --album 71760137 --select 1-8 --bitrate 128k --output "$HOME\Desktop\SX"
```

## 搜索与版本核验

公开 RSS 通常提供节目标题、专辑、播客作者、简介、封面和音频地址，但不一定提供独立、结构化的“演唱者”字段。

- `--artist` 只是在标题、简介、专辑和播客作者等公开文本中做匹配，不能证明音频中的实际演唱者。
- 程序把 RSS 的 `itunes:author` 称为“播客作者/播主”，不会自动当成演唱者。
- 如果来源没有写明演唱者，结果和文件名应保留“演唱者未标注”等真实状态。
- 自动目录搜索可能找不到某些中文戏曲专辑。此时可填写公开专辑 ID、RSS 地址，或先在官方公开页面中查找。
- 不要把只提供在线播放页、需要登录或仅在 App 内播放的页面当作可下载源。

## 参数

```text
public_audio.py search   QUERY [选项]
public_audio.py download QUERY [选项] --select 编号 --output 目录
```

| 参数 | 说明 |
| --- | --- |
| `QUERY` | 必填，曲目、歌曲、戏剧或曲艺名称 |
| `--artist 文本` | 在公开元数据中过滤表演者关键词 |
| `--alias 文本` | 别名，可重复传入，例如《闹稽山》与《智擒章如安》 |
| `--album ID或URL` | 喜马拉雅公开 RSS 专辑 ID，或任意 RSS 地址，可重复传入 |
| `--feed URL` | 公开 RSS 地址，可重复传入 |
| `--select` | 下载编号：`1`、`1,3-5` 或 `all` |
| `--output` | 输出目录，会自动创建 |
| `--bitrate` | 输出 MP3 码率，默认 `128k`；推荐 `96k`、`128k`、`192k` 或 `320k` |
| `--overwrite` | 覆盖已存在的同名 MP3 |
| `--no-verify` | 跳过 FFmpeg 解码校验，不建议使用 |
| `--json` | `search` 时输出 JSON，供其他程序调用 |

为每个结果分配编号后，`download` 会重新执行相同的搜索逻辑，因此两次调用之间的源数据可能变化。自动化场景应检查返回的清单。

## 输出文件

```text
音乐目标目录/
├── 01_回娘家.mp3
└── 02_下一首.mp3

来源清单（不放在音乐目录内）：
Windows：%LOCALAPPDATA%\PublicAudioDownloader\manifests\<目录哈希>_<目录名>.json
Linux/macOS：~/.local/share/public-audio-downloader/manifests/
```

下载文件夹内只出现音频文件。MP3 文件名由结果编号和节目标题生成，已清理 Windows 不允许的字符；旧版本遗留在音乐目录中的 `download_manifest.json` 会在下次下载时自动合并到应用数据目录并移除。清单字段包括：

- `filename`、`output_dir`：生成的文件名和保存目录
- `title`、`podcast`、`podcast_author`：公开元数据
- `page_url`、`feed_url`：节目页和 RSS 地址
- `enclosure_url`、`resolved_audio_url`：RSS 原始地址和实际下载地址
- `source_content_type`、`source_bytes`、`output_bytes`：来源格式与大小
- `output_bitrate`：输出码率，例如 `192k`
- `downloaded_at`：UTC 下载时间

清单只用于来源记录，不授予任何再分发权。

## 已知限制

- 只使用公开 RSS 与公开播客目录，不保证覆盖所有音乐或戏曲。
- QQ 音乐、网易云音乐的官方开放接口需要平台授权凭证；本工具不提供绕过授权的完整歌曲下载。
- 网易云官方外链播放器可能因 VIP、版权或下架原因无法播放；QQ 音乐播放权限以官方页面为准。
- 部分公开音频地址会过期、限流或拒绝访问；CDN 返回 403 时不会绕过限制。
- 试听由本地服务临时转发公开音频，不在磁盘缓存；能否播放取决于来源地址和浏览器是否支持该音频格式。试听失败时仍可下载后用本地播放器查看。
- 长音频转换需要相应磁盘空间和时间。
- 自动筛选是文本匹配，不能验证录音内容、音质或演唱者身份。
- 《包公案》等题材可能存在不同作品；同题材不等于同一曲目。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试覆盖 RSS 解析、标题与别名匹配、编号选择、文件名清理、嵌套下载地址、HTML 服务配置、公开搜索接口、试听流式转发、码率校验、后台下载任务进度、在线同步歌词解析、来源清单隔离、七类音源适配、令牌加密向量以及端口独占与冲突自愈（共 49 项，无需联网）。

## 项目结构

```text
public-audio-downloader/
├── SKILL.md
├── README.md
├── LICENSE
├── pyproject.toml
├── requirements.txt
├── requirements-build.txt
├── PublicAudioDownloader.spec
├── build.ps1
├── .gitignore
├── .github/
│   └── workflows/
│       └── tests.yml
├── assets/
│   ├── app_icon.ico
│   └── app_icon.png
├── docs/
│   ├── 技术交底书.html
│   └── 特点说明.html
├── scripts/
│   ├── public_audio.py
│   ├── music_sources.py
│   ├── kuwo_crypto.py
│   ├── lyrics.py
│   ├── web_app.py
│   ├── app_entry.py
│   └── generate_icon.py
├── web/
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── guard.js
└── tests/
    ├── test_public_audio.py
    ├── test_lyrics.py
    ├── test_music_sources.py
    └── test_web_app.py
```

## 许可与合规

代码采用 MIT 许可证。音频作品的著作权属于原权利人；本工具不改变音频的许可状态。下载前请确认所在地区法律、来源网站条款和作品授权允许下载及使用。不要将下载的文件冒充为演唱者未标注之外的名家版本，也不要未经许可公开传播。

参见 [SKILL.md](SKILL.md) 了解 Agent 的执行流程。