"""Start TradeForge's backend and frontend together, in one window.

    python start_tradeforge.py      (or double-click start_tradeforge.bat)

Ctrl+C stops both. A part that is already running is left alone and reused,
so running this twice never starts a second set of bots.
"""
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "Backend" / "engine" / "src"
FRONTEND_DIR = ROOT / "Frontend"
VITE = FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js"

API_PORT = 8001  # SignalForge uses 8000
UI_PORT = 5173   # the only UI port the backend's CORS list allows
API_URL = f"http://127.0.0.1:{API_PORT}"
UI_URL = f"http://localhost:{UI_PORT}"
API_TITLE = "TradeForge Trading Engine"  # the FastAPI title in main.py

START_TIMEOUT = 120  # seconds; the database connection can be slow
STOP_TIMEOUT = 20


def say(text):
    print(f"[TradeForge] {text}", flush=True)


def port_open(port):
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            pass
    return False


def fetch(url):
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(url, timeout=5) as reply:
            return reply.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return ""


def backend_ready():
    try:
        return json.loads(fetch(f"{API_URL}/openapi.json"))["info"]["title"] == API_TITLE
    except (ValueError, KeyError, TypeError):
        return False


def frontend_ready():
    return "tradeforge" in fetch(UI_URL).lower()


def already_running(name, port, ready):
    """True if this part is up, False if its port is free. Exits if another program has it."""
    if not port_open(port):
        return False
    if ready():
        say(f"{name} is already running on port {port}, so I'm using that one.")
        return True
    sys.exit(f"[TradeForge] Port {port} is taken by something that isn't answering as the "
             f"TradeForge {name.lower()}. Close it and try again.")


def wait_until(ready, process):
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if ready():
            return True
        if process and process.poll() is not None:
            return False
        time.sleep(1)
    return False


def stop(processes):
    """Ctrl+C reaches the children too, so let them close cleanly before forcing it."""
    deadline = time.monotonic() + STOP_TIMEOUT
    for process in processes:
        try:
            process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            if os.name == "nt":  # /T also stops the worker that --reload starts
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True)
            else:
                process.terminate()


def main():
    have_backend = already_running("Backend", API_PORT, backend_ready)
    have_frontend = already_running("Frontend", UI_PORT, frontend_ready)

    # Check everything before starting anything, so nothing is left half running.
    node = shutil.which("node")
    if not have_backend and importlib.util.find_spec("uvicorn") is None:
        sys.exit("[TradeForge] This Python has no uvicorn. Run: "
                 f'"{sys.executable}" -m pip install -r Backend\\engine\\requirements.txt')
    if not have_frontend and not node:
        sys.exit("[TradeForge] Node.js was not found. Install it from https://nodejs.org")
    if not have_frontend and not VITE.exists():
        sys.exit("[TradeForge] The frontend packages are missing. Run: cd Frontend; npm.cmd install")

    backend = frontend = None
    try:
        if not have_backend:
            say(f"Starting the backend on {API_URL} ...")
            backend = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "main:app", "--reload", "--port", str(API_PORT)],
                cwd=BACKEND_DIR)
        if not have_frontend:
            say(f"Starting the frontend on {UI_URL} ...")
            frontend = subprocess.Popen(
                [node, str(VITE), "--port", str(UI_PORT), "--strictPort"],
                cwd=FRONTEND_DIR, stdin=subprocess.DEVNULL,
                env={**os.environ, "VITE_API_URL": API_URL})

        backend_ok = wait_until(backend_ready, backend)
        frontend_ok = wait_until(frontend_ready, frontend)
        if frontend_ok:
            webbrowser.open(UI_URL)
        if backend_ok and frontend_ok:
            say(f"Ready: {UI_URL}")
        if not backend_ok:
            say("The backend did not come up. The reason is in the messages above.")
        if not frontend_ok:
            say("The frontend did not come up. The reason is in the messages above.")

        running = {"backend": backend, "frontend": frontend}
        running = {name: process for name, process in running.items() if process}
        if running:
            say("Press Ctrl+C to stop what this window started.")
        # One part stopping leaves the other up: bots keep running if the UI crashes.
        while running:
            for name, process in list(running.items()):
                if process.poll() is not None:
                    say(f"The {name} has stopped (exit code {process.returncode}).")
                    del running[name]
            time.sleep(1)
        return 0 if backend_ok and frontend_ok else 1
    except KeyboardInterrupt:
        say("Stopping ...")
        stop([process for process in (backend, frontend) if process])
        say("Stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
