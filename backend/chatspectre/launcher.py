"""Start the API, the worker and the dashboard together in one console.

    start.cmd                (Windows, from the repo root; or double-click it)
    ./start.sh               (macOS / Linux)
    uv run chatspectre       (from backend/)

Output from all three is shown with a colored prefix. Ctrl+C stops all of them, including their child
processes, so nothing is left holding a port. If one of them exits, the others are stopped too.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from dataclasses import dataclass

from .config import REPO_ROOT, settings

BACKEND = REPO_ROOT / "backend"
FRONTEND = REPO_ROOT / "frontend"
WINDOWS = os.name == "nt"

RESET = "\033[0m"
DIM = "\033[2m"
BOLD = "\033[1m"
RED = "\033[31m"
YELLOW = "\033[33m"

_print_lock = threading.Lock()


def say(text: str, color: str = BOLD) -> None:
    with _print_lock:
        print(f"{color}{text}{RESET}", flush=True)


@dataclass
class Service:
    name: str
    color: str
    cmd: list[str]
    cwd: str
    proc: subprocess.Popen | None = None

    def start(self, env: dict[str, str]) -> None:
        kwargs: dict = {}
        if WINDOWS:
            # Own process group, so Ctrl+Break can be sent to this service alone for a clean stop.
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        self.proc = subprocess.Popen(
            self.cmd,
            cwd=self.cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **kwargs,
        )
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc and self.proc.stdout
        tag = f"{self.color}{self.name:>6} |{RESET} "
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line:
                with _print_lock:
                    print(tag + line, flush=True)

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def ask_to_stop(self) -> None:
        if not self.running:
            return
        assert self.proc
        try:
            if WINDOWS:
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(self.proc.pid, signal.SIGINT)
        except OSError:
            pass

    def kill_tree(self) -> None:
        if not self.running:
            return
        assert self.proc
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True)
        else:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                pass


def tie_children_to_this_process() -> None:
    """Windows: put this process in a job object that kills every member when the job's last handle closes.

    Children inherit the job, so if the launcher dies without cleaning up (End task, a crash), Windows stops
    the API, worker and dashboard with it instead of leaving them running and holding their ports.
    """
    if not WINDOWS:
        return
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class BASIC_LIMITS(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class EXTENDED_LIMITS(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BASIC_LIMITS),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return
    limits = EXTENDED_LIMITS()
    limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel32.SetInformationJobObject(
        wintypes.HANDLE(job), 9, ctypes.byref(limits), ctypes.sizeof(limits)  # 9 = JobObjectExtendedLimitInformation
    )
    if ok and kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(kernel32.GetCurrentProcess())):
        tie_children_to_this_process.job = job  # keep the handle open for as long as the launcher lives
    else:
        say("Could not tie the services to the launcher; if it is killed they may keep running.", YELLOW)


def port_in_use(port: int) -> bool:
    """True if anything listens on the port, over IPv4 or IPv6 (Node's "localhost" is often ::1 only)."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            pass
    return False


def wait_for(url: str, timeout_s: float, services: list[Service]) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline and all(s.running for s in services):
        try:
            with urllib.request.urlopen(url, timeout=2):
                return True
        except Exception:
            time.sleep(0.5)
    return False


def ensure_frontend_deps() -> bool:
    if (FRONTEND / "node_modules" / "vite").is_dir():
        return True
    pnpm = shutil.which("pnpm")
    if not pnpm:
        say("frontend/node_modules is missing and pnpm was not found. Install pnpm, then run `pnpm install` in frontend/.", RED)
        return False
    say("Installing dashboard dependencies (first run only)…")
    return subprocess.run([pnpm, "install"], cwd=FRONTEND).returncode == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the ChatSpectre API, worker and dashboard.")
    parser.add_argument("--no-browser", action="store_true", help="don't open the dashboard in a browser")
    parser.add_argument("--no-worker", action="store_true", help="start only the API and dashboard (browse data, no recording)")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=5173)
    args = parser.parse_args()
    api_port, web_port = args.api_port, args.web_port

    if WINDOWS:
        os.system("")  # turn on ANSI colors in the Windows console
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]

    busy = [p for p in (api_port, web_port) if port_in_use(p)]
    if busy:
        say(
            f"Port {' and '.join(map(str, busy))} already in use: ChatSpectre may already be running in another window. "
            "Close it (or end the leftover python/node process) and try again.",
            RED,
        )
        sys.exit(1)
    node = shutil.which("node")
    if not node:
        say("Node.js was not found on PATH; the dashboard needs it.", RED)
        sys.exit(1)
    if not ensure_frontend_deps():
        sys.exit(1)
    if not settings.youtube_api_key:
        say("No YOUTUBE_API_KEY in .env: you can browse recorded data, but not add channels or find streams.", YELLOW)

    env = {
        **os.environ,
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "FORCE_COLOR": "1",
        "CHATSPECTRE_API": f"http://127.0.0.1:{api_port}",  # where the dashboard's dev server sends /api
    }
    services = [
        Service("api", "\033[36m", [sys.executable, "-m", "uvicorn", "chatspectre.api.main:app", "--port", str(api_port)], str(BACKEND)),
        Service("worker", "\033[35m", [sys.executable, "-m", "chatspectre.worker"], str(BACKEND)),
        # Vite through node directly: going through pnpm's wrapper leaves node running after Ctrl+C on Windows.
        Service("web", "\033[32m", [node, str(FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"), "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"], str(FRONTEND)),
    ]
    if args.no_worker:
        services = [s for s in services if s.name != "worker"]

    stopping = threading.Event()

    def request_stop(*_: object) -> None:
        stopping.set()

    signal.signal(signal.SIGINT, request_stop)
    if WINDOWS:
        signal.signal(signal.SIGBREAK, request_stop)
    else:
        signal.signal(signal.SIGTERM, request_stop)

    tie_children_to_this_process()
    for service in services:
        service.start(env)

    def announce() -> None:
        url = f"http://localhost:{web_port}"
        if wait_for(f"http://127.0.0.1:{api_port}/api/health", 60, services) and wait_for(url, 60, services):
            say(f"\nChatSpectre is running at {url}  (Ctrl+C stops everything)\n")
            if not args.no_browser:
                webbrowser.open(url)

    threading.Thread(target=announce, daemon=True).start()

    crashed = False
    try:
        while not stopping.is_set():
            exited = [s for s in services if not s.running]
            if exited:
                code = exited[0].proc.returncode if exited[0].proc else "?"
                say(f"{exited[0].name} exited (code {code}); stopping the others.", RED)
                crashed = True
                break
            time.sleep(0.3)
    finally:
        say("Stopping… (the worker saves anything it is still recording)", DIM)
        for service in services:
            service.ask_to_stop()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and any(s.running for s in services):
            time.sleep(0.2)
        for service in services:
            service.kill_tree()
        say("Stopped.", DIM)
    if crashed:
        sys.exit(1)


if __name__ == "__main__":
    main()
