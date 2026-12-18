"""ReelReanimate launcher (the PyInstaller entry point).

    ReelReanimate.exe                      start the server on 127.0.0.1:4318, open the browser, stop children on exit
    ReelReanimate.exe --py script.py ...   run a Python script with this exe's interpreter (agents use it: the target
                                           machine has no Python, so `reelpy script.py` re-enters the exe)
    ReelReanimate.exe --no-browser         start without opening the browser
"""
from __future__ import annotations

import multiprocessing
import os
import runpy
import sys
import threading
import time
import urllib.request
import webbrowser

HOST, PORT = "127.0.0.1", int(os.environ.get("PORT") or 4318)


def run_script(argv: list[str]) -> int:
    """`--py script.py args...` / `--py -m module args...`: behave like `python`."""
    if not argv:
        print("usage: --py script.py [args...] | --py -m module [args...]", file=sys.stderr)
        return 2
    if argv[0] == "-m" and len(argv) > 1:
        sys.argv = argv[1:]
        runpy.run_module(argv[1], run_name="__main__", alter_sys=True)
        return 0
    sys.argv = argv
    sys.path.insert(0, os.path.dirname(os.path.abspath(argv[0])))
    runpy.run_path(argv[0], run_name="__main__")
    return 0


def wait_healthy(timeout: float = 60.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/health", timeout=2) as r:   # noqa: S310 (loopback)
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.3)
    return False


def main() -> int:
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    if args and args[0] == "--py":
        return run_script(args[1:])
    if getattr(sys, "frozen", False):   # a windowed build has no console: send output somewhere harmless
        sys.stdout = sys.stdout or open(os.devnull, "w")
        sys.stderr = sys.stderr or open(os.devnull, "w")
    open_browser = "--no-browser" not in args

    import uvicorn

    from src import app as server
    from src.store import dir_of  # noqa: F401  (import errors show up here, before the server thread starts)
    from src.jobs import stop_all

    cfg = uvicorn.Config(server.app, host=HOST, port=PORT, log_level="warning")
    srv = uvicorn.Server(cfg)
    srv.install_signal_handlers = lambda: None   # we are not on the main thread of the server; Ctrl+C is handled below
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    if not wait_healthy():
        print(f"ReelReanimate did not start on {HOST}:{PORT} (is the port in use?)", file=sys.stderr)
        return 1
    url = f"http://localhost:{PORT}"
    print(f"ReelReanimate -> {url}   (Ctrl+C to quit)")
    if open_browser:
        webbrowser.open(url)
    try:
        while t.is_alive():
            t.join(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()          # agents, renders and ffmpeg children first
        srv.should_exit = True
        t.join(5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
