Douyin Chat Turbo - Windows 快速使用说明
=========================================

本压缩包已内置预编译好的前端界面（frontend/dist），无需安装 Node.js。

环境要求：
- Windows 10 / 11 (64 位)
- Python 3.10 或更高版本（安装时请勾选 "Add Python to PATH"）
  下载地址：https://www.python.org/downloads/

使用步骤：
1. 将本压缩包解压到任意英文或中文目录（建议不要留在临时目录中）。
2. 双击运行 start.bat：
   - 首次运行会自动创建 venv、安装 Python 依赖与 Chromium，完成后自动打开浏览器。
   - 以后每次启动约 1 秒即开。
3. 首次使用请在控制面板 http://127.0.0.1:8000/panel 中导入 Cookie，或双击 login.bat 扫码登录。
4. 在控制面板点击「全量采集」或「增量采集」，返回 http://127.0.0.1:8000 即可浏览与搜索全部聊天记录。
5. 需要关闭后台服务时，在窗口按 Ctrl+C 或双击 stop.bat。

所有聊天记录与媒体文件均 100% 保存在本目录的 data/ 文件夹下，不会上传至任何第三方服务器。
