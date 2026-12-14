# Douyin Chat Turbo

高速抖音私信本地采集引擎与极简双端 Web 浏览器。基于纯 Python 多连接 Protobuf 协议直连采集，支持本地 SQLite 归档、加密媒体解密回填、ChatLab 格式导出与自动化定时同步。

**快速导航**：[一键下载](#一键下载windows--macos) · [核心亮点](#核心亮点) · [界面与功能](#界面与功能) · [环境要求](#环境要求) · [部署指南](#部署指南) · [使用说明](#使用说明) · [CLI 与环境变量](#cli-与环境变量) · [隐私与安全](#隐私与安全)

---

## 一键下载（Windows / macOS）

两个发布包均已**内置预编译前端（`frontend/dist`），无需安装 Node.js**，只需本机有 Python 3.10+ 即可解压双击启动：

| 平台 | 直接下载链接（v3.0.0） | 启动方式 | 适用系统 |
|------|------------------------|----------|----------|
| **Windows 版** | [douyin-chat-turbo-v3.0.0-windows.zip](https://github.com/1992686510qq-hash/douyin-chat-turbo/releases/download/v3.0.0/douyin-chat-turbo-v3.0.0-windows.zip) | 解压后双击 `start.bat`（扫码可双击 `login.bat`） | Windows 10 / 11 (x64) |
| **macOS 版** | [douyin-chat-turbo-v3.0.0-macos.zip](https://github.com/1992686510qq-hash/douyin-chat-turbo/releases/download/v3.0.0/douyin-chat-turbo-v3.0.0-macos.zip) | 解压后双击 `start.command`（扫码可双击 `login.command`） | macOS 12+（Apple Silicon M 系列 & Intel 通用） |

> - 全部版本与校验文件（`SHA256SUMS.txt`）见 [GitHub Releases](https://github.com/1992686510qq-hash/douyin-chat-turbo/releases/tag/v3.0.0)。
> - macOS 首次双击若提示“无法验证开发者”，请右键点击 `start.command` →「打开」→「仍要打开」（或在解压目录执行一次 `xattr -dr com.apple.quarantine . && chmod +x *.command *.sh`）。
> - 跨机迁移记录：将原机器的 `data/chat.db` 与 `data/media/` 拷贝到新机器同目录即可直接浏览；`data/browser_profile/` 绑定本机加密，不要跨机拷贝，在新机器重新登录即可。

---

## 核心亮点

### 纯 Python 多连接 Protobuf 采集引擎（V3）

核心引擎 [extractor/web_scraper.py](extractor/web_scraper.py) 精简至 **246 行**，采集期**零浏览器开销**（Playwright 仅在首次登录或凭证过期时按需启动，常规采集全部经 `aiohttp` 并发连接池直连 IM 二进制接口）：

| 场景 | 实现机制 | 实测耗时 / 吞吐 |
|------|----------|----------------|
| 全账号增量同步 | `cmd=2048` 单包游标增量拉取，无更新不扫历史 | **~0.22s** |
| 会话目录发现 | `cmd=2043` 多时间窗并发切分 + 陌生人会话 `cmd=1001` | **~1.3s** |
| 单一大长聊冷拉 | 游标等差切片并发拉取（`cmd=301`）+ 尾延迟 Hedged Request | **7,741 条 ~1.0s** |
| 全账号冷拉基准 | UPB C 扩展 Protobuf 直解 + `orjson` + 后台线程 SQLite 批量事务落盘 | **422 会话 / 10.8 万消息 ~5.5–6.2s**（**~18,000–20,000 msg/s**） |
| 控制面板登录探测 | 基于 Cookie 文件 `mtime` 校验的本地缓存快路径 | **<2ms** |

---

## 界面与功能

### 瑞士编辑部极简双端界面

聊天浏览器（`/`）与 Web 控制面板（`/panel`）采用统一的极简排版与 1px 细线栅格系统，桌面端与移动端自适应，内置 **4 套护眼主题**并通过 `localStorage.dct_theme` 跨端自动同步：

- **建筑白**（`light`，默认）
- **炭墨深色**（`dark`）
- **静谧海**（`slate`）
- **暖羊皮**（`parchment`）

### 完整能力矩阵

- **消息浏览与检索**：服务端单调序号精确排序、无限滚动加载、全文搜索与命中定位、引用/回复消息点击跳转原消息。
- **全类型消息支持**：文本、表情包、图片、语音、原生视频、分享视频/商品/直播与系统提示消息。
- **媒体解密与本地持久化**：
  - 语音消息自动本地化播放，不受 CDN 过期影响。
  - 图片支持「自动下载原图」与「一键回填历史图片」，内置 **AES-GCM 解密 + HEIC 自动转 JPEG**。
  - 原生视频支持 **CENC（AES-CTR）解密回填**与 `ffmpeg` `faststart` 无损重封装直播。
- **ChatLab 标准导出**：支持一键导出为 [ChatLab](https://github.com/hellodigua/ChatLab) 格式（JSON / JSONL），可用于离线归档或 AI 对话分析。
- **运维与通知**：内置 Web 控制面板管理采集、会话筛选、cron 定时同步、访问密码保护，以及 [Server酱](https://sct.ftqq.com) 采集失败微信推送。

---

## 环境要求

| 依赖 | 版本要求 | 说明 |
|------|----------|------|
| Python | `>= 3.10`（推荐 `3.12+`） | 后端服务与 Protobuf 采集引擎 |
| Node.js | `>= 20.19` 或 `>= 22.12` | 构建 Vue 3 前端（Vite 7 要求） |
| FFmpeg | 可选 | 原生视频解密后的 MP4 `faststart` 重封装（Docker 镜像已内置） |
| Docker | `>= 20.10`（可选） | Docker 部署自动处理全部运行时依赖 |

> **Docker 用户**：无需在本机安装 Python、Node.js 或 FFmpeg，直接跳至 [方式二：Docker 一键部署](#方式二docker-一键部署)。

---

## 部署指南

### 方式一：本地运行（Windows / macOS / Linux）

#### 1. 克隆仓库并安装 Python 依赖

```bash
git clone https://github.com/1992686510qq-hash/douyin-chat-turbo.git
cd douyin-chat-turbo

# 创建虚拟环境
python3 -m venv venv
```

激活虚拟环境：

```bash
# macOS / Linux
source venv/bin/activate
```

```powershell
# Windows PowerShell
.\venv\Scripts\Activate.ps1
```

安装依赖与登录用 Chromium：

```bash
pip install -r requirements.txt
playwright install chromium
```

#### 2. 构建前端

```bash
cd frontend
npm ci
npm run build
cd ..
```

<details>
<summary>Node.js 版本低于要求？</summary>

Vite 7 需要 Node.js `20.19+` 或 `22.12+`。

- **macOS / Linux**：使用 [nvm](https://github.com/nvm-sh/nvm) 执行 `nvm install 22 && nvm use 22`。
- **Windows**：使用 [nvm-windows](https://github.com/coreybutler/nvm-windows) 或直接从 [Node.js 官网](https://nodejs.org/) 安装 LTS 版本。
</details>

#### 3. 启动服务

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

启动后在浏览器访问：

- 聊天浏览器：`http://127.0.0.1:8000`
- Web 控制面板：`http://127.0.0.1:8000/panel`

---

### 方式二：Docker 一键部署

```bash
git clone https://github.com/1992686510qq-hash/douyin-chat-turbo.git
cd douyin-chat-turbo
docker compose up -d --build
```

默认配置将宿主机 `8000` 端口映射到容器，并将数据库、媒体文件与浏览器登录态持久化到 `./data` 目录。

- 仅允许本机访问时，可将 `docker-compose.yml` 中的端口改为 `"127.0.0.1:8000:8000"`。
- 若需接入已有反向代理网络（如 Nginx / Caddy / NPM），可移除 `ports` 并在 `docker-compose.yml` 中配置对应的外部 `networks`。

---

## 使用说明

### 1. 登录抖音

首次采集前需完成登录（登录态保存在 `data/browser_profile/`，本地与 Docker 通过 `./data` 卷共享），支持三种方式：

- **方式 A：本地浏览器扫码（推荐）**
  ```bash
  python login.py
  ```
  在弹出的 Chromium 窗口中扫码登录，成功后窗口自动关闭并保存持久登录态。
- **方式 B：控制面板导入 Cookie**
  1. 在任意浏览器登录 `https://www.douyin.com`。
  2. 打开开发者工具（`F12`）→ **Application** → **Cookies** → `https://www.douyin.com`，复制全部 Cookie（支持 DevTools JSON 数组或 `key=value; ...` 字符串格式）。
  3. 访问 `/panel` → **导入 Cookie** 粘贴保存。
- **方式 C：控制面板远程扫码**
  打开 `/panel` 点击 **扫码登录**，在网页内远程交互扫码（适合无桌面环境的服务器/Docker）。

### 2. 采集聊天记录

可直接在控制面板 `/panel` 一键点击采集，也可通过命令行执行：

```bash
# 全量冷拉所有会话
python extract.py

# 秒级增量更新（cmd=2048，仅拉取新消息）
python extract.py --incremental

# 仅采集指定会话（支持逗号分隔多个名称）
python extract.py --filter "会话名称A,会话名称B"

# 增量采集并同步下载/解密原图与表情
python extract.py --incremental --download-images

# 仅刷新会话列表缓存（写入 data/conversations_list.json）
python extract.py --list-conversations
```

### 3. 导出为 ChatLab 格式

无需启动浏览器，直接从本地 SQLite 导出（亦可在 `/panel` 页面一键导出下载）：

```bash
# 导出为 JSONL（默认）
python export.py --filter "会话名称"

# 导出为 JSON
python export.py --filter "会话名称" --format json

# 自定义输出路径
python export.py --filter "会话名称" --output data/export.jsonl
```

### 4. 控制面板与失败通知（Server酱）

访问 `http://127.0.0.1:8000/panel` 可完成全流程可视化管理：

- **状态概览**：实时统计会话数、消息数、用户数与登录态（`<2ms` 缓存探测）。
- **采集控制与定时任务**：增量/全量切换、多会话筛选、实时日志、5 段 cron 定时调度。
- **媒体本地化**：开关自动下载图片、一键回填历史加密图片（AES-GCM + HEIC→JPEG）与原生视频（CENC 解密）。
- **访问保护与失败通知**：支持为 `/` 与 `/panel` 设置访问密码；在「通知」模块填入 [Server酱](https://sct.ftqq.com) SendKey 并测试后，采集或定时任务异常时将自动附带失败时间与日志摘要推送至微信。

---

## CLI 与环境变量

### 环境变量

| 变量名 | 默认值 | 适用范围 | 说明 |
|--------|--------|----------|------|
| `CONCURRENCY` | `240` | 采集引擎 | `aiohttp` 并发请求上限，有效范围 `1`–`256`；网络波动时可适当调低（如 `80`–`120`） |
| `HEADLESS` | `false`（Docker 为 `true`） | 采集引擎 | 登录/续期时 Playwright 是否使用无头模式（无图形界面环境须设为 `true`） |
| `MODE` | `all` | Docker | `web`（仅 Web 服务）/ `scraper`（单次采集后退出）/ `all`（Web + 可选定时采集） |
| `SCRAPER_INCREMENTAL` | `true` | Docker / `scheduler.py` | 定时或自动采集是否启用增量模式 |
| `SCRAPER_FILTER` | 空 | Docker / `scheduler.py` | 限定采集的会话名称（逗号分隔，留空表示全部会话） |
| `SCRAPER_SCHEDULE` | 空 | Docker / `scheduler.py` | 5 段 cron 表达式（如 `0 */6 * * *`），留空则不启用定时任务 |

### 项目目录概览

```text
douyin-chat-turbo/
├── extractor/               # 核心引擎：Protobuf 采集器、SQLite 模型、CENC/AES 解密、ChatLab 导出
│   ├── web_scraper.py       # 246 行纯 Python 多连接 Protobuf V3 引擎
│   ├── video_downloader.py  # 原生视频 CENC 解密与 faststart 重封装回填
│   ├── cenc.py              # MP4 CENC (AES-CTR) 解密实现
│   ├── exporter.py          # ChatLab JSON / JSONL 导出器
│   └── models.py            # SQLite 表结构初始化与读写工具
├── backend/                 # FastAPI 后端：消息查询 API + /panel 控制面板
├── frontend/                # Vue 3 + Vite 7 聊天浏览器前端
├── extract.py               # CLI 采集入口
├── export.py                # CLI 导出入口
├── login.py                 # 本地扫码登录辅助脚本
├── scheduler.py             # APScheduler cron 定时采集入口
├── Dockerfile               # 多阶段镜像构建（Node 22 + Python 3.12 + Chromium + FFmpeg）
└── docker-compose.yml       # Docker Compose 一键编排
```

---

## 隐私与安全

- **100% 本地运行，无数据回传**：所有聊天记录数据库（`data/chat.db`）、浏览器会话与缓存（`data/browser_profile/`）及本地媒体文件（`data/media/`）均仅保留在用户本机目录，除抖音官方接口外不向任何第三方服务上传数据（仅在用户主动配置 Server酱 SendKey 时，于采集失败时发送告警摘要）。
- **合规使用**：本工具仅限用于备份与检索**本人账号**的聊天记录，请勿用于任何侵犯他人隐私或违反平台条款的用途。
- **接口与媒体有效期提示**：抖音 Web/IM 接口可能随平台调整而变化；远端媒体 CDN 链接存在签名有效期，重要图片与视频建议通过控制面板开启本地下载与历史回填以防失效。

---

## License

[MIT](LICENSE)
