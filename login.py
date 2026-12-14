#!/usr/bin/env python3
"""Open a local browser for Douyin QR login, then optionally sync to Docker."""
import asyncio
import os
import subprocess
import sys

from playwright.async_api import async_playwright

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(PROJECT_DIR, "data", "browser_profile")
DOUYIN_URL = "https://www.douyin.com/"


async def main():
    os.makedirs(PROFILE_DIR, exist_ok=True)
    print("[*] 启动浏览器，请在弹出的窗口中扫码登录...")

    pw = await async_playwright().start()
    context = await pw.chromium.launch_persistent_context(
        PROFILE_DIR,
        headless=False,
        viewport={"width": 1280, "height": 800},
        locale="zh-CN",
        args=["--disable-blink-features=AutomationControlled"],
    )
    await context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )

    page = context.pages[0] if context.pages else await context.new_page()
    # Douyin's heavy JS / bot-detection can stall "domcontentloaded" well past
    # 30s even though the page is already usable for scanning. Wait only for the
    # navigation to commit, and don't let a slow load abort the login flow — the
    # QR UI renders client-side and the cookie poll below gives it 5 minutes.
    try:
        await page.goto(DOUYIN_URL, wait_until="commit", timeout=60000)
    except Exception as e:
        print(f"[!] 页面加载较慢，继续等待登录: {e}")

    print("[*] 等待登录... (登录成功后自动关闭)")
    for _ in range(300):  # 5 min timeout
        # Read the cookie jar instead of document.cookie: sessionid is httpOnly
        # (invisible to document.cookie) and context.cookies() also survives the
        # page navigations that destroy the JS execution context mid-poll.
        try:
            cookies = await context.cookies()
        except Exception:
            await asyncio.sleep(1)
            continue
        if any(c.get("name") == "sessionid" for c in cookies):
            print("[+] 登录成功！")
            break
        await asyncio.sleep(1)
    else:
        print("[-] 登录超时")
        await context.close()
        await pw.stop()
        return

    await context.close()
    await pw.stop()

    # Try to sync to Docker if running via Docker + OrbStack/volume
    sync_to_docker()


def _find_docker_container(prefix=()):
    """Find a running douyin-chat-turbo container (with douyin-chat-* fallback)."""
    for pattern in ("name=douyin-chat-turbo", "name=douyin-chat-"):
        try:
            result = subprocess.run(
                [*prefix, "docker", "ps", "--filter", pattern, "--format", "{{.Names}}"],
                capture_output=True, text=True, timeout=5,
            )
            names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            if names:
                return names[0]
        except Exception:
            return None
    return None


def _find_compose_data_mount(container, prefix=()):
    """Inspect container to find where ./data is mounted on the host."""
    try:
        result = subprocess.run(
            [*prefix, "docker", "inspect", container,
             "--format", "{{range .Mounts}}{{if eq .Destination \"/app/data\"}}{{.Source}}{{end}}{{end}}"],
            capture_output=True, text=True, timeout=5,
        )
        return result.stdout.strip() or None
    except Exception:
        return None


def sync_to_docker():
    """Detect Docker environment and sync browser_profile."""
    container = _find_docker_container()
    if not container:
        # Try via OrbStack
        orb_container = _find_docker_container(prefix=("orb", "run"))
        if not orb_container:
            print("[*] 未检测到 Docker 容器，登录态已保存到 data/browser_profile/")
            return
        _sync_via_orbstack(orb_container)
        return

    # Local Docker mode: find mount path
    mount_path = _find_compose_data_mount(container)
    if mount_path:
        target = os.path.join(mount_path, "browser_profile")
        if os.path.abspath(target) != os.path.abspath(PROFILE_DIR):
            print(f"[*] 同步到 Docker volume: {target}")
            subprocess.run(["rm", "-rf", target])
            subprocess.run(["cp", "-a", PROFILE_DIR, target])
            subprocess.run(["docker", "restart", container])
            print("[+] 同步完成，容器已重启")
        else:
            print("[+] Docker volume 直接挂载项目 data/，无需同步")
    else:
        print("[*] 无法检测 Docker volume 挂载路径，请手动同步 data/browser_profile/")


def _sync_via_orbstack(container):
    """Sync profile via OrbStack (macOS host → Linux VM)."""
    print(f"[*] 检测到 OrbStack 环境 ({container})，正在同步...")
    try:
        mount_path = _find_compose_data_mount(container, prefix=("orb", "run"))
        if not mount_path:
            print("[-] 无法检测 Docker data 挂载路径")
            return

        target = f"{mount_path}/browser_profile"
        # macOS path accessible from OrbStack Linux via /mnt/mac
        subprocess.run(["orb", "run", "sudo", "rm", "-rf", target], capture_output=True)
        subprocess.run(
            ["orb", "run", "sudo", "cp", "-a", f"/mnt/mac{PROFILE_DIR}", target],
            check=True,
        )
        # Fix ownership to match container expectations
        subprocess.run(
            ["orb", "run", "sudo", "chown", "-R", "1000:1000", target],
            capture_output=True,
        )
        subprocess.run(["orb", "run", "docker", "restart", container], check=True)
        print("[+] 同步完成，容器已重启")
    except subprocess.CalledProcessError as e:
        print(f"[-] 同步失败: {e}")
        print("[*] 请手动复制 data/browser_profile/ 到 Docker volume")


if __name__ == "__main__":
    asyncio.run(main())
