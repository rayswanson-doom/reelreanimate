"""Minimal Chrome DevTools Protocol client with zero third-party dependencies.

Pieces:
  * ``WebSocket``        - a small RFC 6455 client (masking, fragmentation, ping/pong, close) on ``socket``.
  * ``CDPConnection``    - request/response id matching, flat-session routing and event callbacks over a WebSocket.
  * ``find_browser``     - locates chrome / msedge / chromium (env override, Windows paths, PATH).
  * ``Browser``/``Page`` - launch a headless Chromium-family browser and drive pages (navigate, evaluate, screenshot).

Everything is stdlib only, so it runs the same on Windows and Linux/macOS.
"""
from __future__ import annotations

import atexit
import base64
import hashlib
import itertools
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

__all__ = [
    "BrowserNotFound", "BrowserLaunchError", "CDPError", "CDPClosed", "NavigationError", "WebSocketError",
    "WebSocket", "CDPConnection", "Browser", "Page", "find_browser", "kill_process_tree", "pid_alive",
]

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_OP_CONT, _OP_TEXT, _OP_BINARY, _OP_CLOSE, _OP_PING, _OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class BrowserNotFound(RuntimeError):
    """No Chrome / Edge / Chromium executable could be located."""


class BrowserLaunchError(RuntimeError):
    """The browser process started but did not expose a DevTools endpoint."""


class WebSocketError(ConnectionError):
    """Handshake or framing failure on the WebSocket."""


class CDPError(RuntimeError):
    """The browser answered a CDP command with an error (or a page script threw)."""


class CDPClosed(CDPError, ConnectionError):
    """The DevTools connection closed while a command was outstanding."""


class NavigationError(CDPError):
    """A page failed to load."""


# --------------------------------------------------------------------------------------------------------------------
# WebSocket client (RFC 6455)
# --------------------------------------------------------------------------------------------------------------------
class WebSocket:
    """Blocking WebSocket client. ``recv`` is meant for one reader thread; ``send_*`` may be called from any thread."""

    def __init__(self, url: str, timeout: float = 10.0, max_message: int = 1 << 30) -> None:
        parts = urlsplit(url)
        if parts.scheme != "ws":
            raise WebSocketError(f"only ws:// URLs are supported, got {url!r}")
        self.max_message = max_message
        self._send_lock = threading.Lock()
        self._buf = b""
        self._closed = False
        self._close_sent = False
        host, port = parts.hostname or "127.0.0.1", parts.port or 80
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            self._handshake(f"{host}:{port}", path)
        except Exception:
            self.sock.close()
            raise
        self.sock.settimeout(None)

    def _handshake(self, hostport: str, path: str) -> None:
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode("ascii"))
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WebSocketError("connection closed during WebSocket handshake")
            data += chunk
            if len(data) > 65536:
                raise WebSocketError("oversized handshake response")
        head, _, self._buf = data.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        if len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
            raise WebSocketError(f"WebSocket upgrade refused: {lines[0]}")
        headers = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:])}
        expect = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode()).digest()).decode()
        if headers.get("sec-websocket-accept") != expect:
            raise WebSocketError("bad Sec-WebSocket-Accept in handshake response")

    # -- sending ---------------------------------------------------------------------------------------------------
    def _send_frame(self, opcode: int, payload: bytes) -> None:
        n = len(payload)
        head = bytearray([0x80 | opcode])
        if n < 126:
            head.append(0x80 | n)
        elif n < 1 << 16:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        if n:  # XOR the whole payload at once via big ints: far faster than a Python loop for MB-sized frames
            m = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
            payload = (int.from_bytes(payload, "big") ^ m).to_bytes(n, "big")
        with self._send_lock:
            if self._closed:
                raise WebSocketError("socket is closed")
            self.sock.sendall(bytes(head) + payload)

    def send_text(self, text: str) -> None:
        self._send_frame(_OP_TEXT, text.encode("utf-8"))

    def send_binary(self, data: bytes) -> None:
        self._send_frame(_OP_BINARY, data)

    def ping(self, data: bytes = b"") -> None:
        self._send_frame(_OP_PING, data)

    # -- receiving -------------------------------------------------------------------------------------------------
    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise WebSocketError("connection closed by peer")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read_frame(self) -> tuple[bool, int, bytes]:
        b0, b1 = self._read_exact(2)
        fin, opcode, masked, n = bool(b0 & 0x80), b0 & 0x0F, bool(b1 & 0x80), b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._read_exact(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._read_exact(8))[0]
        if n > self.max_message:
            raise WebSocketError(f"frame of {n} bytes exceeds limit")
        mask = self._read_exact(4) if masked else b""
        payload = self._read_exact(n) if n else b""
        if masked and n:
            m = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
            payload = (int.from_bytes(payload, "big") ^ m).to_bytes(n, "big")
        return fin, opcode, payload

    def recv(self) -> str | bytes | None:
        """Next complete message (``str`` for text, ``bytes`` for binary), or ``None`` once the peer closed."""
        parts: list[bytes] = []
        kind = _OP_TEXT
        total = 0
        while True:
            try:
                fin, op, payload = self._read_frame()
            except (OSError, WebSocketError):
                self._mark_closed()
                return None
            if op == _OP_PING:
                try:
                    self._send_frame(_OP_PONG, payload)
                except (OSError, WebSocketError):
                    pass
            elif op == _OP_PONG:
                continue
            elif op == _OP_CLOSE:
                if not self._close_sent:
                    try:
                        self._close_sent = True
                        self._send_frame(_OP_CLOSE, payload[:2])
                    except (OSError, WebSocketError):
                        pass
                self._mark_closed()
                return None
            elif op in (_OP_TEXT, _OP_BINARY, _OP_CONT):
                if op != _OP_CONT:
                    kind, parts, total = op, [], 0
                parts.append(payload)
                total += len(payload)
                if total > self.max_message:
                    self._mark_closed()
                    return None
                if fin:
                    data = b"".join(parts)
                    return data.decode("utf-8") if kind == _OP_TEXT else data
            else:
                self._mark_closed()
                raise WebSocketError(f"unknown opcode {op}")

    def _mark_closed(self) -> None:
        self._closed = True
        try:
            self.sock.close()
        except OSError:
            pass

    def close(self, code: int = 1000) -> None:
        """Send a close frame (once) and shut the socket; safe to call from any thread, repeatedly."""
        if not self._close_sent and not self._closed:
            self._close_sent = True
            try:
                self._send_frame(_OP_CLOSE, struct.pack(">H", code))
            except (OSError, WebSocketError):
                pass
        self._closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # unblocks a reader thread parked in recv()
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# --------------------------------------------------------------------------------------------------------------------
# CDP connection
# --------------------------------------------------------------------------------------------------------------------
class CDPConnection:
    """JSON-RPC over a WebSocket: matches replies to ids, routes events to callbacks, supports flat sessions."""

    def __init__(self, ws_url: str) -> None:
        self.ws = WebSocket(ws_url)
        self._ids = itertools.count(1)
        self._pending: dict[int, Future] = {}
        self._handlers: dict[tuple[str, str], list[Callable[[dict], None]]] = {}
        self._lock = threading.Lock()
        self._closed = False
        self._reader = threading.Thread(target=self._read_loop, name="cdp-reader", daemon=True)
        self._reader.start()

    @property
    def closed(self) -> bool:
        return self._closed

    def _read_loop(self) -> None:
        try:
            while True:
                raw = self.ws.recv()
                if raw is None:
                    break
                try:
                    msg = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if "id" in msg:
                    with self._lock:
                        fut = self._pending.pop(msg["id"], None)
                    if fut is not None:
                        if "error" in msg:
                            fut.set_exception(CDPError(f"{msg['error'].get('message')} ({msg['error'].get('code')})"))
                        else:
                            fut.set_result(msg.get("result", {}))
                elif "method" in msg:
                    with self._lock:
                        cbs = list(self._handlers.get((msg.get("sessionId", ""), msg["method"]), ()))
                    for cb in cbs:
                        try:
                            cb(msg.get("params", {}))
                        except Exception as exc:  # a faulty callback must not kill the reader
                            print(f"[cdp] handler for {msg['method']} failed: {exc!r}", file=sys.stderr)
        finally:
            self._closed = True
            with self._lock:
                pending, self._pending = list(self._pending.values()), {}
            for fut in pending:
                if not fut.done():
                    fut.set_exception(CDPClosed("DevTools connection closed"))

    def send(self, method: str, params: dict | None = None, session_id: str | None = None,
             timeout: float | None = None) -> dict:
        """Run a CDP command and return its ``result``. ``timeout=None`` waits until the browser answers or dies."""
        if self._closed:
            raise CDPClosed("DevTools connection closed")
        mid = next(self._ids)
        fut: Future = Future()
        with self._lock:
            self._pending[mid] = fut
        msg: dict[str, Any] = {"id": mid, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        try:
            self.ws.send_text(json.dumps(msg, separators=(",", ":")))
        except (OSError, WebSocketError) as exc:
            with self._lock:
                self._pending.pop(mid, None)
            raise CDPClosed(f"cannot send {method}: {exc}") from exc
        try:
            return fut.result(timeout)
        except FutureTimeout:
            with self._lock:
                self._pending.pop(mid, None)
            raise TimeoutError(f"CDP command {method} timed out after {timeout}s") from None

    def on(self, method: str, callback: Callable[[dict], None], session_id: str | None = None) -> Callable[[], None]:
        """Subscribe to an event; returns a function that unsubscribes. Callbacks run on the reader thread: keep short."""
        key = (session_id or "", method)
        with self._lock:
            self._handlers.setdefault(key, []).append(callback)

        def off() -> None:
            with self._lock:
                try:
                    self._handlers.get(key, []).remove(callback)
                except ValueError:
                    pass
        return off

    def close(self) -> None:
        self._closed = True
        self.ws.close()
        self._reader.join(timeout=2)


# --------------------------------------------------------------------------------------------------------------------
# Finding and launching the browser
# --------------------------------------------------------------------------------------------------------------------
def _is_file(p: str | None) -> bool:
    return bool(p) and os.path.isfile(p)  # type: ignore[arg-type]


def find_browser(explicit: str | None = None) -> str:
    """Path of a Chromium-family browser.

    Order: ``explicit`` argument, ``REELREANIMATE_BROWSER``, ``CHROME_PATH``, then per platform: Windows
    (Program Files, Program Files (x86), %LOCALAPPDATA%: chrome.exe then msedge.exe), macOS app bundles, and finally
    ``PATH`` (google-chrome, chromium, ...) plus Playwright's cache. Raises ``BrowserNotFound`` with an actionable
    message when nothing exists.
    """
    tried: list[str] = []
    for label, val in (("--chrome argument", explicit), ("REELREANIMATE_BROWSER", os.environ.get("REELREANIMATE_BROWSER")),
                       ("CHROME_PATH", os.environ.get("CHROME_PATH"))):
        if val:
            if _is_file(val):
                return val
            tried.append(f"{label}={val} (file not found)")
    cands: list[str] = []
    if os.name == "nt":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        roots += [r"C:\Program Files", r"C:\Program Files (x86)"]
        for root in [r for r in roots if r]:
            cands.append(os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"))
        for root in [r for r in roots if r]:
            cands.append(os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"))
        for root in [r for r in roots if r]:
            cands.append(os.path.join(root, "Chromium", "Application", "chrome.exe"))
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    for c in cands:
        if _is_file(c):
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "microsoft-edge",
                 "microsoft-edge-stable", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    pw = Path.home() / ".cache" / "ms-playwright"
    if pw.is_dir():
        for d in sorted(pw.glob("chromium-*"), reverse=True):
            for sub in ("chrome-linux64/chrome", "chrome-linux/chrome"):
                if (d / sub).is_file():
                    return str(d / sub)
    raise BrowserNotFound(
        "No Chrome, Edge or Chromium browser was found. Install Google Chrome (https://www.google.com/chrome/) or use "
        "Microsoft Edge, or point REELREANIMATE_BROWSER (or CHROME_PATH) at the browser executable, e.g. "
        + (r'set REELREANIMATE_BROWSER=C:\Program Files\Google\Chrome\Application\chrome.exe'
           if os.name == "nt" else "export REELREANIMATE_BROWSER=/usr/bin/google-chrome")
        + (". Looked at: " + "; ".join(tried) if tried else "."))


def pid_alive(pid: int) -> bool:
    """Whether a process exists. (Never ``os.kill(pid, 0)`` on Windows: there it would terminate the process.)"""
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return k32.GetLastError() == 5  # access denied: exists
        try:
            code = ctypes.c_ulong()
            return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def kill_process_tree(proc: subprocess.Popen) -> None:
    """Terminate a child we started and its descendants. Only ever touches ``proc``'s own pid."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        try:
            os.killpg(proc.pid, 15)  # started with start_new_session, so the group is exactly our browser tree
        except OSError:
            proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            if os.name != "nt":
                os.killpg(proc.pid, 9)
            else:
                proc.kill()
        except OSError:
            proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _sweep_stale_profiles(max_age_s: float = 6 * 3600) -> None:
    """Remove temp profiles of browsers killed mid-run (they otherwise pile up, GBs each over time)."""
    tmp = tempfile.gettempdir()
    try:
        for name in os.listdir(tmp):
            if name.startswith(("reelreanimate_chrome_", "puppeteer_dev_chrome_profile-")):
                p = os.path.join(tmp, name)
                if os.path.isdir(p) and time.time() - os.path.getmtime(p) > max_age_s:
                    shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass


_LIVE_BROWSERS: "set[Browser]" = set()


@atexit.register
def _close_leftover_browsers() -> None:
    for b in list(_LIVE_BROWSERS):
        try:
            b.close()
        except Exception:
            pass


class Browser:
    """A headless Chromium-family browser controlled over raw CDP. Use as a context manager."""

    def __init__(self, executable: str | None = None, *, extra_args: list[str] | tuple[str, ...] = (),
                 window_size: tuple[int, int] = (1920, 1080), launch_timeout: float = 30.0,
                 sandbox: bool | None = None) -> None:
        """``sandbox=None`` disables Chrome's sandbox only when running as root on Linux (Chrome refuses to start otherwise)."""
        self.executable = find_browser(executable)
        self.extra_args = list(extra_args)
        self.window_size = window_size
        self.launch_timeout = launch_timeout
        if sandbox is None:
            sandbox = not (sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0)
            if os.environ.get("REELREANIMATE_NO_SANDBOX"):
                sandbox = False
        self.sandbox = sandbox
        self.proc: subprocess.Popen | None = None
        self.conn: CDPConnection | None = None
        self.profile_dir: str | None = None
        self._log_path: str | None = None
        self._closed = False
        self._pages: list[Page] = []

    # -- lifecycle -------------------------------------------------------------------------------------------------
    def launch_args(self) -> list[str]:
        w, h = self.window_size
        args = [
            "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profile_dir}",
            "--disable-gpu", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",  # CPU-only; WebGL via SwiftShader
            "--hide-scrollbars", "--mute-audio", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-default-apps",
            "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows", "--autoplay-policy=no-user-gesture-required",
            "--allow-file-access-from-files", f"--window-size={w},{h}", "--force-color-profile=srgb",
        ]
        if not self.sandbox:
            args += ["--no-sandbox", "--disable-dev-shm-usage"]
        return args + self.extra_args + ["about:blank"]

    def start(self) -> "Browser":
        if self.proc is not None:
            return self
        _sweep_stale_profiles()
        self.profile_dir = tempfile.mkdtemp(prefix="reelreanimate_chrome_")
        fd, self._log_path = tempfile.mkstemp(prefix="reelreanimate_chrome_log_", suffix=".txt")
        log = os.fdopen(fd, "wb")
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            kwargs["start_new_session"] = True
        try:
            self.proc = subprocess.Popen([self.executable, *self.launch_args()], stdin=subprocess.DEVNULL, stdout=log,
                                         stderr=log, **kwargs)
        except OSError as exc:
            log.close()
            self._cleanup_files()
            raise BrowserLaunchError(f"could not start {self.executable}: {exc}") from exc
        finally:
            log.close()
        _LIVE_BROWSERS.add(self)
        try:
            ws_url = self._wait_for_endpoint()
            self.conn = CDPConnection(ws_url)
        except BaseException:
            self.close()
            raise
        return self

    def _wait_for_endpoint(self) -> str:
        assert self.proc and self.profile_dir
        port_file = os.path.join(self.profile_dir, "DevToolsActivePort")
        deadline = time.time() + self.launch_timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise BrowserLaunchError(f"{self.executable} exited with code {self.proc.returncode} before opening "
                                         f"DevTools.\n{self._log_tail()}")
            try:
                with open(port_file, encoding="utf-8") as f:
                    lines = f.read().split("\n")
                if len(lines) >= 2 and lines[0].strip().isdigit() and lines[1].strip():
                    return f"ws://127.0.0.1:{int(lines[0])}{lines[1].strip()}"
            except OSError:
                pass
            time.sleep(0.05)
        raise BrowserLaunchError(f"timed out after {self.launch_timeout:.0f}s waiting for {self.executable} to open "
                                 f"DevTools.\n{self._log_tail()}")

    def _log_tail(self) -> str:
        try:
            with open(self._log_path or "", "rb") as f:
                return f.read()[-1500:].decode("utf-8", "replace")
        except OSError:
            return ""

    def _cleanup_files(self) -> None:
        for _ in range(10):  # Windows keeps profile files locked for a moment after the process exits
            if not self.profile_dir or not os.path.exists(self.profile_dir):
                break
            shutil.rmtree(self.profile_dir, ignore_errors=True)
            if os.path.exists(self.profile_dir):
                time.sleep(0.3)
        if self._log_path:
            try:
                os.remove(self._log_path)
            except OSError:
                pass

    def close(self) -> None:
        """Ask the browser to quit, then make sure the process tree it owns is gone and the profile is deleted."""
        if self._closed:
            return
        self._closed = True
        _LIVE_BROWSERS.discard(self)
        if self.conn is not None and not self.conn.closed:
            try:
                self.conn.send("Browser.close", timeout=3)
            except Exception:
                pass
        if self.proc is not None:
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            kill_process_tree(self.proc)
        if self.conn is not None:
            self.conn.close()
        self._cleanup_files()

    def __enter__(self) -> "Browser":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- pages -----------------------------------------------------------------------------------------------------
    def new_page(self, url: str = "about:blank", *, width: int | None = None, height: int | None = None) -> "Page":
        """Open a new tab (its own target) and return a ``Page`` bound to it."""
        if self.conn is None:
            raise CDPError("browser is not started")
        tid = self.conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        sid = self.conn.send("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        page = Page(self, tid, sid)
        self._pages.append(page)
        if width and height:
            page.set_viewport(width, height)
        if url != "about:blank":
            page.navigate(url)
        return page

    @property
    def version(self) -> str:
        assert self.conn
        return self.conn.send("Browser.getVersion").get("product", "")


class Page:
    """One browser tab. Thread-safe for concurrent commands; keep one thread per page for sanity."""

    def __init__(self, browser: Browser, target_id: str, session_id: str) -> None:
        self.browser, self.target_id, self.session_id = browser, target_id, session_id
        self.conn = browser.conn
        assert self.conn
        self.logs: list[tuple[str, str]] = []
        self.on_console: Callable[[str, str], None] | None = None
        self._load = threading.Event()
        self._inflight: set[str] = set()
        self._last_net = time.time()
        self._net_lock = threading.Lock()
        self._lock = threading.Lock()
        c = self.conn
        sid = session_id
        c.on("Page.loadEventFired", lambda p: self._load.set(), sid)
        c.on("Runtime.consoleAPICalled", self._on_console, sid)
        c.on("Runtime.exceptionThrown", self._on_exception, sid)
        c.on("Network.requestWillBeSent", lambda p: self._net(p["requestId"], True), sid)
        c.on("Network.loadingFinished", lambda p: self._net(p["requestId"], False), sid)
        c.on("Network.loadingFailed", lambda p: self._net(p["requestId"], False), sid)
        self.send("Page.enable")
        self.send("Runtime.enable")
        self.send("Emulation.setFocusEmulationEnabled", {"enabled": True})  # keep rAF/timers alive in background tabs

    # -- plumbing --------------------------------------------------------------------------------------------------
    def send(self, method: str, params: dict | None = None, timeout: float | None = None) -> dict:
        return self.conn.send(method, params, session_id=self.session_id, timeout=timeout)  # type: ignore[union-attr]

    def _net(self, rid: str, start: bool) -> None:
        with self._net_lock:
            (self._inflight.add if start else self._inflight.discard)(rid)
            self._last_net = time.time()

    def _on_console(self, p: dict) -> None:
        text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
        self._log(p.get("type", "log"), text)

    def _on_exception(self, p: dict) -> None:
        d = p.get("exceptionDetails", {})
        self._log("pageerror", (d.get("exception") or {}).get("description") or d.get("text", "exception"))

    def _log(self, kind: str, text: str) -> None:
        self.logs.append((kind, text))
        if len(self.logs) > 500:
            del self.logs[:100]
        if self.on_console:
            self.on_console(kind, text)

    # -- navigation ------------------------------------------------------------------------------------------------
    def navigate(self, url: str, wait: str = "load", timeout: float = 30.0) -> None:
        """Load ``url``. ``wait`` is ``'load'``, ``'networkidle0'`` (load + 500 ms with no requests) or ``'none'``."""
        deadline = time.time() + timeout
        self._load.clear()
        if wait == "networkidle0":
            self.send("Network.enable")
            with self._net_lock:
                self._inflight.clear()
                self._last_net = time.time()
        try:
            res = self.send("Page.navigate", {"url": url}, timeout=timeout)
            if res.get("errorText"):
                raise NavigationError(f"{url}: {res['errorText']}")
            if wait == "none":
                return
            if not self._load.wait(max(0.0, deadline - time.time())):
                raise TimeoutError(f"navigation to {url} timed out after {timeout:.0f}s")
            if wait == "networkidle0":
                while True:
                    with self._net_lock:
                        idle = not self._inflight and time.time() - self._last_net >= 0.5
                    if idle:
                        break
                    if time.time() > deadline:
                        raise TimeoutError(f"network never went idle within {timeout:.0f}s loading {url}")
                    time.sleep(0.05)
        finally:
            if wait == "networkidle0" and not self.conn.closed:  # type: ignore[union-attr]
                try:
                    self.send("Network.disable")
                except CDPError:
                    pass

    def block_urls(self, patterns: list[str]) -> None:
        """Refuse requests whose URL matches these ``*`` patterns (used to keep audio from stalling page load)."""
        self.send("Network.enable")
        self.send("Network.setBlockedURLs", {"urls": patterns})

    # -- scripting -------------------------------------------------------------------------------------------------
    def evaluate(self, expression: str, await_promise: bool = True, timeout: float | None = None) -> Any:
        """Evaluate JS in the page and return the JSON value. Raises ``CDPError`` if the script throws."""
        res = self.send("Runtime.evaluate", {"expression": expression, "awaitPromise": await_promise,
                                             "returnByValue": True, "userGesture": True}, timeout=timeout)
        exc = res.get("exceptionDetails")
        if exc:
            desc = (exc.get("exception") or {}).get("description") or exc.get("text", "script error")
            raise CDPError(f"page script failed: {desc}")
        return res.get("result", {}).get("value")

    def call(self, function: str, *args: Any, timeout: float | None = None) -> Any:
        """Call a global JS function by name/expression with JSON-serialisable arguments, awaiting promises."""
        js_args = ",".join("undefined" if a is None else json.dumps(a) for a in args)
        return self.evaluate(f"({function})({js_args})", True, timeout)

    def wait_for(self, expression: str, timeout: float = 30.0, poll: float = 0.05) -> Any:
        """Poll until ``expression`` is truthy; returns its value, raises ``TimeoutError`` otherwise."""
        deadline = time.time() + timeout
        last: Exception | None = None
        while True:
            try:
                val = self.evaluate(expression, await_promise=False)
                if val:
                    return val
            except CDPError as exc:
                if isinstance(exc, CDPClosed):
                    raise
                last = exc
            if time.time() >= deadline:
                raise TimeoutError(f"timed out after {timeout:.0f}s waiting for: {expression}"
                                   + (f" (last error: {last})" if last else ""))
            time.sleep(poll)

    # -- rendering -------------------------------------------------------------------------------------------------
    def set_viewport(self, width: int, height: int, dpr: float = 1.0, mobile: bool = False) -> None:
        self.send("Emulation.setDeviceMetricsOverride", {"width": int(width), "height": int(height),
                                                         "deviceScaleFactor": float(dpr), "mobile": mobile})

    def screenshot(self, fmt: str = "png", quality: int | None = None,
                   clip: tuple[float, float, float, float] | dict | None = None) -> bytes:
        """Capture the viewport (or ``clip`` = (x, y, w, h) in CSS px) as PNG or JPEG bytes."""
        fmt = "jpeg" if fmt in ("jpg", "jpeg") else fmt
        if fmt not in ("png", "jpeg", "webp"):
            raise ValueError(f"unsupported screenshot format {fmt!r}")
        params: dict[str, Any] = {"format": fmt, "fromSurface": True}
        if quality is not None and fmt != "png":
            params["quality"] = int(quality)
        if clip is not None:
            x, y, w, h = (clip["x"], clip["y"], clip["width"], clip["height"]) if isinstance(clip, dict) else clip
            params["clip"] = {"x": x, "y": y, "width": w, "height": h, "scale": 1}
        return base64.b64decode(self.send("Page.captureScreenshot", params)["data"])

    def close(self) -> None:
        try:
            if not self.conn.closed:  # type: ignore[union-attr]
                self.conn.send("Target.closeTarget", {"targetId": self.target_id}, timeout=5)  # type: ignore[union-attr]
        except (CDPError, TimeoutError):
            pass
        try:
            self.browser._pages.remove(self)
        except ValueError:
            pass
