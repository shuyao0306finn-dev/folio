"""浏览器通道：Safari 走 AppleScript，Chrome 走 DevTools 协议（CDP）。

两条通道解决的是同一个问题：在真实浏览器里执行脚本、点下载。
Safari 的 do JavaScript 受「开发菜单开关 + 系统自动化授权」双重限制，某些机器上
事件会一直挂住（-1712）；Chrome 的 CDP 只认一个本地调试端口，不受这套限制，
还能直接把下载目录指定到我们的工作区，不用去轮询「下载」文件夹。
"""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote

import websocket

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)


class BrowserError(RuntimeError):
    pass


def _run_osascript(script: str, timeout: int = 60) -> str:
    try:
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise BrowserError(
            "AppleScript 超时。按顺序检查：\n"
            "  1) Safari → 设置 → 高级 → 勾选「显示网页开发者功能」\n"
            "  2) Safari → 开发 → 勾选「允许来自 Apple Events 的 JavaScript」\n"
            "  3) 屏幕上的「允许控制 Safari」弹窗点允许；或改用 chrome 通道"
        ) from exc
    if proc.returncode != 0:
        lines = (proc.stderr or "").strip().splitlines()
        raise BrowserError(lines[-1] if lines else "AppleScript 执行失败")
    return proc.stdout.strip()


class SafariDriver:
    name = "safari"
    label = "Safari · AppleScript"

    def __init__(self, app: str = "Safari") -> None:
        self.app = app

    def osascript(self, script: str, timeout: int = 60) -> str:
        return _run_osascript(script, timeout)

    def js(self, code: str, timeout: int = 60) -> str:
        flat = " ".join(line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("//"))
        escaped = flat.replace("\\", "\\\\").replace('"', '\\"')
        return _run_osascript(f'tell application "{self.app}" to do JavaScript "{escaped}" in current tab of front window', timeout)

    @staticmethod
    def _flat(code: str) -> str:
        """把多行 JS 压成一行并转义，AppleScript 字符串里不能带换行。"""
        flat = " ".join(line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("//"))
        return flat.replace("\\", "\\\\").replace('"', '\\"')

    def tab_urls(self) -> list[str]:
        try:
            raw = self.osascript(
                f'''tell application "{self.app}"
    set acc to ""
    repeat with w in windows
        repeat with t in tabs of w
            set acc to acc & (URL of t) & (ASCII character 10)
        end repeat
    end repeat
    return acc
end tell''',
                timeout=20,
            )
        except BrowserError:
            return []
        return [line for line in raw.splitlines() if line.strip()]

    def has_tab_on(self, host: str) -> bool:
        return any(host in url for url in self.tab_urls())

    def open_new_tab(self, url: str, timeout: int = 30) -> None:
        """新开一个标签页，绝不动用户正在看的那个。"""
        if not self.has_document():
            self.osascript(f'''tell application "{self.app}"
    activate
    make new document
end tell''')
        before = len(self.tab_urls())
        try:
            self.osascript(f'''tell application "{self.app}"
    activate
    tell front window
        set newTab to make new tab at end of tabs with properties {{URL:"{url}"}}
        set current tab to newTab
    end tell
end tell''', timeout=20)
        except BrowserError:
            pass
        if self._wait_new_tab(before, url, min(12, timeout)):
            return
        # 少数 Safari 版本不认上面那条 properties，改用 open location（同样是新标签）
        self.osascript(f'''tell application "{self.app}"
    activate
    open location "{url}"
end tell''', timeout=20)
        if self._wait_new_tab(before, url, timeout):
            return
        raise BrowserError(f"Safari 没能新开标签页打开 {url}：按一次 ⌘T 确认 Safari 还能开新标签")

    def _wait_new_tab(self, before: int, url: str, timeout: int) -> bool:
        host = url.split("//", 1)[-1].split("/", 1)[0]
        deadline = time.time() + timeout
        while time.time() < deadline:
            urls = self.tab_urls()
            if len(urls) > before and any(host in item for item in urls):
                return True
            time.sleep(1)
        return False

    def js_on_host(self, host: str, code: str, timeout: int = 60) -> str:
        """在 URL 含 host 的那个标签页里执行脚本；找不到就报错，不猜。"""
        escaped = self._flat(code)
        out = self.osascript(f'''tell application "{self.app}"
    repeat with i from 1 to (count of windows)
        set wn to window i
        repeat with j from 1 to (count of tabs of wn)
            set tg to tab j of wn
            if (URL of tg) contains "{host}" then
                set current tab of wn to tg
                set index of wn to 1
                return do JavaScript "{escaped}" in tg
            end if
        end repeat
    end repeat
    return "__FOLIO_NO_TAB__"
end tell''', timeout)
        if out == "__FOLIO_NO_TAB__":
            raise BrowserError(f"没找到停在 {host} 的标签页：先在浏览器里打开知网，勾好文献再来读")
        return out

    def goto_host(self, host: str, url: str, timeout: int = 40) -> None:
        """在 host 对应的标签页里跳转；没有这个标签就新开一个。"""
        out = self.osascript(f'''tell application "{self.app}"
    repeat with i from 1 to (count of windows)
        set wn to window i
        repeat with j from 1 to (count of tabs of wn)
            set tg to tab j of wn
            if (URL of tg) contains "{host}" then
                set current tab of wn to tg
                set index of wn to 1
                set URL of tg to "{url}"
                return "ok"
            end if
        end repeat
    end repeat
    return "none"
end tell''', timeout=20)
        if out != "ok":
            return self.open_new_tab(url, timeout)
        self.wait_ready(timeout)

    def has_document(self) -> bool:
        try:
            return int(self.osascript(f'tell application "{self.app}" to count windows', timeout=15)) > 0
        except (BrowserError, ValueError):
            return False

    def url(self) -> str:
        try:
            return self.osascript(f'tell application "{self.app}" to get URL of current tab of front window', timeout=15)
        except BrowserError:
            return ""

    def _wait_target(self, host: str, key: str, before: str, timeout: int) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            current = self.url()
            same_host = bool(host) and host in current
            same_key = not key or key in current or unquote(key) in unquote(current)
            if same_host and same_key and current != before:
                self.wait_ready(20)
                return True
            time.sleep(1)
        return False

    def goto(self, url: str, timeout: int = 25) -> None:
        # 起始页（favorites://）不认 set URL of document，用 current tab 最稳
        if not self.has_document():
            self.osascript(f'''tell application "{self.app}"
    activate
    make new document
end tell''')
        host = url.split("//", 1)[-1].split("/", 1)[0]
        key = ""
        match = re.search(r"[?&]kw=([^&]+)", url)
        if match:
            key = match.group(1)
        before = self.url()
        self.osascript(f'''tell application "{self.app}"
    activate
    set URL of current tab of front window to "{url}"
end tell''')
        if self._wait_target(host, key, before, min(8, timeout)):
            return
        # 知网详情页上 set URL 有时不生效，换 open location 新标签打开
        self.osascript(f'''tell application "{self.app}"
    activate
    open location "{url}"
end tell''')
        if self._wait_target(host, key, before, timeout):
            return
        raise BrowserError(f"Safari 没能打开 {host}：当前还停在 {(self.url() or '空白页')[:60]}")

    def wait_ready(self, timeout: int = 45) -> None:
        deadline = time.time() + timeout
        last = ""
        while time.time() < deadline:
            try:
                if self.js("document.readyState", timeout=20) == "complete":
                    return
            except BrowserError as exc:
                last = str(exc)
            time.sleep(1)
        raise BrowserError("页面加载超时。" + (f"最后一次错误：{last.splitlines()[0]}" if last else "检查 Safari 标签页是否还在"))

    def download_dir(self) -> Path:
        try:
            proc = subprocess.run(
                ["defaults", "read", "com.apple.Safari", "DownloadsPath"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            raw = proc.stdout.strip().strip('"')
            if raw:
                path = Path(raw).expanduser()
                if path.is_dir():
                    return path
        except (OSError, subprocess.SubprocessError):
            pass
        return Path.home() / "Downloads"

    def prepare(self, folder: Path) -> None:
        """Safari 不能指定下载目录，只能事后从「下载」里搬。"""
        return None

    def quick_probe(self) -> bool:
        """发一条最便宜的 JS 试试通道通不通；Safari 刚启动/刚改设置时要用这个探活。"""
        try:
            return self.js("1+1", timeout=6).startswith("2")
        except BrowserError:
            return False

    def probe(self) -> tuple[str, str]:
        if sys.platform != "darwin":
            return "off", "只有 macOS 能用 Safari 自动化"
        try:
            proc = subprocess.run(
                ["defaults", "read", "com.apple.Safari", "AllowJavaScriptFromAppleEvents"],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return "warn", f"读不到 Safari 设置：{exc}"
        if proc.stdout.strip() not in ("1", "true", "YES"):
            return "warn", "Safari → 开发 → 勾选「允许来自 Apple Events 的 JavaScript」"
        try:
            self.osascript('tell application "Safari" to do JavaScript "1+1" in document 1', timeout=6)
        except BrowserError as exc:
            message = str(exc)
            if "超时" in message or "1712" in message:
                return "warn", "Safari 开关是开的，但 JS 指令不返回（-1712）。把 [cnki] driver 改成 chrome 更省事"
            return "warn", "Safari 现在不接受指令：" + message.splitlines()[0][:90]
        return "ok", "已允许 Apple Events 执行 JavaScript"

    def close(self) -> None:
        return None


class SafariWebDriver:
    """Safari 官方 WebDriver：复用你已登录的 Safari，不需要 Apple Events 授权。

    AppleScript 那条路要「开发菜单开关 + 系统自动化授权」，某些机器上照样挂住（-1712）；
    WebDriver 是 W3C 标准协议，只要在 Safari 设置里勾一次「允许远程自动化」。
    """

    name = "safari-wd"
    label = "Safari · WebDriver"

    def __init__(self, port: int = 9455, log=print) -> None:
        self.port = int(port)
        self.log = log
        self.proc = None
        self.sid = None

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def available(self) -> bool:
        return sys.platform == "darwin" and Path("/usr/bin/safaridriver").exists()

    def _call(self, path: str, payload=None, method: str = "POST", timeout: int = 60):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, json.loads(response.read().decode("utf-8", "replace") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", "replace") or "{}")
            except ValueError:
                body = {}
            return exc.code, body
        except (urllib.error.URLError, OSError) as exc:
            return 0, {"error": str(exc)}

    def _ready(self) -> bool:
        status, body = self._call("/status", method="GET", timeout=2)
        value = body.get("value") if isinstance(body, dict) else {}
        return status == 200 and bool(isinstance(value, dict) and value.get("ready"))

    def start(self) -> None:
        if self.sid:
            return
        if not self.available():
            raise BrowserError("这台机器没有 safaridriver")
        if not self._ready():
            self.proc = subprocess.Popen(
                ["/usr/bin/safaridriver", "-p", str(self.port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            deadline = time.time() + 15
            ready = False
            while time.time() < deadline:
                if self._ready():
                    ready = True
                    break
                time.sleep(0.5)
            if not ready:
                raise BrowserError(f"safaridriver 起不来（端口 {self.port}）：确认端口没被占用")
        status, body = self._call(
            "/session",
            {"capabilities": {"alwaysMatch": {"browserName": "safari"}}},
            timeout=60,
        )
        value = body.get("value") if isinstance(body, dict) else None
        if status != 200 or not isinstance(value, dict) or not value.get("sessionId"):
            message = str(value.get("message") if isinstance(value, dict) else body)[:220]
            if "remote automation" in message.lower():
                raise BrowserError(
                    "Safari 还没允许远程自动化：Safari → 设置 → 开发 → 勾选「允许远程自动化」，再重试"
                )
            raise BrowserError("建 Safari 自动化会话失败：" + message)
        self.sid = value["sessionId"]

    def js(self, code: str, timeout: int = 60) -> str:
        self.start()
        status, body = self._call(
            f"/session/{self.sid}/execute/sync", {"script": code, "args": []}, timeout=timeout
        )
        if status != 200:
            raise BrowserError("Safari 执行脚本失败：" + str(body)[:160])
        value = body.get("value")
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    def url(self) -> str:
        self.start()
        status, body = self._call(f"/session/{self.sid}/url", method="GET", timeout=15)
        return str(body.get("value") or "") if status == 200 else ""

    def goto(self, url: str, timeout: int = 45) -> None:
        self.start()
        status, body = self._call(f"/session/{self.sid}/url", {"url": url}, timeout=30)
        if status != 200:
            raise BrowserError("Safari 打不开这个地址：" + str(body)[:160])
        self.wait_ready(timeout)

    def wait_ready(self, timeout: int = 45) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.js("document.readyState", timeout=15) == "complete":
                    return
            except BrowserError:
                pass
            time.sleep(0.8)
        raise BrowserError("页面加载超时：检查 Safari 自动化窗口是否被关掉")

    def open_new_tab(self, url: str, timeout: int = 45) -> None:
        """WebDriver 会话只控制自己的那个窗口，直接在里面导航。"""
        self.goto(url, timeout)

    def js_on_host(self, host: str, code: str, timeout: int = 60) -> str:
        page = self.url()
        if host not in page:
            raise BrowserError(f"Safari 自动化窗口现在不在 {host}（{page[:60] or '空白'}）：先在里面打开知网并勾选")
        return self.js(code, timeout)

    def goto_host(self, host: str, url: str, timeout: int = 45) -> None:
        self.goto(url, timeout)

    def download_dir(self) -> Path:
        return safari_downloads_dir()

    def prepare(self, folder: Path) -> None:
        """Safari 不能指定下载目录，只能事后从「下载」里搬。"""
        return None

    def probe(self) -> tuple[str, str]:
        if not self.available():
            return "off", "这台机器没有 safaridriver"
        try:
            proc = subprocess.run(
                ["defaults", "read", "com.apple.Safari", "AllowRemoteAutomation"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            allowed = proc.stdout.strip() in ("1", "true", "YES")
        except (OSError, subprocess.SubprocessError):
            allowed = False
        if not allowed:
            return "warn", "Safari → 设置 → 开发 → 勾选「允许远程自动化」，之后就能直接用你已登录的 Safari"
        return "ok", "已允许远程自动化，检索时会在 Safari 里开自动化窗口"

    def close(self) -> None:
        if self.sid:
            try:
                self._call(f"/session/{self.sid}", method="DELETE", timeout=5)
            except (urllib.error.URLError, OSError):
                pass
            self.sid = None
        if self.proc is not None:
            try:
                self.proc.terminate()
            except OSError:
                pass
            self.proc = None


class ChromeDriver:
    """CDP 驱动：启动（或接上）一个带调试端口的 Chrome，用同一套 JS 跑检索与下载。"""

    name = "chrome"
    label = "Chrome · DevTools 协议"

    def __init__(self, port: int = 9222, profile: str | None = None, headless: bool = False, log=print) -> None:
        self.port = int(port)
        self.profile = Path(profile).expanduser() if profile else Path.home() / ".folio" / "browser"
        self.headless = bool(headless)
        self.log = log
        self._ws = None
        self._ids = itertools.count(1)
        self._download_dir: Path | None = None
        self._forced_ws: str | None = None

    # ---------- 进程与连接 ----------

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def binary(self) -> str | None:
        for path in CHROME_CANDIDATES:
            if Path(path).exists():
                return path
        return shutil.which("google-chrome") or shutil.which("chromium") or None

    def _http(self, path: str, timeout: float = 2.0, method: str = "GET"):
        request = urllib.request.Request(self.endpoint + path, method=method)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
        return json.loads(body) if body.strip() else None

    def alive(self) -> bool:
        try:
            self._http("/json/version", timeout=1.5)
            return True
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def available(self) -> bool:
        return self.alive() or self.binary() is not None

    def start(self) -> None:
        if self.alive():
            return
        binary = self.binary()
        if not binary:
            raise BrowserError("没找到 Chrome / Chromium / Edge：装一个，或把 [cnki] driver 改回 safari")
        self.profile.mkdir(parents=True, exist_ok=True)
        args = [
            binary,
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "about:blank",
        ]
        if self.headless:
            args.insert(1, "--headless=new")
        self.log(f"启动浏览器：Chrome 调试端口 {self.port}（配置目录 {self.profile}）")
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.time() + 20
        while time.time() < deadline:
            if self.alive():
                return
            time.sleep(0.4)
        raise BrowserError(f"Chrome 没能在 {self.port} 上开调试端口：确认没有别的程序占着这个端口")

    def _page_target(self) -> dict:
        targets = self._http("/json/list", timeout=4) or []
        pages = [item for item in targets if item.get("type") == "page" and item.get("webSocketDebuggerUrl")]
        if not pages:
            created = self._http("/json/new?url=about:blank", timeout=6, method="PUT")
            if isinstance(created, dict) and created.get("webSocketDebuggerUrl"):
                return created
            raise BrowserError("Chrome 没有可用标签页")
        return pages[0]

    def connect(self):
        if self._ws is not None:
            return self._ws
        self.start()
        url = self._forced_ws
        if not url:
            url = self._page_target()["webSocketDebuggerUrl"]
        self._ws = websocket.create_connection(url, timeout=45, max_size=16 * 1024 * 1024)
        self.call("Page.enable")
        self.call("Runtime.enable")
        return self._ws

    def call(self, method: str, **params):
        self.connect() if self._ws is None else None
        ident = next(self._ids)
        payload = {"id": ident, "method": method, "params": params}
        try:
            self._ws.send(json.dumps(payload))
            while True:
                message = json.loads(self._ws.recv())
                if message.get("id") == ident:
                    if "error" in message:
                        raise BrowserError(f"{method} 失败：{message['error'].get('message')}")
                    return message.get("result", {})
        except (websocket.WebSocketException, OSError) as exc:
            self._ws = None
            raise BrowserError(f"和 Chrome 的连接断了：{exc}") from exc

    # ---------- 页面操作 ----------

    def js(self, code: str, timeout: int = 60) -> str:
        result = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if result.get("exceptionDetails"):
            raise BrowserError("页面里执行脚本报错：" + str(result["exceptionDetails"].get("text"))[:120])
        value = result.get("result", {}).get("value")
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    def url(self) -> str:
        try:
            value = self.js("location.href", timeout=10)
            return value if isinstance(value, str) else ""
        except BrowserError:
            return ""

    def goto(self, url: str, timeout: int = 30) -> None:
        self.call("Page.navigate", url=url)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.js("document.readyState", timeout=8) in ("interactive", "complete"):
                    return
            except BrowserError:
                pass
            time.sleep(0.5)
        raise BrowserError("页面加载超时：检查 Chrome 窗口是否被关掉")

    def wait_ready(self, timeout: int = 45) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.js("document.readyState", timeout=10) == "complete":
                    return
            except BrowserError:
                pass
            time.sleep(0.6)
        raise BrowserError("页面加载超时：检查 Chrome 窗口是否被关掉")

    def open_new_tab(self, url: str, timeout: int = 30) -> None:
        """新开标签页打开 url，并把后续脚本固定在这个标签里。"""
        self.start()
        created = None
        try:
            created = self._http("/json/new?url=" + quote(url, safe=""), timeout=10, method="PUT")
        except (urllib.error.URLError, OSError, ValueError):
            created = None
        if isinstance(created, dict) and created.get("webSocketDebuggerUrl"):
            self.close()
            self._forced_ws = created["webSocketDebuggerUrl"]
            self.show()
            return
        # /json/new 不可用时退回当前标签，至少能用
        self.goto(url, timeout)

    def focus_host(self, host: str) -> str:
        """把所有后续脚本切到 URL 含 host 的那个标签页。"""
        self.start()
        targets = self._http("/json/list", timeout=4) or []
        pages = [item for item in targets if item.get("type") == "page" and item.get("webSocketDebuggerUrl")]
        for item in pages:
            if host in (item.get("url") or ""):
                if self._forced_ws != item["webSocketDebuggerUrl"]:
                    self.close()
                    self._forced_ws = item["webSocketDebuggerUrl"]
                return item.get("url") or ""
        raise BrowserError(f"没找到停在 {host} 的标签页：先在浏览器里打开知网，勾好文献再来读")

    def js_on_host(self, host: str, code: str, timeout: int = 60) -> str:
        self.focus_host(host)
        return self.js(code, timeout)

    def goto_host(self, host: str, url: str, timeout: int = 40) -> None:
        try:
            self.focus_host(host)
        except BrowserError:
            return self.open_new_tab(url, timeout)
        self.goto(url, timeout)

    def download_dir(self) -> Path:
        return self._download_dir or Path.home() / "Downloads"

    def prepare(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self._download_dir = folder
        try:
            self.call("Page.setDownloadBehavior", behavior="allow", downloadPath=str(folder))
        except BrowserError:
            try:
                self.call("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(folder), eventsEnabled=False)
            except BrowserError as exc:
                self.log(f"[警告] 没法指定下载目录，改从系统「下载」里找：{exc}")

    def probe(self) -> tuple[str, str]:
        if self.alive():
            try:
                version = self._http("/json/version", timeout=3) or {}
            except (urllib.error.URLError, OSError, ValueError):
                version = {}
            return "ok", f"已连上 {version.get('Browser', 'Chrome')}（端口 {self.port}）"
        if not self.binary():
            return "bad", "没找到 Chrome / Chromium / Edge"
        return "ok", f"Chrome 可用（{Path(self.binary()).name}），首次检索会打开窗口"

    def close(self) -> None:
        try:
            if self._ws is not None:
                self._ws.close()
        except (websocket.WebSocketException, OSError):
            pass
        self._ws = None

    def open_for_login(self, url: str = "https://kns.cnki.net/") -> None:
        """有头窗口打开知网，让用户手动登录 / 过验证；登录态会留在 profile 里。"""
        self.start()
        self.show()
        self.goto(url)

    def show(self) -> None:
        """把窗口从最小化/后台拉到前面（Chrome 没接口，靠 AppleScript 激活）。"""
        if sys.platform != "darwin" or self.headless:
            return
        try:
            subprocess.run(
                ["osascript", "-e", 'tell application "Google Chrome" to activate'],
                capture_output=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def safari_downloads_dir() -> Path:
    try:
        proc = subprocess.run(
            ["defaults", "read", "com.apple.Safari", "DownloadsPath"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        raw = proc.stdout.strip().strip('"')
        if raw:
            path = Path(raw).expanduser()
            if path.is_dir():
                return path
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / "Downloads"


def driver_for(cfg=None):
    """按配置选通道：auto 优先「能复用你已登录浏览器」的那条。

    - safari：Safari WebDriver（官方协议，复用 Safari 登录态，不走 Apple Events）
    - chrome：Chrome DevTools 协议（自带 profile，需要在这个窗口里登录一次）
    - applescript：老的 Safari AppleScript 通道，仅在明确指定时使用
    """
    choice = str((cfg.get("cnki.driver", "auto") if cfg else "auto") or "auto").lower()
    port = int(cfg.get("cnki.chrome_port", 9222) or 9222) if cfg else 9222
    profile = str(cfg.get("cnki.chrome_profile", "") or "") if cfg else ""
    headless = bool(cfg.get("cnki.chrome_headless", False)) if cfg else False
    if not profile and cfg is not None:
        # 默认把浏览器配置放在文献库里：看得见、可备份，删掉等于退出登录
        try:
            profile = str(cfg.work_dir / "browser")
        except Exception:
            profile = ""
    chrome = ChromeDriver(port=port, profile=profile or None, headless=headless)
    safari = SafariWebDriver()
    if choice in ("applescript", "safari-legacy"):
        return SafariDriver()
    if choice == "chrome":
        return chrome
    if choice == "safari":
        return safari if safari.available() else SafariDriver()
    # auto：先试 Safari AppleScript（最快、直接复用你已登录的 Safari），
    # 不通再试 Safari WebDriver，最后退回 Chrome
    legacy = SafariDriver()
    if legacy.quick_probe():
        return legacy
    if safari.available():
        return safari
    return chrome if chrome.available() else legacy


__all__ = ["BrowserError", "SafariDriver", "SafariWebDriver", "ChromeDriver", "driver_for", "os"]
