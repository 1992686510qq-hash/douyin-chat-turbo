Douyin Chat Turbo - macOS 快速使用说明（Apple Silicon & Intel 通用）
===================================================================

本压缩包已内置预编译好的前端界面（frontend/dist），无需安装 Node.js。

环境要求：
- macOS 12+（原生支持 M1/M2/M3/M4 与 Intel 芯片）
- Python 3.10 或更高版本（可用 brew install python 或官网安装包）
- 可选：如需视频回填 faststart 优化，可运行 brew install ffmpeg

使用步骤：
1. 双击解压本 zip 到任意目录。
2. 首次打开若 macOS 提示“无法验证开发者”，请右键点击 start.command →「打开」→「仍要打开」
   （或在终端执行一次：xattr -dr com.apple.quarantine . && chmod +x *.command *.sh）。
3. 双击运行 start.command：
   - 首次运行会自动创建 venv、安装 Python 依赖与 Chromium，完成后自动打开 http://127.0.0.1:8000。
   - 以后每次启动约 1 秒即开。
4. 首次使用可在控制面板 http://127.0.0.1:8000/panel 中导入 Cookie，或双击 login.command 扫码登录。
5. 需要停止后台服务时，双击 stop.command。

跨机迁移提示：
- 若要迁移 Windows 上已导出的聊天记录，只需拷贝 data/chat.db 与 data/media/ 到本目录的 data/ 下即可；
- 请勿直接拷贝 data/browser_profile/，在 Mac 上重新登录一次即可。
