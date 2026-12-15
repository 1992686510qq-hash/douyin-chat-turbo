"""Control panel for managing scraper, viewer, and export."""
import asyncio
import json
import os
import sys
import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from pydantic import BaseModel

from backend import database

control_router = APIRouter(prefix="/panel")

# ── Persistent config (saved to data/panel_config.json) ──
_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "panel_config.json")


def _load_config():
    if os.path.exists(_CONFIG_PATH):
        try:
            with open(_CONFIG_PATH, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            # Don't let a corrupted config file block service startup —
            # fall back to defaults and let the next save overwrite it.
            print(f"[!] panel_config.json 损坏 ({e})，使用默认配置")
            return {"custom_filters": [], "schedule": ""}
    return {"custom_filters": [], "schedule": ""}


def _save_config(cfg):
    os.makedirs(os.path.dirname(_CONFIG_PATH), exist_ok=True)
    # Atomic write: serialize to tmp file then rename, so a crash mid-write
    # (e.g. UnicodeEncodeError on Windows gbk) can't leave a half-written file.
    tmp_path = _CONFIG_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    os.replace(tmp_path, _CONFIG_PATH)


# ── Scrape job state ──
_scrape_state = {
    "status": "idle",  # idle | running | completed | failed
    "started_at": None,
    "finished_at": None,
    "message": "",
    "process": None,
}

# ── Export state ──
_export_state = {
    "status": "idle",
    "file_path": None,
    "message": "",
}

# ── Scheduler state ──
_scheduler_state = {
    "enabled": False,
    "schedule": "",
    "task": None,
    "next_run": None,
}

# ── Conversation discovery (refresh conv list) state ──
_discover_state = {
    "status": "idle",  # idle | running | completed | failed
    "message": "",
    "process": None,
    "started_at": None,
    "finished_at": None,
}

# ── Media backfill state ──
_backfill_state = {
    "status": "idle",  # idle | running | completed | failed
    "total": 0,
    "done": 0,
    "ok": 0,
    "failed": 0,
    "message": "",
    "started_at": None,
    "finished_at": None,
}

_video_backfill_state = {
    "status": "idle",
    "total": 0,
    "done": 0,
    "ok": 0,
    "failed": 0,
    "skipped": 0,
    "message": "",
    "started_at": None,
    "finished_at": None,
}

LOG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "scrape.log")
DISCOVER_LOG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "discover.log")
CONV_LIST_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "conversations_list.json")


async def restore_schedule_on_startup():
    """从 panel_config.json 恢复定时任务（容器重启后自动恢复）。"""
    cfg = _load_config()
    cron = cfg.get("schedule", "").strip()
    if not cron:
        return
    parsed = _parse_cron(cron)
    if not parsed:
        print(f"[scheduler] 配置中的 cron 表达式无效: {cron}", flush=True)
        return
    next_run = _next_cron_run(parsed)
    _scheduler_state["enabled"] = True
    _scheduler_state["schedule"] = cron
    _scheduler_state["next_run"] = next_run
    _scheduler_state["task"] = asyncio.create_task(
        _cron_loop(parsed, incremental=True)
    )
    from datetime import datetime
    next_str = datetime.fromtimestamp(next_run).strftime("%Y-%m-%d %H:%M:%S")
    print(f"[scheduler] 已恢复定时任务: {cron}, 下次执行: {next_str}", flush=True)


class ScrapeRequest(BaseModel):
    incremental: bool = True
    filter: str = ""
    conversations: list[str] | None = None  # selected nicknames; overrides filter


class ExportRequest(BaseModel):
    format: str = "jsonl"
    filter: str = ""
    conversations: list[str] | None = None  # selected nicknames; overrides filter


class ScheduleRequest(BaseModel):
    enabled: bool
    cron: str = ""  # cron expression: "0 0 * * *" or shorthand
    incremental: bool = True
    conversations: list[str] | None = None  # selected nicknames for scheduled scrape


class CustomFilterAction(BaseModel):
    action: str  # "add" | "remove"
    value: str


class CookieImportRequest(BaseModel):
    cookies: str  # JSON array from DevTools or "key=value; key=value" string


class PasswordRequest(BaseModel):
    password: str = ""  # empty = remove password


class SelectedUpdate(BaseModel):
    section: str  # "scraper" | "export" | "schedule"
    conversations: list[str]


@control_router.post("/api/password")
async def set_password(req: PasswordRequest):
    import hashlib
    cfg = _load_config()
    if req.password:
        cfg["password_hash"] = hashlib.sha256(req.password.encode()).hexdigest()
        _save_config(cfg)
        return {"status": "ok", "message": "密码已设置"}
    else:
        cfg.pop("password_hash", None)
        _save_config(cfg)
        return {"status": "ok", "message": "密码已清除"}


@control_router.get("/api/password/status")
async def password_status():
    cfg = _load_config()
    return {"has_password": bool(cfg.get("password_hash"))}


# ── Notifications (Server酱 / sct.ftqq.com) ──

class NotifyKeyRequest(BaseModel):
    sendkey: str = ""  # empty = remove


def _send_serverchan_sync(sendkey: str, title: str, desp: str) -> tuple[bool, str]:
    """Blocking POST to Server酱. Returns (ok, message)."""
    import urllib.request
    import urllib.parse

    url = f"https://sctapi.ftqq.com/{sendkey}.send"
    data = urllib.parse.urlencode({"title": title, "desp": desp}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(body)
                # Server酱 turbo returns {"code":0,...}; legacy returns {"errno":0,...}
                code = payload.get("code", payload.get("errno", -1))
                if code == 0:
                    return True, "已发送"
                return False, f"Server酱返回错误: {payload.get('message') or body[:200]}"
            except json.JSONDecodeError:
                return False, f"Server酱响应非 JSON: {body[:200]}"
    except Exception as e:
        return False, f"请求失败: {e}"


def _build_failure_desp(reason: str, log_path: str | None = None, tail: int = 20) -> str:
    """Markdown body for failure notifications: timestamp, reason, last N log lines."""
    import datetime
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    parts = [
        f"**失败时间**: {ts}",
        f"**原因**: {reason or '未知错误'}",
    ]
    if log_path and os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            log_excerpt = "".join(lines[-tail:]).rstrip()
            if log_excerpt:
                parts.append("**日志末尾**:\n```\n" + log_excerpt + "\n```")
        except Exception:
            pass
    return "\n\n".join(parts)


async def _notify_on_failure(title: str, desp: str) -> None:
    """Fire-and-forget notification. Reads sendkey from config; silently no-ops if not set."""
    cfg = _load_config()
    sendkey = (cfg.get("notify_serverchan_key") or "").strip()
    if not sendkey:
        return
    try:
        ok, msg = await asyncio.to_thread(_send_serverchan_sync, sendkey, title, desp)
        if not ok:
            print(f"[!] 通知发送失败: {msg}")
    except Exception as e:
        print(f"[!] 通知发送异常: {e}")


@control_router.post("/api/notify/serverchan")
async def set_notify_key(req: NotifyKeyRequest):
    cfg = _load_config()
    key = req.sendkey.strip()
    if key:
        cfg["notify_serverchan_key"] = key
        _save_config(cfg)
        return {"status": "ok", "message": "SendKey 已保存"}
    cfg.pop("notify_serverchan_key", None)
    _save_config(cfg)
    return {"status": "ok", "message": "SendKey 已清除"}


@control_router.get("/api/notify/serverchan/status")
async def notify_status():
    cfg = _load_config()
    return {"has_key": bool(cfg.get("notify_serverchan_key"))}


@control_router.post("/api/notify/test")
async def notify_test():
    cfg = _load_config()
    sendkey = (cfg.get("notify_serverchan_key") or "").strip()
    if not sendkey:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "未配置 SendKey"},
        )
    ok, msg = await asyncio.to_thread(
        _send_serverchan_sync, sendkey,
        "抖音聊天导出 · 测试通知",
        "如果你收到这条消息，说明 Server酱 配置正常。",
    )
    return {"status": "ok" if ok else "error", "message": msg}


# ── Media download toggle + backfill ──

class DownloadImagesToggle(BaseModel):
    enabled: bool


@control_router.get("/api/config/download-images")
async def get_download_images():
    return {"enabled": bool(_load_config().get("download_images"))}


@control_router.post("/api/config/download-images")
async def set_download_images(req: DownloadImagesToggle):
    cfg = _load_config()
    cfg["download_images"] = bool(req.enabled)
    _save_config(cfg)
    return {"status": "ok", "enabled": cfg["download_images"]}


@control_router.get("/api/media/backfill/status")
async def backfill_status():
    return {
        "status": _backfill_state["status"],
        "total": _backfill_state["total"],
        "done": _backfill_state["done"],
        "ok": _backfill_state["ok"],
        "failed": _backfill_state["failed"],
        "message": _backfill_state["message"],
        "started_at": _backfill_state["started_at"],
        "finished_at": _backfill_state["finished_at"],
    }


@control_router.post("/api/media/backfill")
async def backfill_start():
    if _backfill_state["status"] == "running":
        return JSONResponse({"error": "Backfill already running"}, status_code=409)
    asyncio.create_task(_run_backfill())
    return {"status": "started"}


async def _run_backfill():
    """Download all historical image/emoji media that has a URL but no local file.

    - 表情 (msg_type=2): 直接下载 media_url
    - 图片 (msg_type=3): 从 raw_data 取 origin_url + skey，AES-GCM 解密后保存
    """
    from extractor.web_scraper import _save_emoji, _save_image
    from backend.database import get_db

    _backfill_state.update({
        "status": "running", "total": 0, "done": 0, "ok": 0, "failed": 0,
        "message": "扫描数据库...", "started_at": time.time(), "finished_at": None,
    })
    try:
        media_root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "media")
        img_dir = os.path.join(media_root, "images")
        emoji_dir = os.path.join(media_root, "emoji")
        os.makedirs(img_dir, exist_ok=True)
        os.makedirs(emoji_dir, exist_ok=True)

        conn = get_db()
        rows = conn.execute(
            "SELECT msg_id, msg_type, media_url, raw_data FROM messages "
            "WHERE msg_type IN (2, 3) "
            "AND (media_local_path IS NULL OR media_local_path = '')"
        ).fetchall()
        _backfill_state["total"] = len(rows)
        _backfill_state["message"] = f"待下载 {len(rows)} 条"

        loop = asyncio.get_event_loop()
        for msg_id, msg_type, url, raw in rows:
            rel = None
            try:
                if msg_type == 2:
                    if url:
                        rel = await loop.run_in_executor(None, _save_emoji, url, emoji_dir)
                elif msg_type == 3:
                    try:
                        data = json.loads(raw) if raw else {}
                        cj = json.loads(data.get("content_json") or "{}")
                    except Exception:
                        cj = {}
                    ru = cj.get("resource_url") or {}
                    skey = ru.get("skey")
                    origin = (ru.get("origin_url_list") or [None])[0]
                    if skey and origin:
                        rel = await loop.run_in_executor(
                            None, _save_image, origin, skey, str(msg_id), img_dir,
                        )
                if rel:
                    conn.execute(
                        "UPDATE messages SET media_local_path = ? WHERE msg_id = ?",
                        (rel, msg_id),
                    )
                    conn.commit()
                    _backfill_state["ok"] += 1
                else:
                    _backfill_state["failed"] += 1
            except Exception:
                _backfill_state["failed"] += 1
            _backfill_state["done"] += 1
        conn.close()

        _backfill_state["status"] = "completed"
        _backfill_state["message"] = f"完成: 成功 {_backfill_state['ok']}，失败 {_backfill_state['failed']}"
    except Exception as e:
        _backfill_state["status"] = "failed"
        _backfill_state["message"] = f"错误: {e}"
    finally:
        _backfill_state["finished_at"] = time.time()


# ── 视频回填：调 batch_play_info 解析签名 URL 后落地 mp4 ──

@control_router.get("/api/media/videos/status")
async def video_backfill_status():
    return {
        "status": _video_backfill_state["status"],
        "total": _video_backfill_state["total"],
        "done": _video_backfill_state["done"],
        "ok": _video_backfill_state["ok"],
        "failed": _video_backfill_state["failed"],
        "skipped": _video_backfill_state["skipped"],
        "message": _video_backfill_state["message"],
        "started_at": _video_backfill_state["started_at"],
        "finished_at": _video_backfill_state["finished_at"],
    }


@control_router.get("/api/media/videos/pending")
async def video_backfill_pending():
    # Reuse the same Python filter as the backfill itself so the count matches
    # what will actually be processed (excludes text replies that quote a video).
    from extractor.video_downloader import pending_videos
    from backend.database import get_db
    conn = get_db()
    rows = pending_videos(conn)
    conn.close()
    return {"pending": len(rows)}


@control_router.post("/api/media/videos/backfill")
async def video_backfill_start():
    if _video_backfill_state["status"] == "running":
        return JSONResponse({"error": "video backfill already running"}, status_code=409)
    asyncio.create_task(_run_video_backfill())
    return {"status": "started"}


async def _run_video_backfill():
    from extractor.video_downloader import backfill as run_backfill
    _video_backfill_state.update({
        "status": "running", "total": 0, "done": 0, "ok": 0, "failed": 0,
        "skipped": 0, "message": "启动浏览器解析视频 URL...",
        "started_at": time.time(), "finished_at": None,
    })

    def _cb(p):
        _video_backfill_state["total"] = p.get("total", _video_backfill_state["total"])
        _video_backfill_state["ok"] = p.get("ok", 0)
        _video_backfill_state["failed"] = p.get("fail", 0)
        _video_backfill_state["skipped"] = p.get("skipped", 0)
        _video_backfill_state["done"] = (
            _video_backfill_state["ok"] + _video_backfill_state["failed"] + _video_backfill_state["skipped"]
        )
        cur = p.get("current", "")
        _video_backfill_state["message"] = (
            f"已下载 {_video_backfill_state['ok']}，失败 {_video_backfill_state['failed']}，"
            f"跳过 {_video_backfill_state['skipped']} / {_video_backfill_state['total']}（{cur[-12:] if cur else ''}）"
        )

    try:
        result = await run_backfill(progress_cb=_cb)
        _video_backfill_state["status"] = "completed"
        _video_backfill_state["message"] = (
            f"完成：成功 {result['ok']}，失败 {result['fail']}，跳过 {result['skipped']} / {result['total']}"
        )
    except Exception as e:
        _video_backfill_state["status"] = "failed"
        _video_backfill_state["message"] = f"错误: {e}"
    finally:
        _video_backfill_state["finished_at"] = time.time()


@control_router.get("", response_class=HTMLResponse)
@control_router.get("/", response_class=HTMLResponse)
async def panel_page():
    return PANEL_HTML


@control_router.get("/api/status")
async def panel_status():
    stats = database.get_stats()
    from backend.database import get_db
    conn = get_db()
    row = conn.execute("SELECT MAX(last_message_time) FROM conversations").fetchone()
    last_time = row[0] if row and row[0] else 0
    convs = conn.execute("SELECT name FROM conversations ORDER BY last_message_time DESC").fetchall()
    conn.close()

    cfg = _load_config()

    return {
        "conversations": stats["conversations"],
        "messages": stats["messages"],
        "users": stats["users"],
        "last_message_time": last_time,
        "conversation_names": [c[0] for c in convs if c[0]],
        "custom_filters": cfg.get("custom_filters", []),
        "scrape": {
            "status": _scrape_state["status"],
            "started_at": _scrape_state["started_at"],
            "finished_at": _scrape_state["finished_at"],
            "message": _scrape_state["message"],
        },
        "export": {
            "status": _export_state["status"],
            "file_path": _export_state["file_path"],
            "message": _export_state["message"],
        },
        "scheduler": {
            "enabled": _scheduler_state["enabled"],
            "schedule": _scheduler_state["schedule"],
            "next_run": _scheduler_state["next_run"],
        },
    }


@control_router.post("/api/scrape")
async def start_scrape(req: ScrapeRequest):
    if _scrape_state["status"] == "running":
        return JSONResponse({"error": "Scrape already running"}, status_code=409)

    probe = await _probe_login_state()
    if not probe["has_cookies"]:
        return JSONResponse(
            {"error": "未检测到登录态，请先扫码登录或导入 Cookie"},
            status_code=400,
        )

    # Selected conversations (checkbox list) take precedence over free-text filter
    effective_filter = ",".join(req.conversations) if req.conversations else req.filter

    cmd = [sys.executable, "-u", "extract.py"]
    if req.incremental:
        cmd.append("--incremental")
    if effective_filter:
        cmd.extend(["--filter", effective_filter])
    if _load_config().get("download_images"):
        cmd.append("--download-images")

    _scrape_state["status"] = "running"
    _scrape_state["started_at"] = time.time()
    _scrape_state["finished_at"] = None
    _scrape_state["message"] = f"{'增量' if req.incremental else '全量'}采集"
    if req.conversations:
        _scrape_state["message"] += f" ({len(req.conversations)} 个会话)"
    elif req.filter:
        _scrape_state["message"] += f" (过滤: {req.filter})"

    # Persist selection so it's remembered next time
    if req.conversations is not None:
        cfg = _load_config()
        cfg["scraper_selected"] = list(req.conversations)
        _save_config(cfg)

    asyncio.create_task(_run_scrape(cmd))
    return {"status": "started", "message": _scrape_state["message"]}


async def _run_scrape(cmd):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "w") as log_file:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=log_file,
                stderr=asyncio.subprocess.STDOUT,
                cwd=os.path.dirname(os.path.dirname(__file__)),
            )
            _scrape_state["process"] = proc
            await proc.wait()

        if proc.returncode == 0:
            _scrape_state["status"] = "completed"
            _scrape_state["message"] = "采集完成"
        else:
            _scrape_state["status"] = "failed"
            _scrape_state["message"] = f"采集失败 (exit code {proc.returncode})"
    except Exception as e:
        _scrape_state["status"] = "failed"
        _scrape_state["message"] = f"采集错误: {e}"
    finally:
        _scrape_state["finished_at"] = time.time()
        _scrape_state["process"] = None
        if _scrape_state["status"] == "failed":
            asyncio.create_task(_notify_on_failure(
                "抖音聊天导出 · 采集失败",
                _build_failure_desp(_scrape_state["message"], LOG_PATH),
            ))


@control_router.get("/api/scrape/log")
async def scrape_log(lines: int = 50):
    if not os.path.exists(LOG_PATH):
        return {"log": ""}
    try:
        with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
        tail = all_lines[-lines:] if len(all_lines) > lines else all_lines
        return {"log": "".join(tail)}
    except Exception:
        return {"log": ""}


@control_router.get("/api/conversations/refresh/log")
async def discover_log(lines: int = 80):
    if not os.path.exists(DISCOVER_LOG_PATH):
        return {"log": ""}
    try:
        with open(DISCOVER_LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
        tail = all_lines[-lines:] if len(all_lines) > lines else all_lines
        return {"log": "".join(tail)}
    except Exception:
        return {"log": ""}


@control_router.post("/api/scrape/stop")
async def stop_scrape():
    proc = _scrape_state.get("process")
    if proc and proc.returncode is None:
        proc.terminate()
        _scrape_state["status"] = "idle"
        _scrape_state["message"] = "已停止"
        return {"status": "stopped"}
    return {"status": "not_running"}


@control_router.post("/api/custom-filter")
async def manage_custom_filter(req: CustomFilterAction):
    cfg = _load_config()
    filters = cfg.get("custom_filters", [])
    if req.action == "add" and req.value and req.value not in filters:
        filters.append(req.value)
    elif req.action == "remove" and req.value in filters:
        filters.remove(req.value)
    cfg["custom_filters"] = filters
    _save_config(cfg)
    return {"custom_filters": filters}


# ── Conversation discovery / selection ────────────────────────────

def _read_conv_list():
    if not os.path.exists(CONV_LIST_PATH):
        return {"discovered_at": 0, "items": []}
    try:
        with open(CONV_LIST_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"discovered_at": 0, "items": []}


_login_probe_lock = asyncio.Lock()


def _cookies_mtime() -> float:
    for rel in ("Default/Network/Cookies", "Default/Cookies"):
        p = os.path.join(_USER_DATA_DIR, rel)
        if os.path.exists(p):
            return os.path.getmtime(p)
    return 0.0


async def _probe_login_state() -> dict:
    """Single source of truth for whether the persistent profile is logged in.

    Fast-paths via the mtime-validated `.api_session_cache.json` shared with
    `extractor/web_scraper.py` (<1ms) whenever `Default/Network/Cookies` mtime
    matches and `sessionid` is present; falls back to full Playwright Chromium
    verification whenever the cache is missing, stale, or invalidated.

    Returns one of:
        {"status": "logged_in",  "has_cookies": True}
        {"status": "expired",    "has_cookies": False}
        {"status": "no_profile", "has_cookies": False}
        {"status": "error",      "has_cookies": False, "message": "..."}

    Serialized via a module-level lock so the badge poll and the
    refresh/scrape preconditions can't race to launch two Chromium
    instances on the same profile (which would lock-conflict).
    """
    async with _login_probe_lock:
        has_profile = os.path.isdir(_USER_DATA_DIR) and os.listdir(_USER_DATA_DIR)
        if not has_profile:
            return {"status": "no_profile", "has_cookies": False}
        cache_path = os.path.join(_USER_DATA_DIR, ".api_session_cache.json")
        old_cache = {}
        mt = _cookies_mtime()
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "rb") as f:
                    old_cache = json.loads(f.read())
                if mt > 0 and old_cache.get("mtime") == mt and "sessionid" in old_cache.get("cookies", {}):
                    return {"status": "logged_in", "has_cookies": True}
            except Exception:
                old_cache = {}
        try:
            from playwright.async_api import async_playwright
            pw = await async_playwright().start()
            cookies = []
            try:
                ctx = await pw.chromium.launch_persistent_context(
                    _USER_DATA_DIR, headless=True,
                    viewport={"width": 1400, "height": 900}, locale="zh-CN",
                    args=["--disable-blink-features=AutomationControlled"],
                )
                try:
                    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                    await page.goto("https://www.douyin.com/", wait_until="domcontentloaded")
                    await asyncio.sleep(2)
                    cookies = await ctx.cookies(["https://www.douyin.com", "https://imapi.douyin.com"])
                finally:
                    await ctx.close()
            finally:
                await pw.stop()
            cks_dict = {c["name"]: c["value"] for c in cookies}
            has_login = "sessionid" in cks_dict
            try:
                if has_login:
                    mt_after = _cookies_mtime()
                    if mt_after > 0:
                        with open(cache_path, "w", encoding="utf-8") as f:
                            json.dump({**old_cache, "mtime": mt_after, "cookies": cks_dict}, f)
                elif os.path.exists(cache_path):
                    os.remove(cache_path)
            except Exception:
                pass
            return {
                "status": "logged_in" if has_login else "expired",
                "has_cookies": has_login,
            }
        except Exception as e:
            return {"status": "error", "has_cookies": False, "message": str(e)}


@control_router.post("/api/conversations/refresh")
async def refresh_conversations():
    """Run a lightweight scrape that only enumerates the conversation list."""
    if _discover_state["status"] == "running":
        return JSONResponse({"error": "Refresh already running"}, status_code=409)
    if _scrape_state["status"] == "running":
        return JSONResponse({"error": "Scraper is running — stop it first"}, status_code=409)

    # Pre-check: don't spawn the 3-minute browser wait if we already know
    # there's no usable session. Uses the same Playwright probe as the
    # login badge so the two never disagree.
    probe = await _probe_login_state()
    if not probe["has_cookies"]:
        return JSONResponse(
            {"error": "未检测到登录态，请先扫码登录或导入 Cookie"},
            status_code=400,
        )

    _discover_state["status"] = "running"
    _discover_state["message"] = "正在加载会话列表..."
    _discover_state["started_at"] = time.time()
    _discover_state["finished_at"] = None

    cmd = [sys.executable, "-u", "extract.py", "--list-conversations"]
    asyncio.create_task(_run_discover(cmd))
    return {"status": "started"}


async def _run_discover(cmd):
    proc = None
    try:
        os.makedirs(os.path.dirname(DISCOVER_LOG_PATH), exist_ok=True)
        with open(DISCOVER_LOG_PATH, "w") as log_file:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=log_file,
                stderr=asyncio.subprocess.STDOUT,
                cwd=os.path.dirname(os.path.dirname(__file__)),
            )
            _discover_state["process"] = proc
            await proc.wait()

        if proc.returncode == 0:
            data = _read_conv_list()
            count = len(data.get("items", []))
            _discover_state["status"] = "completed"
            _discover_state["message"] = f"发现 {count} 个会话"
        elif proc.returncode == 2:
            _discover_state["status"] = "failed"
            _discover_state["message"] = "未检测到登录态，请先扫码或导入 Cookie"
        else:
            _discover_state["status"] = "failed"
            _discover_state["message"] = f"刷新失败 (exit {proc.returncode})"
    except Exception as e:
        _discover_state["status"] = "failed"
        _discover_state["message"] = f"刷新错误: {e}"
        # Best-effort: kill any lingering subprocess so it doesn't pin the state
        if proc and proc.returncode is None:
            try:
                proc.kill()
            except Exception:
                pass
    finally:
        _discover_state["finished_at"] = time.time()
        _discover_state["process"] = None
        # Defensive: ensure status is never left at "running" when this coroutine exits
        if _discover_state["status"] == "running":
            _discover_state["status"] = "failed"
            _discover_state["message"] = _discover_state["message"] or "刷新中断"


@control_router.get("/api/conversations/refresh/status")
async def refresh_status():
    data = _read_conv_list()
    return {
        "status": _discover_state["status"],
        "message": _discover_state["message"],
        "started_at": _discover_state["started_at"],
        "finished_at": _discover_state["finished_at"],
        "discovered_at": data.get("discovered_at", 0),
        "items": data.get("items", []),
    }


@control_router.post("/api/conversations/refresh/stop")
async def refresh_stop():
    proc = _discover_state.get("process")
    if proc and proc.returncode is None:
        proc.terminate()
        _discover_state["status"] = "idle"
        _discover_state["message"] = "已停止"
        return {"status": "stopped"}
    # No live process — if state is still "running", force-reset (was stuck)
    if _discover_state["status"] == "running":
        _discover_state["status"] = "idle"
        _discover_state["message"] = "已重置"
        _discover_state["finished_at"] = time.time()
        return {"status": "reset"}
    return {"status": "not_running"}


@control_router.get("/api/conversations/selected")
async def get_selected():
    cfg = _load_config()
    return {
        "scraper": cfg.get("scraper_selected", []),
        "export": cfg.get("export_selected", []),
        "schedule": cfg.get("schedule_selected", []),
    }


@control_router.post("/api/conversations/selected")
async def set_selected(req: SelectedUpdate):
    if req.section not in ("scraper", "export", "schedule"):
        return JSONResponse({"error": "invalid section"}, status_code=400)
    cfg = _load_config()
    cfg[f"{req.section}_selected"] = list(req.conversations)
    _save_config(cfg)
    return {"status": "ok", "selected": cfg[f"{req.section}_selected"]}


@control_router.post("/api/schedule")
async def set_schedule(req: ScheduleRequest):
    # Cancel existing scheduled task
    if _scheduler_state["task"] and not _scheduler_state["task"].done():
        _scheduler_state["task"].cancel()
        _scheduler_state["task"] = None

    _scheduler_state["enabled"] = req.enabled
    _scheduler_state["schedule"] = req.cron if req.enabled else ""
    _scheduler_state["next_run"] = None

    # Always persist the schedule selection so the cron loop + UI stay in sync
    cfg = _load_config()
    if req.conversations is not None:
        cfg["schedule_selected"] = list(req.conversations)

    if req.enabled and req.cron:
        parsed = _parse_cron(req.cron)
        if not parsed:
            return JSONResponse({"error": "无效的 cron 表达式（分 时 日 月 周）"}, status_code=400)

        next_run = _next_cron_run(parsed)
        _scheduler_state["next_run"] = next_run
        _scheduler_state["task"] = asyncio.create_task(
            _cron_loop(parsed, req.incremental)
        )
        cfg["schedule"] = req.cron
        _save_config(cfg)
        return {"status": "enabled", "cron": req.cron, "next_run": next_run}

    cfg["schedule"] = ""
    _save_config(cfg)
    return {"status": "disabled"}


def _parse_cron(expr: str) -> list | None:
    """Parse a 5-field cron expression. Returns list of 5 sets or None."""
    fields = expr.strip().split()
    if len(fields) != 5:
        return None
    ranges = [
        (0, 59),   # minute
        (0, 23),   # hour
        (1, 31),   # day of month
        (1, 12),   # month
        (0, 6),    # day of week (0=Sun)
    ]
    result = []
    for field, (lo, hi) in zip(fields, ranges):
        try:
            values = _expand_cron_field(field, lo, hi)
            if not values:
                return None
            result.append(values)
        except Exception:
            return None
    return result


def _expand_cron_field(field: str, lo: int, hi: int) -> set:
    """Expand a single cron field like '*/5', '1,3,5', '0-12', '*'."""
    values = set()
    for part in field.split(","):
        if "/" in part:
            base, step = part.split("/", 1)
            step = int(step)
            if base == "*":
                start = lo
            elif "-" in base:
                start = int(base.split("-")[0])
            else:
                start = int(base)
            for v in range(start, hi + 1, step):
                if lo <= v <= hi:
                    values.add(v)
        elif "-" in part:
            a, b = part.split("-", 1)
            for v in range(int(a), int(b) + 1):
                if lo <= v <= hi:
                    values.add(v)
        elif part == "*":
            values.update(range(lo, hi + 1))
        else:
            v = int(part)
            if lo <= v <= hi:
                values.add(v)
    return values


def _next_cron_run(parsed: list) -> float:
    """Find next datetime matching the cron fields."""
    from datetime import datetime, timedelta
    now = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=1)
    minutes, hours, days, months, dow = parsed
    # Search up to 366 days ahead
    for _ in range(366 * 24 * 60):
        if (now.month in months and now.day in days and
                now.hour in hours and now.minute in minutes and
                now.weekday() in _convert_dow(dow)):
            return now.timestamp()
        now += timedelta(minutes=1)
    return time.time() + 86400  # fallback: 1 day


def _convert_dow(cron_dow: set) -> set:
    """Convert cron day-of-week (0=Sun) to Python weekday (0=Mon)."""
    mapping = {0: 6, 1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5}
    return {mapping.get(d, d) for d in cron_dow}


async def _cron_loop(parsed: list, incremental: bool):
    """Run scrape on cron schedule."""
    try:
        while True:
            next_run = _next_cron_run(parsed)
            _scheduler_state["next_run"] = next_run
            wait_secs = next_run - time.time()
            if wait_secs > 0:
                await asyncio.sleep(wait_secs)
            if _scrape_state["status"] != "running":
                cmd = [sys.executable, "-u", "extract.py"]
                if incremental:
                    cmd.append("--incremental")
                cfg = _load_config()
                if cfg.get("download_images"):
                    cmd.append("--download-images")
                # Preferred: schedule_selected (checkbox picks).
                # Fallback: custom_filters (legacy).
                # Fallback: all DB conversations (scrape everything we know).
                filters = cfg.get("schedule_selected") or cfg.get("custom_filters") or []
                if not filters:
                    from backend.database import get_db
                    conn = get_db()
                    convs = conn.execute("SELECT name FROM conversations WHERE name IS NOT NULL AND name != ''").fetchall()
                    conn.close()
                    filters = [c[0] for c in convs]
                if filters:
                    cmd.extend(["--filter", ",".join(filters)])
                _scrape_state["status"] = "running"
                _scrape_state["started_at"] = time.time()
                _scrape_state["finished_at"] = None
                filter_desc = f" (过滤: {','.join(filters[:5])}{'...' if len(filters) > 5 else ''})" if filters else " (全部会话)"
                _scrape_state["message"] = f"定时{'增量' if incremental else '全量'}采集{filter_desc}"
                await _run_scrape(cmd)
            # Wait at least 61 seconds to avoid re-trigger in same minute
            await asyncio.sleep(61)
    except asyncio.CancelledError:
        pass


@control_router.post("/api/export")
async def start_export(req: ExportRequest):
    if _export_state["status"] == "running":
        return JSONResponse({"error": "Export already running"}, status_code=409)

    _export_state["status"] = "running"
    _export_state["message"] = "正在导出..."

    # Persist selection
    if req.conversations is not None:
        cfg = _load_config()
        cfg["export_selected"] = list(req.conversations)
        _save_config(cfg)

    convs = list(req.conversations) if req.conversations else None
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _do_export, req.format, req.filter, convs)
    return {
        "status": _export_state["status"],
        "message": _export_state["message"],
        "file_path": _export_state["file_path"],
    }


def _do_export(fmt: str, filter_name: str, conversations: list | None):
    try:
        from extractor.exporter import ChatLabExporter
        import re
        import zipfile

        ext = ".json" if fmt == "json" else ".jsonl"
        data_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")

        # Decide targets
        if conversations:
            targets = conversations
        elif filter_name:
            targets = [filter_name]
        else:
            targets = [None]  # None = exporter picks latest

        if len(targets) <= 1:
            # Single file
            output_path = os.path.join(data_dir, f"export{ext}")
            # Remove stale file so a "conv not found" early-return doesn't look like success
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            exporter = ChatLabExporter(conv_name=targets[0] or None, output_format=fmt)
            exporter.export(output_path)
            if not os.path.exists(output_path):
                raise RuntimeError(f"未找到会话: {targets[0] or '(any)'}")
            _export_state["file_path"] = f"export{ext}"
            size_mb = os.path.getsize(output_path) / (1024 * 1024)
            _export_state["message"] = f"导出完成 ({size_mb:.1f} MB)"
        else:
            # Multiple → bundle into a zip
            tmp_dir = os.path.join(data_dir, "export_tmp")
            os.makedirs(tmp_dir, exist_ok=True)
            # Clear old tmp files
            for fn in os.listdir(tmp_dir):
                try:
                    os.remove(os.path.join(tmp_dir, fn))
                except Exception:
                    pass

            produced = []
            for name in targets:
                safe = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", name)[:80] or "conv"
                path = os.path.join(tmp_dir, f"{safe}{ext}")
                try:
                    ChatLabExporter(conv_name=name, output_format=fmt).export(path)
                    if os.path.exists(path):
                        produced.append((name, path))
                except Exception as e:
                    print(f"[-] 导出 {name} 失败: {e}")

            if not produced:
                raise RuntimeError("没有成功导出的会话")

            zip_path = os.path.join(data_dir, "export.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for _, path in produced:
                    zf.write(path, arcname=os.path.basename(path))

            _export_state["file_path"] = "export.zip"
            size_mb = os.path.getsize(zip_path) / (1024 * 1024)
            _export_state["message"] = f"导出完成 ({len(produced)} 个会话, {size_mb:.1f} MB)"

        _export_state["status"] = "completed"
    except Exception as e:
        _export_state["status"] = "failed"
        _export_state["message"] = f"导出失败: {e}"


@control_router.get("/api/export/download")
async def download_export():
    if not _export_state["file_path"]:
        return JSONResponse({"error": "No export file"}, status_code=404)
    path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "data", _export_state["file_path"]
    )
    if not os.path.exists(path):
        return JSONResponse({"error": "File not found"}, status_code=404)
    return FileResponse(path, filename=_export_state["file_path"])


# ── Login (in-container headless with screenshot) ──

import base64

_USER_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "browser_profile")

_login_state = {
    "status": "idle",  # idle | starting | waiting_scan | logged_in | failed
    "screenshot": None,  # base64 png
    "message": "",
    "countdown": 0,
    "_context": None,
    "_pw": None,
}


@control_router.get("/api/login/check")
async def login_check():
    """Check login by actually opening browser and reading cookies."""
    return await _probe_login_state()


@control_router.post("/api/login/start")
async def login_start():
    if _login_state["status"] in ("starting", "waiting_scan"):
        return JSONResponse({"error": "已在登录流程中"}, status_code=409)
    # If scraper is running, reject
    if _scrape_state["status"] == "running":
        return JSONResponse({"error": "请先停止采集再登录"}, status_code=409)

    _login_state["status"] = "starting"
    _login_state["screenshot"] = None
    _login_state["message"] = "正在启动浏览器..."
    asyncio.create_task(_login_flow())
    return {"status": "started"}


@control_router.get("/api/login/status")
async def login_status():
    return {
        "status": _login_state["status"],
        "screenshot": _login_state["screenshot"],
        "message": _login_state["message"],
        "countdown": _login_state["countdown"],
    }


class MouseAction(BaseModel):
    action: str  # click, mousedown, mousemove, mouseup
    x: float
    y: float


class KeyAction(BaseModel):
    action: str  # press, type
    key: str = ""
    text: str = ""


@control_router.post("/api/login/mouse")
async def login_mouse(req: MouseAction):
    """Forward mouse events to the headless browser page."""
    ctx = _login_state.get("_context")
    if not ctx or _login_state["status"] not in ("waiting_scan",):
        return JSONResponse({"error": "No active login session"}, status_code=400)

    try:
        page = ctx.pages[0] if ctx.pages else None
        if not page:
            return JSONResponse({"error": "No page"}, status_code=400)

        mouse = page.mouse
        if req.action == "click":
            await mouse.click(req.x, req.y)
        elif req.action == "mousedown":
            await mouse.move(req.x, req.y)
            await mouse.down()
        elif req.action == "mousemove":
            await mouse.move(req.x, req.y)
        elif req.action == "mouseup":
            await mouse.up()
        else:
            return JSONResponse({"error": f"Unknown action: {req.action}"}, status_code=400)

        # Take a fresh screenshot after interaction
        await asyncio.sleep(0.15)
        png = await page.screenshot(type="png")
        _login_state["screenshot"] = base64.b64encode(png).decode()

        return {"status": "ok"}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@control_router.post("/api/login/keyboard")
async def login_keyboard(req: KeyAction):
    """Forward keyboard events to the headless browser page."""
    ctx = _login_state.get("_context")
    if not ctx or _login_state["status"] not in ("waiting_scan",):
        return JSONResponse({"error": "No active login session"}, status_code=400)

    try:
        page = ctx.pages[0] if ctx.pages else None
        if not page:
            return JSONResponse({"error": "No page"}, status_code=400)

        kb = page.keyboard
        if req.action == "type" and req.text:
            await kb.type(req.text)
        elif req.action == "press" and req.key:
            await kb.press(req.key)
        else:
            return JSONResponse({"error": "Invalid keyboard action"}, status_code=400)

        await asyncio.sleep(0.15)
        png = await page.screenshot(type="png")
        _login_state["screenshot"] = base64.b64encode(png).decode()
        return {"status": "ok"}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@control_router.post("/api/login/cancel")
async def login_cancel():
    await _login_cleanup()
    _login_state["status"] = "idle"
    _login_state["message"] = "已取消"
    _login_state["screenshot"] = None
    return {"status": "cancelled"}


@control_router.post("/api/login/clear")
async def login_clear():
    """Clear browser profile to force re-login."""
    import shutil
    if os.path.isdir(_USER_DATA_DIR):
        shutil.rmtree(_USER_DATA_DIR, ignore_errors=True)
    return {"status": "cleared"}


def _validate_cookie_entries(parsed: list[dict]) -> tuple[list[str], list[str]]:
    """Pre-flight check on parsed cookies. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    sids = [c for c in parsed if c["name"] == "sessionid"]
    if not sids:
        errors.append("Cookie 中未包含 sessionid，请确保已登录后再导出（cookie-editor 需全选导出）")
        return errors, warnings

    sid = sids[0]
    value = (sid.get("value") or "").strip()
    if not value:
        errors.append("sessionid 的值为空")
    elif len(value) < 16:
        warnings.append(f"sessionid 长度异常 ({len(value)} 字节)，可能被截断")

    domain = (sid.get("domain") or "").lstrip(".")
    if domain and domain != "douyin.com" and not domain.endswith(".douyin.com"):
        errors.append(
            f"sessionid 的 domain 是 .{domain}（应为 .douyin.com）"
            "—— 可能在子站点（iesdouyin.com 等）导出了，请回到 www.douyin.com 重导"
        )

    exp = sid.get("expires")
    if exp and exp > 0 and exp < time.time():
        errors.append("sessionid 已过期（expirationDate 在过去），请重新登录后再导出")

    if len(parsed) < 3:
        warnings.append(
            f"只解析出 {len(parsed)} 个 cookie，抖音通常需要 10+ 个才能完整工作，"
            "建议在 cookie-editor 里全选后再导出"
        )
    return errors, warnings


@control_router.post("/api/login/cookie-import")
async def login_cookie_import(req: CookieImportRequest):
    """Import cookies from browser DevTools or document.cookie string."""
    if _scrape_state["status"] == "running":
        return JSONResponse({"error": "采集进行中，请先停止"}, status_code=409)
    if _login_state["status"] in ("starting", "waiting_scan"):
        return JSONResponse({"error": "登录流程进行中，请先取消"}, status_code=409)

    raw = req.cookies.strip()
    if not raw:
        return JSONResponse({"error": "Cookie 数据为空"}, status_code=400)

    parsed: list[dict] = []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            for c in data:
                if not isinstance(c, dict) or not c.get("name"):
                    continue
                entry: dict = {
                    "name": c["name"],
                    "value": str(c.get("value", "")),
                    "domain": c.get("domain", ".douyin.com"),
                    "path": c.get("path", "/"),
                }
                exp = c.get("expirationDate") or c.get("expires")
                if exp:
                    entry["expires"] = float(exp)
                if c.get("httpOnly") is not None:
                    entry["httpOnly"] = bool(c["httpOnly"])
                if c.get("secure") is not None:
                    entry["secure"] = bool(c["secure"])
                # cookie-editor exports sameSite as lowercase enum.
                # Map "no_restriction" → "None" (cross-site allowed) — must NOT downgrade to Lax,
                # since some Douyin auth cookies require cross-site delivery for IM API calls.
                ss = (c.get("sameSite") or "").strip().lower()
                ss_map = {"no_restriction": "None", "none": "None",
                          "lax": "Lax", "strict": "Strict"}
                if ss in ss_map:
                    entry["sameSite"] = ss_map[ss]
                    # Playwright requires Secure=true when SameSite=None
                    if entry["sameSite"] == "None":
                        entry["secure"] = True
                parsed.append(entry)
        else:
            return JSONResponse({"error": "JSON 格式需为数组"}, status_code=400)
    except (json.JSONDecodeError, ValueError):
        for pair in raw.split(";"):
            pair = pair.strip()
            if "=" not in pair:
                continue
            name, value = pair.split("=", 1)
            parsed.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": ".douyin.com",
                "path": "/",
            })

    if not parsed:
        return JSONResponse({"error": "未能解析出任何 Cookie"}, status_code=400)

    errors, warnings = _validate_cookie_entries(parsed)
    if errors:
        return JSONResponse({"error": "；".join(errors)}, status_code=400)

    # Session cookies (no expirationDate) get dropped on browser restart,
    # so the next login probe wouldn't see them. Pin a 30-day default.
    default_exp = time.time() + 30 * 86400
    for c in parsed:
        if "expires" not in c:
            c["expires"] = default_exp

    try:
        from playwright.async_api import async_playwright
        os.makedirs(_USER_DATA_DIR, exist_ok=True)
        pw = await async_playwright().start()
        ctx = await pw.chromium.launch_persistent_context(
            _USER_DATA_DIR,
            headless=True,
            viewport={"width": 1400, "height": 900},
            locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto("https://www.douyin.com/", wait_until="domcontentloaded")
        await asyncio.sleep(1)
        await ctx.add_cookies(parsed)
        cookies = await ctx.cookies("https://www.douyin.com")
        ok = "sessionid" in {c["name"] for c in cookies}
        all_cookies = await ctx.cookies()  # everything regardless of url, for diagnostics
        await ctx.close()
        await pw.stop()
        try:
            os.remove(os.path.join(_USER_DATA_DIR, ".api_session_cache.json"))
        except OSError:
            pass
        if ok:
            msg = f"成功导入 {len(parsed)} 个 Cookie"
            if warnings:
                msg += "（注意：" + "；".join(warnings) + "）"
            return {"status": "ok", "message": msg, "count": len(parsed),
                    "warnings": warnings}
        # Verification failed — diagnose why so the user knows what to fix.
        sid_other = [c for c in all_cookies if c["name"] == "sessionid"]
        if sid_other:
            wrong_domain = sid_other[0].get("domain", "?")
            return JSONResponse(
                {"error": f"sessionid 被加载到 domain={wrong_domain}，"
                          f"对 www.douyin.com 不生效。请确认 cookie 的 domain 是 .douyin.com"},
                status_code=400,
            )
        return JSONResponse(
            {"error": "sessionid 导入后无法在 douyin.com 读取到，"
                      "可能已被服务端注销，请重新登录后再导出"},
            status_code=400,
        )
    except Exception as e:
        return JSONResponse({"error": f"导入失败: {e}"}, status_code=500)


async def _login_cleanup():
    try:
        if _login_state["_context"]:
            await _login_state["_context"].close()
    except Exception:
        pass
    try:
        if _login_state["_pw"]:
            await _login_state["_pw"].stop()
    except Exception:
        pass
    _login_state["_context"] = None
    _login_state["_pw"] = None


async def _login_flow():
    """In-container: open headless browser, screenshot the page for QR scanning."""
    try:
        from playwright.async_api import async_playwright

        os.makedirs(_USER_DATA_DIR, exist_ok=True)
        pw = await async_playwright().start()
        _login_state["_pw"] = pw

        ctx = await pw.chromium.launch_persistent_context(
            _USER_DATA_DIR,
            headless=True,
            viewport={"width": 1400, "height": 900},
            locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
        )
        _login_state["_context"] = ctx
        await ctx.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        # Navigate to Douyin
        _login_state["message"] = "正在打开抖音..."
        await page.goto("https://www.douyin.com/", wait_until="domcontentloaded")
        await asyncio.sleep(2)

        # Check if already logged in
        cookies = await ctx.cookies("https://www.douyin.com")
        cookie_names = {c["name"] for c in cookies}
        if "sessionid" in cookie_names:
            _login_state["status"] = "logged_in"
            _login_state["message"] = "已登录，无需扫码"
            await _login_cleanup()
            return

        # Try to click login button
        _login_state["status"] = "waiting_scan"
        _login_state["message"] = "正在获取二维码..."
        try:
            login_btn = await page.wait_for_selector(
                'button:has-text("登录")', timeout=5000
            )
            if login_btn:
                await login_btn.click()
                await asyncio.sleep(2)
        except Exception:
            pass

        # Poll: take screenshots and check cookies
        timeout_secs = 180
        for i in range(timeout_secs):
            if _login_state["status"] != "waiting_scan":
                break  # cancelled

            _login_state["countdown"] = timeout_secs - i

            # Screenshot
            png = await page.screenshot(type="png")
            _login_state["screenshot"] = base64.b64encode(png).decode()
            _login_state["message"] = f"请用抖音 APP 扫码 ({timeout_secs - i}s)"

            # Check login
            cookies = await ctx.cookies("https://www.douyin.com")
            cookie_names = {c["name"] for c in cookies}
            if "sessionid" in cookie_names:
                _login_state["status"] = "logged_in"
                _login_state["message"] = "登录成功！"
                _login_state["screenshot"] = None
                await _login_cleanup()
                return

            await asyncio.sleep(1)

        if _login_state["status"] == "waiting_scan":
            _login_state["status"] = "failed"
            _login_state["message"] = "扫码超时（3 分钟）"

    except Exception as e:
        _login_state["status"] = "failed"
        _login_state["message"] = f"登录错误: {e}"
    finally:
        await _login_cleanup()


# ── Inline HTML ──

PANEL_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<title>Douyin Chat Turbo · 控制面板</title>
<script>
(function() {
  var map = {
    wechat: 'light', light: 'light',
    dark: 'dark', purple: 'dark',
    ocean: 'slate', slate: 'slate',
    warm: 'parchment', parchment: 'parchment'
  };
  try {
    var raw = localStorage.getItem('dct_theme') || localStorage.getItem('panel-theme') || localStorage.getItem('theme') || 'light';
    var resolved = map[raw] || 'light';
    document.documentElement.setAttribute('data-theme', resolved);
  } catch (e) {
    document.documentElement.setAttribute('data-theme', 'light');
  }
})();
</script>
<style>
/* ── Curated Swiss Editorial Themes (unified with / Chat Viewer via dct_theme) ── */
:root,
[data-theme="light"] {
  color-scheme: light;
  --bg-canvas: #F7F6F3;
  --bg-surface: #FFFFFF;
  --bg-subtle: #EFECE7;
  --bg-hover: #EAE6DF;
  --text-primary: #14161A;
  --text-secondary: #525760;
  --text-muted: #707580;
  --border: #E3E0D9;
  --border-strong: #CDC8BE;
  --accent: #C43E2F;
  --accent-hover: #A83225;
  --accent-soft: rgba(196, 62, 47, 0.10);
  --ok: #1E7A46;
  --ok-soft: rgba(30, 122, 70, 0.11);
  --warn: #9A6312;
  --warn-soft: rgba(154, 99, 18, 0.11);
  --err: #C43E2F;
  --err-soft: rgba(196, 62, 47, 0.10);
  --on-accent: #FFFFFF;
  --on-ok: #FFFFFF;
  --on-err: #FFFFFF;
}

[data-theme="dark"] {
  color-scheme: dark;
  --bg-canvas: #111317;
  --bg-surface: #171A20;
  --bg-subtle: #1F232B;
  --bg-hover: #252A34;
  --text-primary: #ECEEF2;
  --text-secondary: #A6ACB8;
  --text-muted: #7E8594;
  --border: #252A33;
  --border-strong: #363E4B;
  --accent: #E05A47;
  --accent-hover: #EC705E;
  --accent-soft: rgba(224, 90, 71, 0.15);
  --ok: #3FB978;
  --ok-soft: rgba(63, 185, 120, 0.14);
  --warn: #E0A83E;
  --warn-soft: rgba(224, 168, 62, 0.14);
  --err: #E05A47;
  --err-soft: rgba(224, 90, 71, 0.15);
  --on-accent: #FFFFFF;
  --on-ok: #0E1511;
  --on-err: #FFFFFF;
}

[data-theme="slate"] {
  color-scheme: dark;
  --bg-canvas: #0E1721;
  --bg-surface: #13202E;
  --bg-subtle: #1A2B3D;
  --bg-hover: #20354B;
  --text-primary: #E6EFF7;
  --text-secondary: #9AB0C4;
  --text-muted: #7690A8;
  --border: #213549;
  --border-strong: #314D6A;
  --accent: #4FA3E3;
  --accent-hover: #6BB4EB;
  --accent-soft: rgba(79, 163, 227, 0.15);
  --ok: #3FB978;
  --ok-soft: rgba(63, 185, 120, 0.14);
  --warn: #E0A83E;
  --warn-soft: rgba(224, 168, 62, 0.14);
  --err: #E36B5B;
  --err-soft: rgba(227, 107, 91, 0.15);
  --on-accent: #0B141E;
  --on-ok: #0B141E;
  --on-err: #FFFFFF;
}

[data-theme="parchment"] {
  color-scheme: light;
  --bg-canvas: #F2ECE1;
  --bg-surface: #FAF7F0;
  --bg-subtle: #E8DFCF;
  --bg-hover: #E1D6C3;
  --text-primary: #221F1A;
  --text-secondary: #585147;
  --text-muted: #746B5F;
  --border: #DDD4C5;
  --border-strong: #C6B9A4;
  --accent: #9E472A;
  --accent-hover: #843A21;
  --accent-soft: rgba(158, 71, 42, 0.11);
  --ok: #2D6E46;
  --ok-soft: rgba(45, 110, 70, 0.11);
  --warn: #946016;
  --warn-soft: rgba(148, 96, 22, 0.11);
  --err: #B03A2E;
  --err-soft: rgba(176, 58, 46, 0.11);
  --on-accent: #FAF7F0;
  --on-ok: #FAF7F0;
  --on-err: #FAF7F0;
}

:root {
  --font-sans: 'Inter', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', -apple-system, BlinkMacSystemFont, sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, 'SFMono-Regular', Menlo, Consolas, monospace;
  --text-heading: 16px;
  --text-body: 14px;
  --text-sm: 13px;
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
  --dur: 160ms;
  --radius-sm: 6px;
  --radius-md: 8px;
}

*, *::before, *::after {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

html {
  scroll-behavior: smooth;
}

body {
  font-family: var(--font-sans);
  font-size: var(--text-body);
  line-height: 1.55;
  background-color: var(--bg-canvas);
  color: var(--text-primary);
  min-height: 100vh;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease);
}

a {
  color: var(--accent);
  text-decoration: none;
  transition: color var(--dur) var(--ease);
}

a:hover {
  color: var(--accent-hover);
}

button, input, textarea, select {
  font-family: inherit;
  font-size: var(--text-body);
}

/* ── Password Gate Overlay ── */
.login-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background-color: var(--bg-canvas);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.login-card {
  width: 100%;
  max-width: 360px;
  background-color: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 32px 28px;
}

.login-card-brand {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.025em;
  color: var(--text-primary);
  margin-bottom: 16px;
}

.login-card h2 {
  font-size: var(--text-heading);
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 6px;
}

.login-card p {
  font-size: var(--text-body);
  color: var(--text-secondary);
  margin-bottom: 20px;
}

.login-card .field-input {
  width: 100%;
  margin-bottom: 12px;
}

.login-card .btn-primary {
  width: 100%;
  justify-content: center;
}

.login-err {
  margin-top: 12px;
  min-height: 20px;
  font-size: var(--text-sm);
  color: var(--err);
}

/* ── Top Single-Line Masthead ── */
.masthead {
  position: sticky;
  top: 0;
  z-index: 40;
  background-color: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  transition: background-color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}

.masthead-inner {
  max-width: 1040px;
  margin: 0 auto;
  padding: 0 24px;
  min-height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.masthead-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.brand-wordmark {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.025em;
  color: var(--text-primary);
  white-space: nowrap;
  line-height: 1.2;
}

.brand-wordmark:hover {
  color: var(--text-primary);
}

.brand-divider {
  width: 1px;
  height: 16px;
  background-color: var(--border-strong);
  flex-shrink: 0;
}

.brand-section {
  font-size: var(--text-body);
  font-weight: 500;
  color: var(--text-secondary);
  white-space: nowrap;
}

.masthead-right {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}

.masthead-utility {
  display: contents;
}

.masthead-utility-right {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

@media (min-width: 721px) {
  .masthead-status {
    order: -1;
  }
}

.masthead-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: var(--text-sm);
  font-weight: 500;
  color: var(--text-secondary);
  padding: 5px 8px;
  border-radius: var(--radius-sm);
  white-space: nowrap;
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease);
}

.masthead-status:hover {
  background-color: var(--bg-subtle);
  color: var(--text-primary);
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background-color: var(--text-muted);
  flex-shrink: 0;
  transition: background-color var(--dur) var(--ease);
}

.status-dot.is-ok { background-color: var(--ok); }
.status-dot.is-warn { background-color: var(--warn); }
.status-dot.is-err { background-color: var(--err); }
.status-dot.is-idle { background-color: var(--text-muted); }

.viewer-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  font-size: var(--text-body);
  font-weight: 500;
  color: var(--text-primary);
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  white-space: nowrap;
  transition: background-color var(--dur) var(--ease), border-color var(--dur) var(--ease), color var(--dur) var(--ease);
}

.viewer-btn:hover {
  background-color: var(--bg-hover);
  border-color: var(--border-strong);
  color: var(--text-primary);
}

.viewer-btn svg {
  color: var(--text-secondary);
  transition: transform var(--dur) var(--ease), color var(--dur) var(--ease);
}

.viewer-btn:hover svg {
  transform: translateX(2px);
  color: var(--text-primary);
}

/* 4-Theme Swatch Switcher */
.theme-switcher {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.theme-dot {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  cursor: pointer;
  padding: 0;
  position: relative;
  transition: transform var(--dur) var(--ease), border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}

.theme-dot:hover {
  transform: scale(1.1);
}

.theme-dot:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.theme-dot.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--bg-surface), 0 0 0 3.5px var(--accent);
}

.theme-dot[data-t="light"] {
  background: linear-gradient(135deg, #F7F6F3 58%, #C43E2F 58%);
  border-color: #CDC8BE;
}

.theme-dot[data-t="dark"] {
  background: linear-gradient(135deg, #171A20 58%, #E05A47 58%);
  border-color: #363E4B;
}

.theme-dot[data-t="slate"] {
  background: linear-gradient(135deg, #13202E 58%, #4FA3E3 58%);
  border-color: #314D6A;
}

.theme-dot[data-t="parchment"] {
  background: linear-gradient(135deg, #F2ECE1 58%, #9E472A 58%);
  border-color: #C6B9A4;
}

/* Language Switcher */
.lang-switcher {
  display: inline-flex;
  padding: 2px;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.lang-switcher button {
  background: transparent;
  border: none;
  color: var(--text-secondary);
  padding: 3px 9px;
  border-radius: 4px;
  cursor: pointer;
  font-size: var(--text-sm);
  font-weight: 500;
  line-height: 1.3;
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease);
}

.lang-switcher button:hover {
  color: var(--text-primary);
}

.lang-switcher button.active {
  background-color: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
}

/* ── Main Console Container ── */
.container {
  max-width: 1040px;
  margin: 0 auto;
  padding: 24px 24px 56px;
}

/* ── Architectural KPI Strip ── */
.cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  background-color: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  margin-bottom: 20px;
  overflow: hidden;
}

.card {
  padding: 18px 24px;
  display: flex;
  flex-direction: column-reverse;
  gap: 4px;
}

.card + .card {
  border-left: 1px solid var(--border);
}

.card .num {
  font-size: 28px;
  font-weight: 600;
  line-height: 1.15;
  letter-spacing: -0.03em;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}

.card .label {
  font-size: var(--text-sm);
  font-weight: 500;
  color: var(--text-secondary);
}

/* ── Unified Architectural Sheet (Hairline Sections, Zero Nested Card Cages) ── */
.console-sheet {
  background-color: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
}

.section {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  gap: 28px;
  padding: 24px 28px;
  align-items: start;
}

.section + .section {
  border-top: 1px solid var(--border);
}

.section-head {
  min-width: 0;
}

.section-head h2 {
  font-size: var(--text-heading);
  font-weight: 600;
  line-height: 1.35;
  letter-spacing: -0.015em;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.section-desc {
  font-size: var(--text-sm);
  line-height: 1.55;
  color: var(--text-secondary);
  margin-top: 8px;
  max-width: 34ch;
}

.section-body {
  min-width: 0;
}

.row {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.row + .row {
  margin-top: 12px;
}

/* ── Form Controls ── */
.field-input,
select,
input[type="text"],
input[type="password"],
input[type="search"] {
  background-color: var(--bg-canvas);
  border: 1px solid var(--border-strong);
  color: var(--text-primary);
  padding: 7px 12px;
  border-radius: var(--radius-sm);
  font-size: var(--text-body);
  line-height: 1.4;
  min-height: 36px;
  outline: none;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease), background-color var(--dur) var(--ease);
}

.field-input::placeholder,
input::placeholder,
textarea::placeholder {
  color: var(--text-muted);
}

select:focus,
input[type="text"]:focus,
input[type="password"]:focus,
input[type="search"]:focus,
textarea:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
  background-color: var(--bg-surface);
}

/* ── Buttons (Single Primary Hierarchy, Explicit Transitions) ── */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 15px;
  min-height: 36px;
  border-radius: var(--radius-sm);
  font-size: var(--text-body);
  font-weight: 500;
  line-height: 1.3;
  cursor: pointer;
  border: 1px solid transparent;
  white-space: nowrap;
  text-decoration: none;
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease), border-color var(--dur) var(--ease), opacity var(--dur) var(--ease);
}

.btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.btn-primary {
  background-color: var(--accent);
  color: var(--on-accent);
  border-color: var(--accent);
}

.btn-primary:hover:not(:disabled) {
  background-color: var(--accent-hover);
  border-color: var(--accent-hover);
  color: var(--on-accent);
}

.btn-danger {
  background-color: var(--err);
  color: var(--on-err);
  border-color: var(--err);
}

.btn-danger:hover:not(:disabled) {
  opacity: 0.9;
  color: var(--on-err);
}

.btn-success {
  background-color: var(--ok);
  color: var(--on-ok);
  border-color: var(--ok);
}

.btn-success:hover:not(:disabled) {
  opacity: 0.92;
  color: var(--on-ok);
}

.btn-outline {
  background-color: var(--bg-surface);
  color: var(--text-primary);
  border-color: var(--border-strong);
}

.btn-outline:hover:not(:disabled) {
  background-color: var(--bg-subtle);
  border-color: var(--text-muted);
  color: var(--text-primary);
}

.btn-ghost {
  background-color: transparent;
  color: var(--text-secondary);
  border-color: transparent;
  padding: 7px 10px;
}

.btn-ghost:hover:not(:disabled) {
  background-color: var(--bg-subtle);
  color: var(--text-primary);
}

.btn-ghost-danger {
  background-color: transparent;
  color: var(--text-secondary);
  border-color: transparent;
  padding: 7px 10px;
}

.btn-ghost-danger:hover:not(:disabled) {
  background-color: var(--err-soft);
  color: var(--err);
}

.btn-sm {
  padding: 5px 12px;
  min-height: 32px;
  font-size: var(--text-sm);
}

/* ── Live Operational Status (Clean Inline Typographic Indicator) ── */
.status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--text-sm);
  font-weight: 500;
  line-height: 1.3;
  letter-spacing: 0;
  color: var(--text-muted);
}

.status::before {
  content: '';
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background-color: var(--text-muted);
  flex-shrink: 0;
}

.status-idle { color: var(--text-muted); }
.status-idle::before { background-color: var(--text-muted); }

.status-running { color: var(--warn); }
.status-running::before {
  background-color: var(--warn);
  animation: statusPulse 1.8s ease-in-out infinite;
}

.status-completed { color: var(--ok); }
.status-completed::before { background-color: var(--ok); }

.status-failed { color: var(--err); }
.status-failed::before { background-color: var(--err); }

@keyframes statusPulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.38; }
}

/* ── Segmented Toggle (增量/全量 & JSONL/JSON) ── */
.segmented {
  display: inline-flex;
  padding: 3px;
  border-radius: var(--radius-sm);
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
}

.segmented input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
  pointer-events: none;
}

.segmented label {
  padding: 4px 14px;
  min-height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  font-size: var(--text-body);
  font-weight: 500;
  color: var(--text-secondary);
  cursor: pointer;
  user-select: none;
  transition: background-color var(--dur) var(--ease), color var(--dur) var(--ease);
}

.segmented label:hover {
  color: var(--text-primary);
}

.segmented input:checked + label {
  background-color: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}

.segmented input:focus-visible + label {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

/* ── Switch Control ── */
.switch-row {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  user-select: none;
  font-size: var(--text-body);
  color: var(--text-primary);
}

.switch {
  position: relative;
  display: inline-block;
  width: 40px;
  height: 22px;
  flex-shrink: 0;
  cursor: pointer;
}

.switch input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.switch .slider {
  position: absolute;
  inset: 0;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border-strong);
  border-radius: 999px;
  transition: background-color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}

.switch .slider::before {
  content: '';
  position: absolute;
  left: 2px;
  top: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background-color: var(--text-secondary);
  transition: transform var(--dur) var(--ease), background-color var(--dur) var(--ease);
}

.switch input:checked + .slider {
  background-color: var(--accent);
  border-color: var(--accent);
}

.switch input:checked + .slider::before {
  transform: translateX(18px);
  background-color: var(--on-accent);
}

.switch input:focus-visible + .slider {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* ── Meta & Helper Text ── */
.meta {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}

.meta:empty {
  display: none;
}

.meta-top {
  margin-top: 10px;
}

/* ── Inline Error Banner ── */
.inline-error {
  margin-top: 12px;
  padding: 10px 12px;
  background-color: var(--err-soft);
  border: 1px solid var(--err);
  color: var(--err);
  border-radius: var(--radius-sm);
  font-size: var(--text-sm);
  line-height: 1.45;
}

/* ── Monospace Live Log Terminal ── */
.log-box {
  background-color: var(--bg-canvas);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 12px 14px;
  margin-top: 14px;
  max-height: 220px;
  overflow-y: auto;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  line-height: 1.6;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-word;
  display: none;
}

.log-box.show {
  display: block;
}

/* ── Cookie Import Panel (Hairline Divider, Not a Nested Card) ── */
.cookie-import-area {
  display: none;
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
}

.cookie-import-area.show {
  display: block;
}

.cookie-import-hint {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  line-height: 1.65;
  margin-bottom: 12px;
}

.cookie-import-hint ol {
  padding-left: 20px;
  margin: 0 0 8px;
}

.cookie-import-hint li + li {
  margin-top: 2px;
}

.cookie-import-hint code {
  background-color: var(--bg-subtle);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: var(--text-sm);
  font-family: var(--font-mono);
  color: var(--text-primary);
}

.cookie-import-area textarea {
  width: 100%;
  min-height: 104px;
  background-color: var(--bg-canvas);
  border: 1px solid var(--border-strong);
  color: var(--text-primary);
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  line-height: 1.5;
  resize: vertical;
  outline: none;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}

.cookie-import-feedback {
  margin-top: 8px;
  font-size: var(--text-sm);
  min-height: 20px;
}

.cookie-import-feedback.success { color: var(--ok); }
.cookie-import-feedback.error { color: var(--err); }

/* ── Remote QR Login Canvas ── */
.login-screenshot {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  position: relative;
  user-select: none;
}

.screenshot-hint {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  margin-bottom: 10px;
}

.screenshot-stage {
  background-color: var(--bg-canvas);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
  text-align: center;
}

.screenshot-stage img {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
  cursor: crosshair;
}

.screenshot-keys {
  display: flex;
  gap: 8px;
  margin-top: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.screenshot-keys input[type="text"] {
  flex: 1 1 200px;
  min-width: 0;
}

/* ── Conversation Picker ── */
.conv-picker {
  margin-top: 14px;
}

.conv-list-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.conv-toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1 1 200px;
  min-width: 0;
}

.conv-filter-input {
  width: 100%;
  max-width: 240px;
  min-height: 32px;
  padding: 4px 10px;
  font-size: var(--text-sm);
}

.conv-toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-variant-numeric: tabular-nums;
}

.conv-toolbar-right a {
  color: var(--text-secondary);
  font-weight: 500;
}

.conv-toolbar-right a:hover {
  color: var(--accent);
}

.conv-toolbar-right .sep {
  color: var(--border-strong);
}

.conv-count-readout {
  color: var(--text-primary);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.conv-list-box {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 4px 10px;
  max-height: 224px;
  overflow-y: auto;
  padding: 10px;
  background-color: var(--bg-canvas);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.conv-check {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-body);
  color: var(--text-primary);
  cursor: pointer;
  padding: 5px 6px;
  border-radius: 4px;
  min-width: 0;
  transition: background-color var(--dur) var(--ease);
}

.conv-check:hover {
  background-color: var(--bg-hover);
}

.conv-check span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.conv-check input[type="checkbox"] {
  width: 15px;
  height: 15px;
  accent-color: var(--accent);
  cursor: pointer;
  flex-shrink: 0;
}

.conv-list-empty {
  padding: 18px 12px;
  text-align: center;
  font-size: var(--text-sm);
  color: var(--text-muted);
  grid-column: 1 / -1;
}

/* ── Schedule & Cron Inputs ── */
.schedule-controls {
  display: flex;
  align-items: flex-end;
  gap: 14px;
  flex-wrap: wrap;
}

.schedule-enable-wrap {
  display: flex;
  align-items: center;
  min-height: 36px;
}

.cron-grid {
  display: grid;
  grid-template-columns: repeat(5, 56px);
  gap: 6px;
}

.cron-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.cron-field-label {
  font-size: var(--text-sm);
  color: var(--text-muted);
  text-align: center;
}

.cron-input {
  width: 100%;
  text-align: center;
  padding: 7px 4px;
  font-family: var(--font-mono);
  font-size: var(--text-body);
  font-variant-numeric: tabular-nums;
}

.preset-row {
  margin-top: 10px;
  display: flex;
  align-items: center;
  gap: 6px 14px;
  flex-wrap: wrap;
  font-size: var(--text-sm);
  color: var(--text-muted);
}

.cron-preset {
  background: none;
  border: none;
  padding: 2px 0;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  cursor: pointer;
  text-decoration: underline;
  text-decoration-color: var(--border-strong);
  text-underline-offset: 3px;
  transition: color var(--dur) var(--ease), text-decoration-color var(--dur) var(--ease);
}

.cron-preset:hover {
  color: var(--accent);
  text-decoration-color: var(--accent);
}

/* ── Media Backfill Hairline Sub-Rows ── */
.media-stack {
  display: flex;
  flex-direction: column;
}

.media-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 14px 0;
}

.media-row:first-child {
  padding-top: 0;
}

.media-row:last-child {
  padding-bottom: 0;
}

.media-row + .media-row {
  border-top: 1px solid var(--border);
}

.media-row-info {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  flex: 1 1 220px;
}

.media-row-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.media-row-title {
  font-size: var(--text-body);
  font-weight: 500;
  color: var(--text-primary);
}

/* ── Inline Input + Actions Row (Password / Notify) ── */
.input-action-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.input-action-row input[type="password"] {
  flex: 1 1 220px;
  min-width: 0;
}

/* ── Quiet Footer ── */
.panel-footer {
  margin-top: 20px;
  padding: 0 4px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  font-size: var(--text-sm);
  color: var(--text-muted);
}

/* ── Scrollbar Styling ── */
.log-box::-webkit-scrollbar,
.conv-list-box::-webkit-scrollbar {
  width: 6px;
}

.log-box::-webkit-scrollbar-thumb,
.conv-list-box::-webkit-scrollbar-thumb {
  background-color: var(--border-strong);
  border-radius: 3px;
}

/* ── Responsive: Tablet & Mobile (390x844 safe, zero overflow) ── */
@media (max-width: 820px) {
  .section {
    grid-template-columns: 1fr;
    gap: 16px;
    padding: 20px 18px;
  }
  .section-desc {
    max-width: none;
  }
}

@media (max-width: 720px) {
  .masthead-inner {
    padding: 10px 16px;
    min-height: auto;
    display: grid;
    grid-template-columns: 1fr auto;
    align-items: center;
    row-gap: 8px;
    column-gap: 10px;
  }
  .masthead-left {
    grid-column: 1;
    grid-row: 1;
  }
  .brand-divider,
  .brand-section {
    display: none;
  }
  .masthead-right {
    display: contents;
  }
  .viewer-btn {
    grid-column: 2;
    grid-row: 1;
    justify-self: end;
    padding: 5px 10px;
    font-size: var(--text-sm);
  }
  .masthead-utility {
    grid-column: 1 / -1;
    grid-row: 2;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding-top: 8px;
    border-top: 1px solid var(--border);
  }
  .masthead-utility-right {
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }
  .container {
    padding: 16px 14px 44px;
  }
  .card {
    padding: 14px 12px;
  }
  .card .num {
    font-size: 22px;
  }
  .cron-grid {
    grid-template-columns: repeat(5, minmax(0, 1fr));
    width: 100%;
  }
  .schedule-controls {
    align-items: stretch;
  }
  .conv-filter-input {
    max-width: none;
  }
}

@media (max-width: 480px) {
  .conv-list-box {
    grid-template-columns: 1fr;
  }
  .input-action-row input[type="password"] {
    flex: 1 1 100%;
  }
  .masthead-status {
    padding-left: 0;
  }
}

/* ── Reduced Motion Support ── */
@media (prefers-reduced-motion: reduce) {
  html {
    scroll-behavior: auto;
  }
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
</head>
<body>
<div id="loginOverlay" class="login-overlay" style="display:none;">
  <div class="login-card">
    <div class="login-card-brand">Douyin Chat Turbo</div>
    <h2 data-i18n="panelTitle">控制面板</h2>
    <p data-i18n="enterPasswordPrompt">请输入访问密码</p>
    <input id="panelPwInput" class="field-input" type="password" data-i18n-placeholder="password" placeholder="密码" onkeydown="if(event.key==='Enter')panelLogin()">
    <button type="button" class="btn btn-primary" onclick="panelLogin()" data-i18n="loginBtn">登录</button>
    <div id="panelLoginErr" class="login-err"></div>
  </div>
</div>

<div id="mainContainer" style="display:none;">
  <header class="masthead">
    <div class="masthead-inner">
      <div class="masthead-left">
        <a href="/panel" class="brand-wordmark">Douyin Chat Turbo</a>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-section" data-i18n="panelTitle">控制面板</span>
      </div>
      <div class="masthead-right">
        <a href="/" class="viewer-btn">
          <span data-i18n="chatViewer">聊天浏览</span>
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path d="M6 3.5L10.5 8L6 12.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </a>
        <div class="masthead-utility">
          <a href="#loginSection" class="masthead-status" id="headerLoginLink">
            <span class="status-dot is-warn" id="headerLoginDot" aria-hidden="true"></span>
            <span id="headerLoginText" data-i18n="checking">检测中</span>
          </a>
          <div class="masthead-utility-right">
            <div class="theme-switcher" role="group" aria-label="Theme">
              <button type="button" class="theme-dot active" data-t="light" title="建筑白 / Light" aria-label="建筑白" aria-pressed="true" onclick="setTheme('light')"></button>
              <button type="button" class="theme-dot" data-t="dark" title="炭墨深色 / Dark" aria-label="炭墨深色" aria-pressed="false" onclick="setTheme('dark')"></button>
              <button type="button" class="theme-dot" data-t="slate" title="静谧海 / Slate" aria-label="静谧海" aria-pressed="false" onclick="setTheme('slate')"></button>
              <button type="button" class="theme-dot" data-t="parchment" title="暖羊皮 / Parchment" aria-label="暖羊皮" aria-pressed="false" onclick="setTheme('parchment')"></button>
            </div>
            <div class="lang-switcher" role="group" aria-label="Language">
              <button type="button" data-lang="zh" onclick="setLang('zh')">中</button>
              <button type="button" data-lang="en" onclick="setLang('en')">EN</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </header>

  <main class="container">
    <!-- Live KPI Summary Rail -->
    <div class="cards" aria-label="Archive statistics">
      <div class="card">
        <div class="num" id="convCount">-</div>
        <div class="label" data-i18n="statConversations">会话</div>
      </div>
      <div class="card">
        <div class="num" id="msgCount">-</div>
        <div class="label" data-i18n="statMessages">消息</div>
      </div>
      <div class="card">
        <div class="num" id="userCount">-</div>
        <div class="label" data-i18n="statUsers">用户</div>
      </div>
    </div>

    <div class="console-sheet">
      <!-- Account Login -->
      <section class="section" id="loginSection">
        <div class="section-head">
          <h2>
            <span data-i18n="loginTitle">账号登录</span>
            <span class="status status-idle" id="loginStatus" data-i18n="checking">检测中</span>
          </h2>
          <div id="loginInfo" class="section-desc"></div>
        </div>
        <div class="section-body">
          <div class="row">
            <button type="button" class="btn btn-primary" id="loginBtn" onclick="startLogin()" data-i18n="scanQr">扫码登录</button>
            <button type="button" class="btn btn-danger" id="loginCancelBtn" onclick="cancelLogin()" style="display:none" data-i18n="cancel">取消</button>
            <button type="button" class="btn btn-outline" onclick="toggleCookieImport()" data-i18n="importCookie">导入 Cookie</button>
            <button type="button" class="btn btn-ghost-danger" onclick="clearLogin()" data-i18n="clearSession">清除会话</button>
          </div>

          <div id="cookieImportArea" class="cookie-import-area">
            <div class="cookie-import-hint" id="cookieImportHint"></div>
            <textarea id="cookieInput" data-i18n-placeholder="cookiePlaceholder" placeholder="粘贴 Cookie 内容..."></textarea>
            <div class="row" style="margin-top:10px;">
              <button type="button" class="btn btn-primary btn-sm" id="cookieImportBtn" onclick="importCookie()" data-i18n="importBtn">导入</button>
              <button type="button" class="btn btn-outline btn-sm" onclick="toggleCookieImport()" data-i18n="cancel">取消</button>
            </div>
            <div class="cookie-import-feedback" id="cookieImportFeedback"></div>
          </div>

          <div id="loginScreenshot" class="login-screenshot" style="display:none;">
            <div class="screenshot-hint" data-i18n="clickScreenshotHint">点击截图可直接操作远端浏览器，下方输入框回车发送文字。</div>
            <div class="screenshot-stage">
              <img id="loginImg" alt="Remote login viewport"
                   onmousedown="imgMouseDown(event)" onmousemove="imgMouseMove(event)" onmouseup="imgMouseUp(event)"
                   ondragstart="return false" />
            </div>
            <div class="screenshot-keys">
              <input type="text" id="loginKeyInput" data-i18n-placeholder="typeAndEnter" placeholder="输入文字后回车发送..."
                     onkeydown="loginKeyDown(event)" autocomplete="off" />
              <button type="button" class="btn btn-outline btn-sm" onclick="sendLoginKey('Backspace')">Backspace</button>
              <button type="button" class="btn btn-outline btn-sm" onclick="sendLoginKey('Tab')">Tab</button>
              <button type="button" class="btn btn-outline btn-sm" onclick="sendLoginKey('Enter')">Enter</button>
            </div>
          </div>
        </div>
      </section>

      <!-- Conversation Directory -->
      <section class="section" id="discoverSection">
        <div class="section-head">
          <h2>
            <span data-i18n="convListTitle">会话列表</span>
            <span class="status status-idle" id="discoverStatus" data-i18n="idle">闲置</span>
          </h2>
          <p class="section-desc" id="discoverHint" data-i18n="convListHint">从抖音拉取最新会话目录，随后在下方采集、定时与导出中勾选目标会话。</p>
        </div>
        <div class="section-body">
          <div class="row">
            <button type="button" class="btn btn-primary" id="refreshConvsBtn" onclick="refreshConvs()" data-i18n="refreshConvList">刷新会话列表</button>
            <button type="button" class="btn btn-danger" id="stopRefreshBtn" onclick="stopRefreshConvs()" style="display:none" data-i18n="cancel">取消</button>
            <span class="meta" id="discoverMeta"></span>
          </div>
          <div id="refreshError" class="inline-error" style="display:none;"></div>
          <div class="log-box" id="discoverLog"></div>
        </div>
      </section>

      <!-- Message Scraper -->
      <section class="section" id="scrapeSection">
        <div class="section-head">
          <h2>
            <span data-i18n="scraperTitle">消息采集</span>
            <span class="status status-idle" id="scrapeStatus" data-i18n="idle">闲置</span>
          </h2>
          <p class="section-desc" data-i18n="scraperDesc">增量模式仅拉取新消息，全量模式重新同步选定会话的完整历史。</p>
          <div class="meta meta-top" id="scrapeTime"></div>
        </div>
        <div class="section-body">
          <div class="row">
            <div class="segmented" role="radiogroup" aria-label="Scrape mode">
              <input type="radio" name="mode" id="modeIncr" value="incremental" checked>
              <label for="modeIncr" data-i18n="incremental">增量</label>
              <input type="radio" name="mode" id="modeFull" value="full">
              <label for="modeFull" data-i18n="full">全量</label>
            </div>
            <button type="button" class="btn btn-primary" id="scrapeBtn" onclick="startScrape()" data-i18n="start">开始采集</button>
            <button type="button" class="btn btn-danger" id="stopBtn" onclick="stopScrape()" style="display:none" data-i18n="stop">停止</button>
          </div>
          <div class="conv-picker">
            <div class="conv-list-toolbar">
              <div class="conv-toolbar-left">
                <input type="search" id="scrapeConvFilter" class="conv-filter-input" data-i18n-placeholder="filterConvsPlaceholder" placeholder="筛选会话名称..." oninput="onConvFilterInput('scrape', this.value)">
              </div>
              <div class="conv-toolbar-right">
                <span data-i18n="selectConvsLabel">已选</span>
                <span class="conv-count-readout" id="scrapeConvCount">0 / 0</span>
                <span class="sep">·</span>
                <a href="#" onclick="selectAllConvs('scrape',true);return false;" data-i18n="selectAll">全选</a>
                <span class="sep">·</span>
                <a href="#" onclick="selectAllConvs('scrape',false);return false;" data-i18n="selectNone">清空</a>
              </div>
            </div>
            <div class="conv-list-box" id="scrapeConvList"></div>
          </div>
          <div class="log-box" id="scrapeLog"></div>
        </div>
      </section>

      <!-- Scheduled Sync -->
      <section class="section" id="scheduleSection">
        <div class="section-head">
          <h2><span data-i18n="scheduleTitle">定时任务</span></h2>
          <p class="section-desc" data-i18n="scheduleDesc">按 Cron 计划在后台自动执行采集，留空勾选列表将同步全部会话。</p>
          <div class="meta meta-top" id="scheduleMeta"></div>
        </div>
        <div class="section-body">
          <div class="schedule-controls">
            <div class="schedule-enable-wrap">
              <label class="switch-row">
                <span class="switch">
                  <input type="checkbox" id="scheduleEnabled" onchange="markCronDirty()">
                  <span class="slider"></span>
                </span>
                <span data-i18n="scheduleEnableLabel">启用</span>
              </label>
            </div>
            <div class="cron-grid" aria-label="Cron expression">
              <div class="cron-field">
                <span class="cron-field-label" data-i18n="cronLabelMin">分</span>
                <input type="text" class="cron-input" id="cronMin" value="0" placeholder="0" oninput="markCronDirty()">
              </div>
              <div class="cron-field">
                <span class="cron-field-label" data-i18n="cronLabelHour">时</span>
                <input type="text" class="cron-input" id="cronHour" value="0" placeholder="0" oninput="markCronDirty()">
              </div>
              <div class="cron-field">
                <span class="cron-field-label" data-i18n="cronLabelDay">日</span>
                <input type="text" class="cron-input" id="cronDay" value="*" placeholder="*" oninput="markCronDirty()">
              </div>
              <div class="cron-field">
                <span class="cron-field-label" data-i18n="cronLabelMonth">月</span>
                <input type="text" class="cron-input" id="cronMonth" value="*" placeholder="*" oninput="markCronDirty()">
              </div>
              <div class="cron-field">
                <span class="cron-field-label" data-i18n="cronLabelDow">周</span>
                <input type="text" class="cron-input" id="cronDow" value="*" placeholder="*" oninput="markCronDirty()">
              </div>
            </div>
            <button type="button" class="btn btn-primary" onclick="updateSchedule()" data-i18n="apply">应用</button>
          </div>
          <div class="preset-row">
            <span data-i18n="cronPresetLabel">常用周期：</span>
            <button type="button" class="cron-preset" onclick="setCron('0 0 * * *')" data-i18n="cronMidnight">每天 00:00</button>
            <button type="button" class="cron-preset" onclick="setCron('0 */6 * * *')" data-i18n="cron6h">每 6 小时</button>
            <button type="button" class="cron-preset" onclick="setCron('0 8,20 * * *')" data-i18n="cron8am8pm">每天 8 点与 20 点</button>
            <button type="button" class="cron-preset" onclick="setCron('30 2 * * 1')" data-i18n="cronMon">周一 02:30</button>
          </div>
          <div class="conv-picker">
            <div class="conv-list-toolbar">
              <div class="conv-toolbar-left">
                <input type="search" id="scheduleConvFilter" class="conv-filter-input" data-i18n-placeholder="filterConvsPlaceholder" placeholder="筛选会话名称..." oninput="onConvFilterInput('schedule', this.value)">
              </div>
              <div class="conv-toolbar-right">
                <span data-i18n="selectConvsLabel">已选</span>
                <span class="conv-count-readout" id="scheduleConvCount">0 / 0</span>
                <span class="sep">·</span>
                <a href="#" onclick="selectAllConvs('schedule',true);return false;" data-i18n="selectAll">全选</a>
                <span class="sep">·</span>
                <a href="#" onclick="selectAllConvs('schedule',false);return false;" data-i18n="selectNone">清空</a>
              </div>
            </div>
            <div class="conv-list-box" id="scheduleConvList"></div>
          </div>
        </div>
      </section>

      <!-- ChatLab Export -->
      <section class="section" id="exportSection">
        <div class="section-head">
          <h2>
            <span data-i18n="exportTitle">数据导出</span>
            <span class="status status-idle" id="exportStatus" data-i18n="idle">闲置</span>
          </h2>
          <p class="section-desc" data-i18n="exportDesc">按 ChatLab 标准格式导出聊天记录，支持单会话文件或多会话压缩包下载。</p>
          <div class="meta meta-top" id="exportMsg"></div>
        </div>
        <div class="section-body">
          <div class="row">
            <div class="segmented" role="radiogroup" aria-label="Export format">
              <input type="radio" name="exportFmt" id="exportFmtJsonl" value="jsonl" checked onchange="setExportFormat('jsonl')">
              <label for="exportFmtJsonl">JSONL</label>
              <input type="radio" name="exportFmt" id="exportFmtJson" value="json" onchange="setExportFormat('json')">
              <label for="exportFmtJson">JSON</label>
            </div>
            <input type="hidden" id="exportFormat" value="jsonl">
            <button type="button" class="btn btn-primary" id="exportBtn" onclick="startExport()" data-i18n="exportBtn">开始导出</button>
            <a class="btn btn-success" id="downloadBtn" style="display:none" href="/panel/api/export/download" data-i18n="download">下载文件</a>
          </div>
          <div class="conv-picker">
            <div class="conv-list-toolbar">
              <div class="conv-toolbar-left">
                <input type="search" id="exportConvFilter" class="conv-filter-input" data-i18n-placeholder="filterConvsPlaceholder" placeholder="筛选会话名称..." oninput="onConvFilterInput('export', this.value)">
              </div>
              <div class="conv-toolbar-right">
                <span data-i18n="selectConvsLabel">已选</span>
                <span class="conv-count-readout" id="exportConvCount">0 / 0</span>
                <span class="sep">·</span>
                <a href="#" onclick="selectAllConvs('export',true);return false;" data-i18n="selectAll">全选</a>
                <span class="sep">·</span>
                <a href="#" onclick="selectAllConvs('export',false);return false;" data-i18n="selectNone">清空</a>
              </div>
            </div>
            <div class="conv-list-box" id="exportConvList"></div>
          </div>
        </div>
      </section>

      <!-- Media Local Storage & Backfill -->
      <section class="section" id="mediaSection">
        <div class="section-head">
          <h2><span data-i18n="mediaTitle">媒体本地化</span></h2>
          <p class="section-desc" data-i18n="mediaDesc">将图片、表情包与视频持久化保存到本地，避免抖音 CDN 链接过期后无法查看。</p>
        </div>
        <div class="section-body">
          <div class="media-stack">
            <div class="media-row">
              <label class="switch-row">
                <span class="switch">
                  <input type="checkbox" id="downloadImagesToggle" onchange="toggleDownloadImages()">
                  <span class="slider"></span>
                </span>
                <span data-i18n="autoDownloadNew">新采集消息自动下载图片到本地</span>
              </label>
            </div>

            <div class="media-row">
              <div class="media-row-info">
                <div class="media-row-head">
                  <span class="media-row-title" data-i18n="imageBackfillTitle">历史图片回填</span>
                  <span class="status status-idle" id="backfillStatus" data-i18n="idle">闲置</span>
                </div>
                <div class="meta" id="backfillMsg"></div>
              </div>
              <button type="button" class="btn btn-outline" id="backfillBtn" onclick="startBackfill()" data-i18n="backfillBtn">下载历史图片</button>
            </div>

            <div class="media-row">
              <div class="media-row-info">
                <div class="media-row-head">
                  <span class="media-row-title" data-i18n="videoBackfillTitle">历史视频回填</span>
                  <span class="status status-idle" id="videoBackfillStatus" data-i18n="idle">闲置</span>
                  <span class="meta" id="videoPendingCount"></span>
                </div>
                <div class="meta" id="videoBackfillMsg"></div>
              </div>
              <button type="button" class="btn btn-outline" id="videoBackfillBtn" onclick="startVideoBackfill()" data-i18n="videoBackfillBtn">下载历史视频</button>
            </div>
          </div>
        </div>
      </section>

      <!-- Access Password -->
      <section class="section" id="passwordSection">
        <div class="section-head">
          <h2><span data-i18n="passwordTitle">访问密码</span></h2>
          <p class="section-desc" data-i18n="passwordDesc">为聊天浏览与控制面板设置统一访问密码，留空清除即可恢复公开访问。</p>
          <div class="meta meta-top" id="pwStatus"></div>
        </div>
        <div class="section-body">
          <div class="input-action-row">
            <input type="password" id="pwInput" data-i18n-placeholder="enterPassword" placeholder="输入新密码">
            <button type="button" class="btn btn-primary" onclick="setPassword()" data-i18n="setBtn">设置</button>
            <button type="button" class="btn btn-ghost" onclick="clearPassword()" data-i18n="clearBtn">清除</button>
          </div>
        </div>
      </section>

      <!-- Failure Notifications -->
      <section class="section" id="notifySection">
        <div class="section-head">
          <h2><span data-i18n="notifyTitle">异常通知</span></h2>
          <p class="section-desc">
            <span data-i18n="notifyDesc">采集失败时通过 Server酱 推送到微信。</span>
            <a href="https://sct.ftqq.com" target="_blank" rel="noopener">sct.ftqq.com</a>
          </p>
          <div class="meta meta-top" id="notifyStatus"></div>
        </div>
        <div class="section-body">
          <div class="input-action-row">
            <input type="password" id="notifyKeyInput" data-i18n-placeholder="notifyPlaceholder" placeholder="SCT... SendKey">
            <button type="button" class="btn btn-primary" onclick="saveNotifyKey()" data-i18n="setBtn">设置</button>
            <button type="button" class="btn btn-outline" onclick="testNotify()" data-i18n="notifyTestBtn">测试</button>
            <button type="button" class="btn btn-ghost" onclick="clearNotifyKey()" data-i18n="clearBtn">清除</button>
          </div>
        </div>
      </section>
    </div>

    <footer class="panel-footer">
      <span>Douyin Chat Turbo</span>
      <span data-i18n="footerPrivacy">纯本地运行，所有聊天数据仅保存在本机</span>
    </footer>
  </main>
</div>

<script>
/* ── i18n ── */
const T = {
  zh: {
    appTitle: 'Douyin Chat Turbo',
    chatViewer: '聊天浏览',
    panelTitle: '控制面板',
    enterPasswordPrompt: '请输入访问密码',
    password: '密码',
    loginBtn: '登录',
    statConversations: '会话',
    statMessages: '消息',
    statUsers: '用户',
    loginTitle: '账号登录',
    scanQr: '扫码登录',
    cancel: '取消',
    clearSession: '清除会话',
    clickScreenshotHint: '点击截图可直接操作远端浏览器，下方输入框回车发送文字。',
    typeAndEnter: '输入文字后回车发送...',
    convListTitle: '会话列表',
    refreshConvList: '刷新会话列表',
    convListHint: '从抖音拉取最新会话目录，随后在下方采集、定时与导出中勾选目标会话。',
    scraperTitle: '消息采集',
    scraperDesc: '增量模式仅拉取新消息，全量模式重新同步选定会话的完整历史。',
    incremental: '增量',
    full: '全量',
    start: '开始采集',
    stop: '停止',
    selectConvsLabel: '已选',
    filterConvsPlaceholder: '筛选会话名称...',
    selectAll: '全选',
    selectNone: '清空',
    scheduleTitle: '定时任务',
    scheduleDesc: '按 Cron 计划在后台自动执行采集，留空勾选列表将同步全部会话。',
    scheduleEnableLabel: '启用',
    apply: '应用',
    cronLabelMin: '分',
    cronLabelHour: '时',
    cronLabelDay: '日',
    cronLabelMonth: '月',
    cronLabelDow: '周',
    cronPresetLabel: '常用周期：',
    cronMidnight: '每天 00:00',
    cron6h: '每 6 小时',
    cron8am8pm: '每天 8 点与 20 点',
    cronMon: '周一 02:30',
    exportTitle: '数据导出',
    exportDesc: '按 ChatLab 标准格式导出聊天记录，支持单会话文件或多会话压缩包下载。',
    exportBtn: '开始导出',
    download: '下载文件',
    passwordTitle: '访问密码',
    passwordDesc: '为聊天浏览与控制面板设置统一访问密码，留空清除即可恢复公开访问。',
    enterPassword: '输入新密码',
    setBtn: '设置',
    clearBtn: '清除',
    idle: '闲置',
    running: '进行中',
    completed: '已完成',
    failed: '失败',
    checking: '检测中',
    loginBadgeOk: '已登录',
    loginBadgeExpired: '登录过期',
    loginBadgeNone: '未登录',
    loginActive: '登录会话有效，可直接刷新会话目录或启动采集。',
    loginExpired: '登录已过期，请重新扫码或导入 Cookie。',
    loginNoProfile: '尚未登录，请扫码登录或导入浏览器 Cookie。',
    sessionCleared: '已清除本地登录会话。',
    clearLoginConfirm: '确定清除登录会话？清除后需要重新扫码或导入 Cookie。',
    passwordSet: '密码已设置',
    passwordEmpty: '请输入密码',
    noPasswordSet: '当前未设置密码（本地公开访问）',
    passwordIsSet: '已启用密码保护',
    notifyTitle: '异常通知',
    notifyDesc: '采集失败时通过 Server酱 推送到微信。',
    notifyPlaceholder: 'SCT... SendKey',
    notifyTestBtn: '测试',
    notifyKeySet: '已配置 SendKey',
    notifyKeyEmpty: '未配置 SendKey',
    notifyKeyMissing: '请先粘贴 SendKey',
    startedAt: '开始：',
    finishedAt: '完成：',
    noOutput: '(无输出)',
    nextRun: '下次运行：',
    noConvsDiscovered: '尚未拉取会话目录，请先点击上方“刷新会话列表”。',
    noConvsMatched: '未找到匹配的会话。',
    waitingScan: '等待扫码',
    startingLogin: '正在启动',
    error: '错误',
    convsCount: (n, tot) => n + ' / ' + tot,
    discoveredAt: (t) => '最近刷新：' + t,
    discovered: (n) => '发现 ' + n + ' 个会话',
    confirmMultiExport: (n) => '将导出 ' + n + ' 个会话并打包为 zip，是否继续？',
    mediaTitle: '媒体本地化',
    mediaDesc: '将图片、表情包与视频持久化保存到本地，避免抖音 CDN 链接过期后无法查看。',
    autoDownloadNew: '新采集消息自动下载图片到本地',
    imageBackfillTitle: '历史图片回填',
    backfillBtn: '下载历史图片',
    backfillRunning: (done, total) => '下载中：' + done + ' / ' + total,
    backfillDone: (ok, fail) => '完成：成功 ' + ok + '，失败 ' + fail,
    videoBackfillTitle: '历史视频回填',
    videoBackfillBtn: '下载历史视频',
    videoBackfillRunning: (ok, fail, skip, total) => `下载中：成功 ${ok}，失败 ${fail}，跳过 ${skip} / ${total}`,
    videoBackfillDone: (ok, fail, skip) => `完成：成功 ${ok}，失败 ${fail}，跳过 ${skip}`,
    videoPendingTxt: (n) => `待下载 ${n} 条`,
    importCookie: '导入 Cookie',
    importBtn: '导入',
    cookiePlaceholder: '粘贴 Cookie（JSON 数组或 key=value; 格式）...',
    cookieHintHtml: '<ol><li>在浏览器中打开 <code>douyin.com</code> 并确保处于<strong>已登录</strong>状态</li><li>按 <code>F12</code> 打开开发者工具，切换到 <strong>Application</strong>（应用）面板</li><li>左侧展开 <strong>Cookies</strong>，选择 <code>https://www.douyin.com</code></li><li>右键表格选择 <strong>Copy all cookies</strong>，或在 Console 中复制 <code>document.cookie</code></li></ol><div><strong>注意：</strong>内容必须包含 <code>sessionid</code>，否则导入无效。</div>',
    cookieImportSuccess: (n) => '成功导入 ' + n + ' 个 Cookie，登录状态已更新',
    cookieImportFailed: '导入失败',
    loginFailed: '登录失败',
    wrongPassword: '密码错误',
    refreshFailed: '刷新失败',
    footerPrivacy: '纯本地运行，所有聊天数据仅保存在本机',
  },
  en: {
    appTitle: 'Douyin Chat Turbo',
    chatViewer: 'Chat Viewer',
    panelTitle: 'Control Panel',
    enterPasswordPrompt: 'Enter access password',
    password: 'Password',
    loginBtn: 'Sign in',
    statConversations: 'Conversations',
    statMessages: 'Messages',
    statUsers: 'Users',
    loginTitle: 'Account Login',
    scanQr: 'Scan QR Login',
    cancel: 'Cancel',
    clearSession: 'Clear Session',
    clickScreenshotHint: 'Click the viewport to interact with the remote browser. Type below and press Enter to send text.',
    typeAndEnter: 'Type here and press Enter to send...',
    convListTitle: 'Conversations',
    refreshConvList: 'Refresh conversation list',
    convListHint: 'Fetch your latest Douyin conversation directory, then select targets for scraping, scheduling, or export.',
    scraperTitle: 'Scraper',
    scraperDesc: 'Incremental mode fetches only new messages. Full mode syncs complete history for selected threads.',
    incremental: 'Incremental',
    full: 'Full',
    start: 'Start Scrape',
    stop: 'Stop',
    selectConvsLabel: 'Selected',
    filterConvsPlaceholder: 'Filter conversations...',
    selectAll: 'Select all',
    selectNone: 'Clear',
    scheduleTitle: 'Schedule',
    scheduleDesc: 'Run background scrapes on a Cron schedule. Leave selection empty to sync all conversations.',
    scheduleEnableLabel: 'Enabled',
    apply: 'Apply',
    cronLabelMin: 'Min',
    cronLabelHour: 'Hour',
    cronLabelDay: 'Day',
    cronLabelMonth: 'Mon',
    cronLabelDow: 'Wk',
    cronPresetLabel: 'Presets:',
    cronMidnight: 'Daily 00:00',
    cron6h: 'Every 6 hours',
    cron8am8pm: 'Daily 08:00 & 20:00',
    cronMon: 'Mon 02:30',
    exportTitle: 'Export',
    exportDesc: 'Export archives in ChatLab JSONL or JSON format for single threads or multi-thread zip bundles.',
    exportBtn: 'Start Export',
    download: 'Download',
    passwordTitle: 'Password',
    passwordDesc: 'Set a shared password to protect both the Chat Viewer and Control Panel.',
    enterPassword: 'Enter new password',
    setBtn: 'Save',
    clearBtn: 'Clear',
    idle: 'Idle',
    running: 'Running',
    completed: 'Completed',
    failed: 'Failed',
    checking: 'Checking',
    loginBadgeOk: 'Signed in',
    loginBadgeExpired: 'Expired',
    loginBadgeNone: 'Signed out',
    loginActive: 'Login session is valid and ready for discovery or scraping.',
    loginExpired: 'Session expired. Scan QR code or import cookies to reconnect.',
    loginNoProfile: 'No login session found. Scan QR code or import browser cookies.',
    sessionCleared: 'Local login session cleared.',
    clearLoginConfirm: 'Clear the saved login session? You will need to sign in again.',
    passwordSet: 'Password saved',
    passwordEmpty: 'Please enter a password',
    noPasswordSet: 'No password set (local public access)',
    passwordIsSet: 'Password protection enabled',
    notifyTitle: 'Notifications',
    notifyDesc: 'Send a WeChat alert via ServerChan when a scrape fails.',
    notifyPlaceholder: 'SCT... SendKey',
    notifyTestBtn: 'Test',
    notifyKeySet: 'SendKey configured',
    notifyKeyEmpty: 'No SendKey configured',
    notifyKeyMissing: 'Paste a SendKey first',
    startedAt: 'Started: ',
    finishedAt: 'Finished: ',
    noOutput: '(no output)',
    nextRun: 'Next run: ',
    noConvsDiscovered: 'No conversations loaded yet. Click "Refresh conversation list" above.',
    noConvsMatched: 'No matching conversations.',
    waitingScan: 'Waiting scan',
    startingLogin: 'Starting',
    error: 'Error',
    convsCount: (n, tot) => n + ' / ' + tot,
    discoveredAt: (t) => 'Updated: ' + t,
    discovered: (n) => 'Found ' + n + ' conversations',
    confirmMultiExport: (n) => 'Export ' + n + ' conversations as a zip archive. Continue?',
    mediaTitle: 'Media Archive',
    mediaDesc: 'Save images, stickers, and videos locally so they stay viewable after Douyin CDN links expire.',
    autoDownloadNew: 'Auto-download images locally during new scrapes',
    imageBackfillTitle: 'Historical images',
    backfillBtn: 'Backfill images',
    backfillRunning: (done, total) => 'Downloading: ' + done + ' / ' + total,
    backfillDone: (ok, fail) => 'Done: ' + ok + ' succeeded, ' + fail + ' failed',
    videoBackfillTitle: 'Historical videos',
    videoBackfillBtn: 'Backfill videos',
    videoBackfillRunning: (ok, fail, skip, total) => `Downloading: ${ok} ok, ${fail} failed, ${skip} skipped / ${total}`,
    videoBackfillDone: (ok, fail, skip) => `Done: ${ok} succeeded, ${fail} failed, ${skip} skipped`,
    videoPendingTxt: (n) => `${n} pending`,
    importCookie: 'Import Cookie',
    importBtn: 'Import',
    cookiePlaceholder: 'Paste cookies (JSON array or key=value; string)...',
    cookieHintHtml: '<ol><li>Open <code>douyin.com</code> in your browser and confirm you are <strong>signed in</strong></li><li>Press <code>F12</code> to open DevTools and open the <strong>Application</strong> tab</li><li>Expand <strong>Cookies</strong> and select <code>https://www.douyin.com</code></li><li>Right-click the table to <strong>Copy all cookies</strong>, or copy <code>document.cookie</code> from Console</li></ol><div><strong>Note:</strong> Must include <code>sessionid</code> or the import will fail.</div>',
    cookieImportSuccess: (n) => 'Imported ' + n + ' cookies and refreshed login state',
    cookieImportFailed: 'Import failed',
    loginFailed: 'Login failed',
    wrongPassword: 'Wrong password',
    refreshFailed: 'Refresh failed',
    footerPrivacy: 'Local-first. All chat archives stay on this machine.',
  },
};

let lang = localStorage.getItem('panel-lang') || 'zh';

function t(key, ...args) {
  const v = (T[lang] && T[lang][key]) ?? (T.zh && T.zh[key]) ?? key;
  return typeof v === 'function' ? v(...args) : v;
}

function applyI18n() {
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    const v = T[lang]?.[key];
    if (typeof v === 'string') el.textContent = v;
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const key = el.getAttribute('data-i18n-placeholder');
    const v = T[lang]?.[key];
    if (typeof v === 'string') el.placeholder = v;
  });
  document.querySelectorAll('.lang-switcher button').forEach(b => {
    b.classList.toggle('active', b.dataset.lang === lang);
  });
  const cookieArea = document.getElementById('cookieImportArea');
  if (cookieArea && cookieArea.classList.contains('show')) {
    document.getElementById('cookieImportHint').innerHTML = t('cookieHintHtml');
  }
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.title = 'Douyin Chat Turbo · ' + t('panelTitle');
}

function setLang(l) {
  lang = l;
  localStorage.setItem('panel-lang', l);
  applyI18n();
  renderDiscoverMeta();
  renderConvCounts();
  renderAllConvLists();
  loadStatus();
}

/* ── Shared Theme System (dct_theme, synced with / Chat Viewer) ── */
const THEME_COMPAT_MAP = {
  wechat: 'light',
  light: 'light',
  dark: 'dark',
  purple: 'dark',
  ocean: 'slate',
  slate: 'slate',
  warm: 'parchment',
  parchment: 'parchment',
};

function normalizeTheme(raw) {
  return THEME_COMPAT_MAP[raw] || 'light';
}

function setTheme(raw, persist = true) {
  const resolved = normalizeTheme(raw);
  document.documentElement.setAttribute('data-theme', resolved);
  if (document.body) document.body.setAttribute('data-theme', resolved);
  document.querySelectorAll('.theme-dot').forEach(d => {
    const active = d.dataset.t === resolved;
    d.classList.toggle('active', active);
    d.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
  if (persist) {
    try { localStorage.setItem('dct_theme', resolved); } catch {}
  }
}

(function initTheme() {
  let saved = 'light';
  try {
    saved = localStorage.getItem('dct_theme') || localStorage.getItem('panel-theme') || localStorage.getItem('theme') || 'light';
  } catch {}
  const resolved = normalizeTheme(saved);
  setTheme(resolved, true);
  window.addEventListener('storage', (e) => {
    if (e.key === 'dct_theme' && e.newValue) {
      setTheme(e.newValue, false);
    }
  });
})();

/* ── Export Format Segmented Sync ── */
function setExportFormat(fmt) {
  const hidden = document.getElementById('exportFormat');
  if (hidden) hidden.value = fmt;
}

/* ── Conversation Selection & Filter State ── */
let discoveredConvs = [];
let discoveredAt = 0;
let selectedMap = {
  scraper: new Set(),
  export: new Set(),
  schedule: new Set(),
};
let convFilterMap = {
  scrape: '',
  schedule: '',
  export: '',
};
let lastDiscoverStatus = 'idle';
let lastDiscoverMsg = '';
let lastScrapeStatus = '';
let scrapePollTimer = null;
let cronDirty = false;
let cronInitialized = false;

function markCronDirty() {
  cronDirty = true;
}

function syncHeaderLogin(dotState, labelKeyOrText, isKey = true) {
  const dot = document.getElementById('headerLoginDot');
  const textEl = document.getElementById('headerLoginText');
  if (dot) dot.className = 'status-dot is-' + dotState;
  if (textEl) {
    if (isKey) setText(textEl, labelKeyOrText);
    else setDynText(textEl, labelKeyOrText);
  }
}

async function loadStatus() {
  try {
    const r = await fetch('/panel/api/status');
    const d = await r.json();
    document.getElementById('convCount').textContent = (d.conversations ?? 0).toLocaleString();
    document.getElementById('msgCount').textContent = (d.messages ?? 0).toLocaleString();
    document.getElementById('userCount').textContent = (d.users ?? 0).toLocaleString();

    // Scrape status
    const ss = d.scrape;
    lastScrapeStatus = ss.status;
    const se = document.getElementById('scrapeStatus');
    setStatusEl(se, ss.status);
    document.getElementById('scrapeBtn').disabled = ss.status === 'running';
    document.getElementById('stopBtn').style.display = ss.status === 'running' ? '' : 'none';
    const timeParts = [];
    if (ss.started_at) timeParts.push(t('startedAt') + new Date(ss.started_at * 1000).toLocaleTimeString());
    if (ss.finished_at) timeParts.push(t('finishedAt') + new Date(ss.finished_at * 1000).toLocaleTimeString());
    if (ss.message) timeParts.push(ss.message);
    document.getElementById('scrapeTime').textContent = timeParts.join(' · ');

    if (ss.status === 'running' || ss.status === 'completed' || ss.status === 'failed') {
      loadLog();
    }

    // Export status
    const es = d.export;
    const ee = document.getElementById('exportStatus');
    setStatusEl(ee, es.status);
    document.getElementById('exportBtn').disabled = es.status === 'running';
    document.getElementById('exportMsg').textContent = es.message || '';
    document.getElementById('downloadBtn').style.display = (es.status === 'completed' && es.file_path) ? '' : 'none';

    // Schedule status (preserve user edits while typing)
    const sch = d.scheduler;
    if (!cronInitialized || !cronDirty) {
      document.getElementById('scheduleEnabled').checked = sch.enabled;
      if (sch.schedule) {
        const parts = sch.schedule.split(/\s+/);
        if (parts.length === 5) {
          ['cronMin', 'cronHour', 'cronDay', 'cronMonth', 'cronDow'].forEach((id, i) => {
            document.getElementById(id).value = parts[i];
          });
        }
      }
      cronInitialized = true;
    }
    let schMeta = '';
    if (sch.enabled && sch.next_run) {
      schMeta = t('nextRun') + new Date(sch.next_run * 1000).toLocaleString();
    }
    document.getElementById('scheduleMeta').textContent = schMeta;
  } catch (e) {
    console.error('Status fetch failed:', e);
  }
}

function setText(el, key) {
  if (!el) return;
  el.textContent = t(key);
  el.setAttribute('data-i18n', key);
}

function setDynText(el, text) {
  if (!el) return;
  el.textContent = text || '';
  el.removeAttribute('data-i18n');
}

function setStatusEl(el, status) {
  if (!el) return;
  setText(el, status);
  el.className = 'status status-' + status;
}

/* ── Conversation discovery / checkbox lists ── */
async function loadSelections() {
  try {
    const r = await fetch('/panel/api/conversations/selected');
    const d = await r.json();
    selectedMap.scraper = new Set(d.scraper || []);
    selectedMap.export = new Set(d.export || []);
    selectedMap.schedule = new Set(d.schedule || []);
  } catch {}
}

async function loadDiscoveredConvs() {
  try {
    const r = await fetch('/panel/api/conversations/refresh/status');
    const d = await r.json();
    discoveredConvs = d.items || [];
    discoveredAt = d.discovered_at || 0;
    lastDiscoverStatus = d.status || 'idle';
    lastDiscoverMsg = d.message || '';
    renderDiscoverMeta();
    setStatusEl(document.getElementById('discoverStatus'), lastDiscoverStatus);
    document.getElementById('refreshConvsBtn').disabled = lastDiscoverStatus === 'running';
    document.getElementById('stopRefreshBtn').style.display = lastDiscoverStatus === 'running' ? '' : 'none';
    renderAllConvLists();
  } catch {}
}

function renderDiscoverMeta() {
  const el = document.getElementById('discoverMeta');
  if (!el) return;
  const parts = [];
  if (lastDiscoverMsg) parts.push(lastDiscoverMsg);
  if (discoveredAt) parts.push(t('discoveredAt', new Date(discoveredAt * 1000).toLocaleString()));
  el.textContent = parts.join(' · ');
}

function renderAllConvLists() {
  ['scrape', 'schedule', 'export'].forEach(prefix => renderConvList(prefix));
  renderConvCounts();
}

function sectionKey(prefix) {
  return prefix === 'scrape' ? 'scraper' : prefix;
}

function onConvFilterInput(prefix, value) {
  convFilterMap[prefix] = (value || '').trim().toLowerCase();
  renderConvList(prefix);
}

function getFilteredConvs(prefix) {
  const q = convFilterMap[prefix] || '';
  if (!q) return discoveredConvs;
  return discoveredConvs.filter(conv => {
    const key = (conv.nickname || conv.name || '').toLowerCase();
    return key.includes(q);
  });
}

function renderConvList(prefix) {
  const box = document.getElementById(prefix + 'ConvList');
  if (!box) return;
  box.innerHTML = '';
  if (discoveredConvs.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'conv-list-empty';
    empty.textContent = t('noConvsDiscovered');
    box.appendChild(empty);
    return;
  }
  const visible = getFilteredConvs(prefix);
  if (visible.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'conv-list-empty';
    empty.textContent = t('noConvsMatched');
    box.appendChild(empty);
    return;
  }
  const selected = selectedMap[sectionKey(prefix)];
  for (const conv of visible) {
    const key = conv.nickname || conv.name;
    if (!key) continue;
    const label = document.createElement('label');
    label.className = 'conv-check';
    label.title = key;
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.value = key;
    cb.checked = selected.has(key);
    cb.onchange = () => onConvToggle(prefix, key, cb.checked);
    const span = document.createElement('span');
    span.textContent = key;
    label.appendChild(cb);
    label.appendChild(span);
    box.appendChild(label);
  }
}

function renderConvCounts() {
  ['scrape', 'schedule', 'export'].forEach(prefix => {
    const el = document.getElementById(prefix + 'ConvCount');
    if (!el) return;
    el.textContent = t('convsCount', selectedMap[sectionKey(prefix)].size, discoveredConvs.length);
  });
}

let saveTimers = {};
function onConvToggle(prefix, key, checked) {
  const section = sectionKey(prefix);
  const set = selectedMap[section];
  if (checked) set.add(key); else set.delete(key);
  renderConvCounts();
  clearTimeout(saveTimers[section]);
  saveTimers[section] = setTimeout(() => persistSelection(section), 400);
}

async function persistSelection(section) {
  try {
    await fetch('/panel/api/conversations/selected', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ section, conversations: [...selectedMap[section]] }),
    });
  } catch {}
}

function selectAllConvs(prefix, checked) {
  const section = sectionKey(prefix);
  const set = selectedMap[section];
  const hasFilter = !!(convFilterMap[prefix]);
  const targets = hasFilter ? getFilteredConvs(prefix) : discoveredConvs;
  if (checked) {
    for (const conv of targets) {
      const key = conv.nickname || conv.name;
      if (key) set.add(key);
    }
  } else if (hasFilter) {
    for (const conv of targets) {
      const key = conv.nickname || conv.name;
      if (key) set.delete(key);
    }
  } else {
    set.clear();
  }
  renderConvList(prefix);
  renderConvCounts();
  persistSelection(section);
}

function showRefreshError(msg) {
  const el = document.getElementById('refreshError');
  if (!el) return;
  if (msg) {
    el.textContent = msg;
    el.style.display = '';
  } else {
    el.textContent = '';
    el.style.display = 'none';
  }
}

async function refreshConvs() {
  showRefreshError('');
  document.getElementById('refreshConvsBtn').disabled = true;
  try {
    const r = await fetch('/panel/api/conversations/refresh', { method: 'POST' });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      showRefreshError(d.error || t('refreshFailed'));
      document.getElementById('refreshConvsBtn').disabled = false;
      return;
    }
  } catch (e) {
    showRefreshError(t('refreshFailed') + ': ' + (e.message || e));
    document.getElementById('refreshConvsBtn').disabled = false;
    return;
  }
  const poll = async () => {
    await loadDiscoveredConvs();
    await loadDiscoverLog();
    if (lastDiscoverStatus === 'running') {
      setTimeout(poll, 1500);
    }
  };
  poll();
}

async function stopRefreshConvs() {
  await fetch('/panel/api/conversations/refresh/stop', { method: 'POST' });
  loadDiscoveredConvs();
  loadDiscoverLog();
}

async function loadLog() {
  try {
    const r = await fetch('/panel/api/scrape/log?lines=80');
    const d = await r.json();
    const box = document.getElementById('scrapeLog');
    box.textContent = d.log || t('noOutput');
    box.classList.add('show');
    box.scrollTop = box.scrollHeight;
  } catch {}
}

async function loadDiscoverLog() {
  try {
    const r = await fetch('/panel/api/conversations/refresh/log?lines=80');
    const d = await r.json();
    const box = document.getElementById('discoverLog');
    if (!box) return;
    if (d.log) {
      box.textContent = d.log;
      box.classList.add('show');
      box.scrollTop = box.scrollHeight;
    } else {
      box.classList.remove('show');
    }
  } catch {}
}

function fastPollScrape() {
  clearTimeout(scrapePollTimer);
  const deadline = Date.now() + 180000;
  const tick = async () => {
    await loadStatus();
    if (lastScrapeStatus === 'running' && Date.now() < deadline) scrapePollTimer = setTimeout(tick, 250);
  };
  tick();
}

async function startScrape() {
  const incremental = document.getElementById('modeIncr').checked;
  const conversations = [...selectedMap.scraper];
  document.getElementById('scrapeBtn').disabled = true;
  await fetch('/panel/api/scrape', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ incremental, conversations }),
  });
  fastPollScrape();
}

async function stopScrape() {
  await fetch('/panel/api/scrape/stop', { method: 'POST' });
  loadStatus();
}

function setCron(expr) {
  cronDirty = true;
  const parts = expr.split(/\s+/);
  ['cronMin', 'cronHour', 'cronDay', 'cronMonth', 'cronDow'].forEach((id, i) => {
    document.getElementById(id).value = parts[i] || '*';
  });
}

async function updateSchedule() {
  const enabled = document.getElementById('scheduleEnabled').checked;
  const cron = ['cronMin', 'cronHour', 'cronDay', 'cronMonth', 'cronDow']
    .map(id => document.getElementById(id).value.trim() || '*').join(' ');
  const incremental = document.getElementById('modeIncr').checked;
  const conversations = [...selectedMap.schedule];
  const r = await fetch('/panel/api/schedule', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ enabled, cron, incremental, conversations }),
  });
  const d = await r.json();
  if (d.error) {
    document.getElementById('scheduleMeta').textContent = d.error;
  } else {
    cronDirty = false;
  }
  loadStatus();
}

async function startExport() {
  const format = document.getElementById('exportFormat').value;
  const conversations = [...selectedMap.export];
  if (conversations.length > 1 && !confirm(t('confirmMultiExport', conversations.length))) {
    return;
  }
  document.getElementById('exportBtn').disabled = true;
  setStatusEl(document.getElementById('exportStatus'), 'running');
  await fetch('/panel/api/export', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ format, conversations }),
  });
  loadStatus();
}

/* ── Media download ── */
let backfillPollTimer = null;

async function loadDownloadImages() {
  try {
    const r = await fetch('/panel/api/config/download-images');
    const d = await r.json();
    document.getElementById('downloadImagesToggle').checked = !!d.enabled;
  } catch {}
}

async function toggleDownloadImages() {
  const enabled = document.getElementById('downloadImagesToggle').checked;
  await fetch('/panel/api/config/download-images', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ enabled }),
  });
}

async function startBackfill() {
  document.getElementById('backfillBtn').disabled = true;
  setStatusEl(document.getElementById('backfillStatus'), 'running');
  setDynText(document.getElementById('backfillMsg'), '');
  await fetch('/panel/api/media/backfill', { method: 'POST' });
  if (backfillPollTimer) clearInterval(backfillPollTimer);
  backfillPollTimer = setInterval(pollBackfill, 1500);
}

async function pollBackfill() {
  try {
    const r = await fetch('/panel/api/media/backfill/status');
    const d = await r.json();
    const status = d.status || 'idle';
    setStatusEl(document.getElementById('backfillStatus'), status);
    if (status === 'running') {
      setDynText(document.getElementById('backfillMsg'), t('backfillRunning', d.done || 0, d.total || 0));
    } else if (status === 'completed') {
      setDynText(document.getElementById('backfillMsg'), t('backfillDone', d.ok || 0, d.failed || 0));
      document.getElementById('backfillBtn').disabled = false;
      clearInterval(backfillPollTimer);
      backfillPollTimer = null;
    } else if (status === 'failed') {
      setDynText(document.getElementById('backfillMsg'), d.message || '');
      document.getElementById('backfillBtn').disabled = false;
      clearInterval(backfillPollTimer);
      backfillPollTimer = null;
    } else {
      document.getElementById('backfillBtn').disabled = false;
    }
  } catch {}
}

/* ── Video backfill ── */
let videoBackfillPollTimer = null;

async function loadVideoPending() {
  try {
    const r = await fetch('/panel/api/media/videos/pending');
    const d = await r.json();
    setDynText(document.getElementById('videoPendingCount'), t('videoPendingTxt', d.pending || 0));
  } catch {}
}

async function startVideoBackfill() {
  document.getElementById('videoBackfillBtn').disabled = true;
  setStatusEl(document.getElementById('videoBackfillStatus'), 'running');
  setDynText(document.getElementById('videoBackfillMsg'), '');
  await fetch('/panel/api/media/videos/backfill', { method: 'POST' });
  if (videoBackfillPollTimer) clearInterval(videoBackfillPollTimer);
  videoBackfillPollTimer = setInterval(pollVideoBackfill, 1500);
}

async function pollVideoBackfill() {
  try {
    const r = await fetch('/panel/api/media/videos/status');
    const d = await r.json();
    const status = d.status || 'idle';
    setStatusEl(document.getElementById('videoBackfillStatus'), status);
    if (status === 'running') {
      setDynText(document.getElementById('videoBackfillMsg'),
        t('videoBackfillRunning', d.ok || 0, d.failed || 0, d.skipped || 0, d.total || 0));
    } else if (status === 'completed') {
      setDynText(document.getElementById('videoBackfillMsg'),
        t('videoBackfillDone', d.ok || 0, d.failed || 0, d.skipped || 0));
      document.getElementById('videoBackfillBtn').disabled = false;
      clearInterval(videoBackfillPollTimer);
      videoBackfillPollTimer = null;
      loadVideoPending();
    } else if (status === 'failed') {
      setDynText(document.getElementById('videoBackfillMsg'), d.message || '');
      document.getElementById('videoBackfillBtn').disabled = false;
      clearInterval(videoBackfillPollTimer);
      videoBackfillPollTimer = null;
    } else {
      document.getElementById('videoBackfillBtn').disabled = false;
    }
  } catch {}
}

/* ── Password ── */
async function loadPasswordStatus() {
  try {
    const r = await fetch('/panel/api/password/status');
    const d = await r.json();
    setText(document.getElementById('pwStatus'), d.has_password ? 'passwordIsSet' : 'noPasswordSet');
  } catch {}
}

async function setPassword() {
  const pw = document.getElementById('pwInput').value;
  if (!pw) { setText(document.getElementById('pwStatus'), 'passwordEmpty'); return; }
  const r = await fetch('/panel/api/password', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ password: pw }),
  });
  const d = await r.json();
  setDynText(document.getElementById('pwStatus'), d.message);
  document.getElementById('pwInput').value = '';
}

async function clearPassword() {
  const r = await fetch('/panel/api/password', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ password: '' }),
  });
  const d = await r.json();
  setDynText(document.getElementById('pwStatus'), d.message);
}

/* ── Notifications (ServerChan) ── */
async function loadNotifyStatus() {
  try {
    const r = await fetch('/panel/api/notify/serverchan/status');
    const d = await r.json();
    setText(document.getElementById('notifyStatus'), d.has_key ? 'notifyKeySet' : 'notifyKeyEmpty');
  } catch {}
}

async function saveNotifyKey() {
  const k = document.getElementById('notifyKeyInput').value.trim();
  if (!k) { setText(document.getElementById('notifyStatus'), 'notifyKeyMissing'); return; }
  const r = await fetch('/panel/api/notify/serverchan', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ sendkey: k }),
  });
  const d = await r.json();
  setDynText(document.getElementById('notifyStatus'), d.message);
  document.getElementById('notifyKeyInput').value = '';
}

async function clearNotifyKey() {
  const r = await fetch('/panel/api/notify/serverchan', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ sendkey: '' }),
  });
  const d = await r.json();
  setDynText(document.getElementById('notifyStatus'), d.message);
}

async function testNotify() {
  const r = await fetch('/panel/api/notify/test', { method: 'POST' });
  const d = await r.json();
  setDynText(document.getElementById('notifyStatus'), d.message);
}

/* ── Login ── */
let loginPollTimer = null;

async function checkLogin() {
  const ls = document.getElementById('loginStatus');
  const info = document.getElementById('loginInfo');
  setText(ls, 'checking');
  ls.className = 'status status-running';
  syncHeaderLogin('warn', 'checking', true);
  try {
    const r = await fetch('/panel/api/login/check');
    const d = await r.json();
    if (d.status === 'logged_in') {
      setText(ls, 'loginBadgeOk');
      ls.className = 'status status-completed';
      setText(info, 'loginActive');
      syncHeaderLogin('ok', 'loginBadgeOk', true);
    } else if (d.status === 'expired') {
      setText(ls, 'loginBadgeExpired');
      ls.className = 'status status-failed';
      setText(info, 'loginExpired');
      syncHeaderLogin('err', 'loginBadgeExpired', true);
    } else if (d.status === 'no_profile') {
      setText(ls, 'loginBadgeNone');
      ls.className = 'status status-failed';
      setText(info, 'loginNoProfile');
      syncHeaderLogin('err', 'loginBadgeNone', true);
    } else {
      setDynText(ls, d.status);
      ls.className = 'status status-idle';
      setDynText(info, d.message || '');
      syncHeaderLogin('idle', d.status || '', false);
    }
  } catch {
    setText(ls, 'error');
    ls.className = 'status status-failed';
    syncHeaderLogin('err', 'error', true);
  }
}

async function startLogin() {
  document.getElementById('loginBtn').disabled = true;
  document.getElementById('loginCancelBtn').style.display = '';
  await fetch('/panel/api/login/start', { method: 'POST' });
  if (loginPollTimer) clearInterval(loginPollTimer);
  loginPollTimer = setInterval(pollLoginStatus, 1000);
}

async function cancelLogin() {
  await fetch('/panel/api/login/cancel', { method: 'POST' });
  finishLogin();
  checkLogin();
}

function finishLogin() {
  if (loginPollTimer) { clearInterval(loginPollTimer); loginPollTimer = null; }
  document.getElementById('loginBtn').disabled = false;
  document.getElementById('loginCancelBtn').style.display = 'none';
  document.getElementById('loginScreenshot').style.display = 'none';
}

async function pollLoginStatus() {
  try {
    const r = await fetch('/panel/api/login/status');
    const d = await r.json();
    const ls = document.getElementById('loginStatus');
    const info = document.getElementById('loginInfo');

    if (d.status === 'waiting_scan') {
      setText(ls, 'waitingScan');
      ls.className = 'status status-running';
      setDynText(info, d.message || '');
      syncHeaderLogin('warn', 'waitingScan', true);
      if (d.screenshot) {
        document.getElementById('loginImg').src = 'data:image/png;base64,' + d.screenshot;
        document.getElementById('loginScreenshot').style.display = '';
      }
    } else if (d.status === 'logged_in') {
      setText(ls, 'loginBadgeOk');
      ls.className = 'status status-completed';
      setDynText(info, d.message);
      syncHeaderLogin('ok', 'loginBadgeOk', true);
      finishLogin();
    } else if (d.status === 'failed') {
      setText(ls, 'failed');
      ls.className = 'status status-failed';
      setDynText(info, d.message);
      syncHeaderLogin('err', 'failed', true);
      finishLogin();
    } else if (d.status === 'starting') {
      setText(ls, 'startingLogin');
      ls.className = 'status status-running';
      setDynText(info, d.message);
      syncHeaderLogin('warn', 'startingLogin', true);
    }
  } catch {}
}

/* ── Mouse interaction on screenshot ── */
let isDragging = false;
const VIEWPORT_W = 1400, VIEWPORT_H = 900;

function imgCoords(e) {
  const img = document.getElementById('loginImg');
  const rect = img.getBoundingClientRect();
  const scaleX = VIEWPORT_W / rect.width;
  const scaleY = VIEWPORT_H / rect.height;
  return {
    x: Math.round((e.clientX - rect.left) * scaleX),
    y: Math.round((e.clientY - rect.top) * scaleY),
  };
}

function sendMouse(action, x, y) {
  fetch('/panel/api/login/mouse', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ action, x, y }),
  });
}

function imgMouseDown(e) {
  e.preventDefault();
  isDragging = true;
  const {x, y} = imgCoords(e);
  sendMouse('mousedown', x, y);
}

function imgMouseMove(e) {
  if (!isDragging) return;
  e.preventDefault();
  const {x, y} = imgCoords(e);
  sendMouse('mousemove', x, y);
}

function imgMouseUp(e) {
  if (!isDragging) {
    const {x, y} = imgCoords(e);
    sendMouse('click', x, y);
  } else {
    const {x, y} = imgCoords(e);
    sendMouse('mouseup', x, y);
  }
  isDragging = false;
}

/* ── Keyboard interaction ── */
function loginKeyDown(e) {
  if (e.key === 'Enter') {
    e.preventDefault();
    const input = document.getElementById('loginKeyInput');
    const text = input.value;
    if (text) {
      fetch('/panel/api/login/keyboard', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ action: 'type', text }),
      });
      input.value = '';
    } else {
      sendLoginKey('Enter');
    }
  }
}

function sendLoginKey(key) {
  fetch('/panel/api/login/keyboard', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ action: 'press', key }),
  });
}

async function clearLogin() {
  if (!confirm(t('clearLoginConfirm'))) return;
  await fetch('/panel/api/login/clear', { method: 'POST' });
  const ls = document.getElementById('loginStatus');
  setText(ls, 'idle');
  ls.className = 'status status-idle';
  setText(document.getElementById('loginInfo'), 'sessionCleared');
  syncHeaderLogin('idle', 'loginBadgeNone', true);
}

/* ── Cookie Import ── */
function toggleCookieImport() {
  const area = document.getElementById('cookieImportArea');
  const show = !area.classList.contains('show');
  area.classList.toggle('show', show);
  if (show) {
    document.getElementById('cookieImportHint').innerHTML = t('cookieHintHtml');
    document.getElementById('cookieImportFeedback').textContent = '';
    document.getElementById('cookieInput').value = '';
  }
}

async function importCookie() {
  const input = document.getElementById('cookieInput').value.trim();
  if (!input) return;
  const fb = document.getElementById('cookieImportFeedback');
  const btn = document.getElementById('cookieImportBtn');
  btn.disabled = true;
  fb.className = 'cookie-import-feedback';
  fb.textContent = '...';
  try {
    const r = await fetch('/panel/api/login/cookie-import', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ cookies: input }),
    });
    const d = await r.json();
    if (r.ok) {
      fb.className = 'cookie-import-feedback success';
      fb.textContent = t('cookieImportSuccess', d.count || 0);
      setTimeout(() => { checkLogin(); toggleCookieImport(); }, 1500);
    } else {
      fb.className = 'cookie-import-feedback error';
      fb.textContent = d.error || t('cookieImportFailed');
    }
  } catch (e) {
    fb.className = 'cookie-import-feedback error';
    fb.textContent = t('cookieImportFailed') + ': ' + e.message;
  } finally {
    btn.disabled = false;
  }
}

/* ── Panel Auth ── */
let panelToken = localStorage.getItem('panel_token') || '';

function setCookie(name, val, days) {
  const d = new Date();
  d.setTime(d.getTime() + days * 86400000);
  document.cookie = name + '=' + val + ';expires=' + d.toUTCString() + ';path=/';
}

async function panelAuthCheck() {
  try {
    const r = await fetch('/api/auth/check', {
      headers: panelToken ? {'Authorization': 'Bearer ' + panelToken} : {}
    });
    const d = await r.json();
    if (!d.need_password || d.authenticated) {
      setCookie('auth_token', panelToken, 7);
      document.getElementById('loginOverlay').style.display = 'none';
      document.getElementById('mainContainer').style.display = '';
      checkLogin();
      await loadSelections();
      await loadDiscoveredConvs();
      loadDiscoverLog();
      await loadStatus();
      if (lastScrapeStatus === 'running') fastPollScrape();
      loadPasswordStatus();
      loadNotifyStatus();
      loadDownloadImages();
      pollBackfill();
      loadVideoPending();
      pollVideoBackfill();
      setInterval(loadStatus, 5000);
    } else {
      document.getElementById('loginOverlay').style.display = 'flex';
      document.getElementById('mainContainer').style.display = 'none';
    }
  } catch (e) {
    document.getElementById('loginOverlay').style.display = 'flex';
  }
}

async function panelLogin() {
  const pw = document.getElementById('panelPwInput').value;
  if (!pw) return;
  try {
    const r = await fetch('/api/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({password: pw})
    });
    const d = await r.json();
    if (d.token) {
      panelToken = d.token;
      localStorage.setItem('panel_token', panelToken);
      setCookie('auth_token', panelToken, 7);
      document.getElementById('panelLoginErr').textContent = '';
      panelAuthCheck();
    } else {
      document.getElementById('panelLoginErr').textContent = t('wrongPassword');
    }
  } catch (e) {
    document.getElementById('panelLoginErr').textContent = t('loginFailed');
  }
}

const _origFetch = window.fetch;
window.fetch = function(url, opts) {
  if (panelToken && typeof url === 'string' && url.startsWith('/panel/')) {
    opts = opts || {};
    opts.headers = opts.headers || {};
    if (opts.headers instanceof Headers) {
      if (!opts.headers.has('Authorization')) opts.headers.set('Authorization', 'Bearer ' + panelToken);
    } else {
      if (!opts.headers['Authorization']) opts.headers['Authorization'] = 'Bearer ' + panelToken;
    }
  }
  return _origFetch.call(this, url, opts);
};

applyI18n();
panelAuthCheck();
</script>
</body>
</html>
"""
