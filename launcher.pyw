"""
LobbyTrace launcher GUI.
Bootstraps local dependencies, starts the backend/frontend stack, opens the
browser, streams logs, refreshes data, and clears local ports on shutdown.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import scrolledtext, ttk

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
PYTHON = sys.executable

POSTGRES_EXE = Path("C:/Program Files/PostgreSQL/16/bin/postgres.exe")
POSTGRES_DATA = ROOT / ".postgres" / "live"
POSTGRES_PORT = 5440
POSTGRES_STARTUP_TIMEOUT_SECONDS = 30
LOCAL_DATABASE_URL = f"postgresql+asyncpg://postgres@localhost:{POSTGRES_PORT}/lobbytrace"
PLACEHOLDER_DATABASE_URL = "postgresql+asyncpg://user:password@localhost:5432/lobbytrace"

BACKEND_PORT = 8081
FRONTEND_PORT = 5173
BACKEND_URL = f"http://127.0.0.1:{BACKEND_PORT}"
FRONTEND_URL = f"http://127.0.0.1:{FRONTEND_PORT}"

BG = "#07101d"
PANEL = "#0d1728"
PANEL_SOFT = "#111f35"
PANEL_DEEP = "#050b17"
BORDER = "#254061"
TEXT = "#e5eef9"
MUTED = "#8aa0bd"
GREEN = "#22c55e"
RED = "#ef4444"
YELLOW = "#f59e0b"
BLUE = "#6ea8fe"
TEAL = "#2dd4bf"
ORANGE = "#fb923c"
ACCENT = "#3b82f6"


class LobbyTraceLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LobbyTrace Launcher")
        self.configure(bg=BG)
        self.geometry("1080x720")
        self.minsize(840, 600)

        self._backend_proc = None
        self._frontend_proc = None
        self._postgres_proc = None
        self._running = True
        self._starting = False
        self._skip_postgres = False
        self._use_configured_database = False
        self._postgres_ready = threading.Event()

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._start_all)

    def _build_ui(self):
        shell = tk.Frame(self, bg=BG)
        shell.pack(fill="both", expand=True, padx=18, pady=16)

        header = tk.Frame(shell, bg=BG)
        header.pack(fill="x", pady=(0, 14))

        title_block = tk.Frame(header, bg=BG)
        title_block.pack(side="left", fill="x", expand=True)
        tk.Label(title_block, text="LobbyTrace", font=("Segoe UI", 26, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(title_block, text="Local stack launcher", font=("Segoe UI", 10, "bold"), bg=BG, fg=BLUE).pack(anchor="w")

        self._status_label = tk.Label(header, text="Preparing...", font=("Segoe UI", 10, "italic"), bg=BG, fg=MUTED)
        self._status_label.pack(side="right", padx=(12, 0))

        hero = tk.Frame(shell, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        hero.pack(fill="x", pady=(0, 12))

        copy = tk.Frame(hero, bg=PANEL)
        copy.pack(side="left", fill="both", expand=True, padx=16, pady=14)
        tk.Label(copy, text="Development Control Center", font=("Segoe UI", 14, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w")
        tk.Label(
            copy,
            text=f"App http://localhost:{FRONTEND_PORT}    API http://localhost:{BACKEND_PORT}    Postgres {POSTGRES_PORT}",
            font=("Segoe UI", 9),
            bg=PANEL,
            fg=MUTED,
        ).pack(anchor="w", pady=(4, 0))

        actions = tk.Frame(hero, bg=PANEL)
        actions.pack(side="right", padx=16, pady=14)
        self._btn_open = self._make_btn(actions, "Open Browser", self._open_browser, ACCENT)
        self._btn_open.pack(side="left", padx=(0, 8))
        self._btn_docs = self._make_btn(actions, "API Docs", self._open_docs, BLUE)
        self._btn_docs.pack(side="left", padx=(0, 8))
        self._btn_refresh_data = self._make_btn(actions, "Update Data", self._refresh_data, GREEN)
        self._btn_refresh_data.pack(side="left", padx=(0, 8))
        self._btn_restart = self._make_btn(actions, "Restart", self._restart_all, PANEL_SOFT)
        self._btn_restart.pack(side="left", padx=(0, 8))
        self._btn_clear_ports = self._make_btn(actions, "Clear Ports", self._clear_ports, ORANGE)
        self._btn_clear_ports.pack(side="left", padx=(0, 8))
        self._btn_stop = self._make_btn(actions, "Stop & Close", self._on_close, RED)
        self._btn_stop.pack(side="left")

        status_grid = tk.Frame(shell, bg=BG)
        status_grid.pack(fill="x", pady=(0, 12))
        self._setup_dot, self._setup_state = self._make_status_card(status_grid, "Setup", "Checking dependencies", BLUE)
        self._backend_dot, self._backend_state = self._make_status_card(status_grid, "Backend API", f"Port {BACKEND_PORT}", BLUE)
        self._frontend_dot, self._frontend_state = self._make_status_card(status_grid, "Frontend", f"Port {FRONTEND_PORT}", TEAL)
        self._refresh_dot, self._refresh_state = self._make_status_card(status_grid, "Data Update", "Idle", ORANGE)

        self._refresh_status = tk.Label(shell, text="", font=("Segoe UI", 9, "italic"), bg=BG, fg=MUTED)
        self._refresh_status.pack(fill="x", pady=(0, 8))

        notebook = ttk.Notebook(shell)
        notebook.pack(fill="both", expand=True)
        self._log_setup = self._make_log_tab(notebook, "Setup")
        self._log_backend = self._make_log_tab(notebook, "Backend")
        self._log_frontend = self._make_log_tab(notebook, "Frontend")
        self._log_system = self._make_log_tab(notebook, "System")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL_SOFT, foreground=MUTED, padding=[14, 7], font=("Segoe UI", 9, "bold"))
        style.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", TEXT)])
        self._set_service_actions_enabled(False)

    def _make_status_card(self, parent, title, subtitle, accent):
        card = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(side="left", fill="x", expand=True, padx=(0, 10))
        inner = tk.Frame(card, bg=PANEL)
        inner.pack(fill="x", padx=14, pady=12)
        dot = tk.Label(inner, text="*", font=("Segoe UI", 15, "bold"), bg=PANEL, fg=YELLOW)
        dot.pack(side="left", padx=(0, 10))
        text = tk.Frame(inner, bg=PANEL)
        text.pack(side="left", fill="x", expand=True)
        tk.Label(text, text=title, font=("Segoe UI", 11, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w")
        state = tk.Label(text, text=subtitle, font=("Segoe UI", 9), bg=PANEL, fg=MUTED)
        state.pack(anchor="w", pady=(2, 0))
        tk.Frame(card, bg=accent, height=2).pack(fill="x", side="bottom")
        return dot, state

    def _make_btn(self, parent, text, cmd, color):
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=color,
            fg=TEXT,
            activebackground=color,
            activeforeground=TEXT,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=8,
            cursor="hand2",
            bd=0,
        )

    def _make_log_tab(self, notebook, title):
        frame = tk.Frame(notebook, bg=PANEL)
        notebook.add(frame, text=title)
        widget = scrolledtext.ScrolledText(
            frame,
            bg=PANEL_DEEP,
            fg=TEXT,
            insertbackground=TEXT,
            font=("Consolas", 9),
            relief="flat",
            bd=0,
            state="disabled",
            wrap="word",
        )
        widget.pack(fill="both", expand=True, padx=1, pady=1)
        widget.tag_config("err", foreground=RED)
        widget.tag_config("ok", foreground=GREEN)
        widget.tag_config("info", foreground=BLUE)
        widget.tag_config("warn", foreground=YELLOW)
        return widget

    def _start_all(self):
        if self._starting:
            return
        self._starting = True
        self._set_service_actions_enabled(False)
        self._ui(lambda: self._btn_restart.configure(state="disabled"))
        self._set_status("Starting services...")
        self._set_card(self._setup_dot, self._setup_state, YELLOW, "Checking dependencies")
        self._set_card(self._backend_dot, self._backend_state, YELLOW, "Waiting")
        self._set_card(self._frontend_dot, self._frontend_state, YELLOW, "Waiting")
        threading.Thread(target=self._start_stack, daemon=True).start()

    def _ensure_env_file(self):
        env_file = BACKEND_DIR / ".env"
        example = BACKEND_DIR / ".env.example"
        if env_file.exists():
            return
        if example.exists():
            shutil.copy(str(example), str(env_file))
            self._append_log(self._log_setup,
                "Created backend/.env from .env.example — edit it to add API keys.\n", "warn")
        else:
            env_file.write_text(
                "# Auto-generated defaults — add your API keys here.\n"
                "DEBUG=true\n"
                f"CORS_ORIGINS=http://localhost:{FRONTEND_PORT}\n",
                encoding="utf-8",
            )
            self._append_log(self._log_setup,
                "Created minimal backend/.env (no API keys configured).\n", "warn")

    def _read_backend_env(self):
        env_file = BACKEND_DIR / ".env"
        values = {}
        if not env_file.exists():
            return values

        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
        return values

    def _configured_database_url(self):
        value = os.environ.get("DATABASE_URL") or self._read_backend_env().get("DATABASE_URL", "")
        value = value.strip()
        if not value or value == PLACEHOLDER_DATABASE_URL or value == LOCAL_DATABASE_URL:
            return None
        if "user:password" in value or "yourpassword" in value:
            return None
        return value

    def _start_stack(self):
        try:
            self._append_log(self._log_system, "Clearing existing LobbyTrace ports before startup...\n", "info")
            self._kill_ports((BACKEND_PORT, FRONTEND_PORT))

            self._ensure_env_file()
            self._log_versions()
            if not self._ensure_backend_deps():
                return

            npm = self._find_or_install_npm()
            if not npm:
                self._set_card(self._frontend_dot, self._frontend_state, RED, "Node.js/npm unavailable")
                return
            if not self._ensure_frontend_deps(npm):
                return

            self._set_card(self._setup_dot, self._setup_state, GREEN, "Dependencies ready")
            self._start_postgres()
            ready = (
                self._skip_postgres
                or self._use_configured_database
                or self._postgres_ready.wait(timeout=POSTGRES_STARTUP_TIMEOUT_SECONDS)
            )
            if not ready and not self._skip_postgres and not self._use_configured_database:
                self._skip_postgres = True
                self._append_log(self._log_backend, "PostgreSQL did not become ready; continuing with file/mock data.\n", "warn")

            self._start_backend()
            backend_ready = self._wait_for_url(f"{BACKEND_URL}/health", timeout=45)
            if backend_ready:
                self._set_card(self._backend_dot, self._backend_state, GREEN, f"Ready on port {BACKEND_PORT}")
                self._set_backend_actions_enabled(True)
            else:
                self._set_card(self._backend_dot, self._backend_state, YELLOW, "Starting or degraded")

            frontend_proc = self._start_frontend(npm)
            if self._wait_for_url(FRONTEND_URL, timeout=45, proc=frontend_proc):
                self._set_card(self._frontend_dot, self._frontend_state, GREEN, f"Ready on port {FRONTEND_PORT}")
                self._set_status(f"Ready - http://localhost:{FRONTEND_PORT}")
                self._set_frontend_actions_enabled(True)
            else:
                if frontend_proc and frontend_proc.poll() is not None:
                    self._set_card(self._frontend_dot, self._frontend_state, RED, "Failed - see Frontend log")
                    self._set_status("Frontend failed to start")
                else:
                    self._set_card(self._frontend_dot, self._frontend_state, YELLOW, "Still starting")
                    self._set_status("Frontend is still starting")
        finally:
            self._starting = False
            self._ui(lambda: self._btn_restart.configure(state="normal"))

    def _log_versions(self):
        self._append_log(self._log_setup, f"Project: {ROOT}\n", "info")
        self._append_log(self._log_setup, f"Python: {PYTHON}\n", "info")
        self._run_and_log([PYTHON, "--version"], ROOT, self._log_setup, "Python version")
        npm = self._find_npm()
        if npm:
            self._run_and_log([npm, "--version"], ROOT, self._log_setup, "npm version")
        else:
            self._append_log(self._log_setup, "npm: not found yet\n", "warn")

    def _ensure_backend_deps(self):
        self._append_log(self._log_setup, "Checking backend Python packages...\n", "info")
        required = ["fastapi", "uvicorn", "sqlalchemy", "networkx", "pydantic_settings"]
        missing = []
        for module in required:
            try:
                __import__(module)
            except ImportError:
                missing.append(module)

        if missing:
            self._append_log(self._log_setup, f"Installing backend packages because these are missing: {', '.join(missing)}\n", "warn")
            command = [PYTHON, "-m", "pip", "install", "-r", str(BACKEND_DIR / "requirements.txt")]
            if self._run_and_log(command, ROOT, self._log_setup, "pip install") != 0:
                self._set_card(self._setup_dot, self._setup_state, RED, "Python package install failed")
                return False
        else:
            self._append_log(self._log_setup, "Backend packages are installed.\n", "ok")
        return True

    def _find_or_install_npm(self):
        npm = self._find_npm()
        if npm:
            self._append_log(self._log_setup, f"npm found: {npm}\n", "ok")
            return npm

        winget = shutil.which("winget")
        if not winget:
            self._append_log(self._log_setup, "Node.js/npm missing and winget is not available. Install Node.js 18+ manually.\n", "err")
            return None

        self._append_log(self._log_setup, "Node.js/npm missing. Installing Node.js LTS with winget...\n", "warn")
        command = [winget, "install", "--id", "OpenJS.NodeJS.LTS", "-e", "--accept-source-agreements", "--accept-package-agreements"]
        if self._run_and_log(command, ROOT, self._log_setup, "winget node") != 0:
            self._append_log(self._log_setup, "Node.js install failed or was cancelled.\n", "err")
            return None
        return self._find_npm()

    def _ensure_frontend_deps(self, npm):
        if (FRONTEND_DIR / "node_modules" / "vite").exists():
            self._append_log(self._log_setup, "Frontend packages are installed.\n", "ok")
            return True

        self._append_log(self._log_setup, "Installing frontend packages with npm install...\n", "warn")
        if self._run_and_log(self._npm_command(npm, "install"), FRONTEND_DIR, self._log_frontend, "npm install") != 0:
            self._set_card(self._setup_dot, self._setup_state, RED, "Frontend install failed")
            return False
        return True

    def _start_postgres(self):
        self._skip_postgres = False
        self._use_configured_database = False
        self._postgres_ready.clear()

        configured_url = self._configured_database_url()
        if configured_url:
            self._use_configured_database = True
            self._append_log(
                self._log_backend,
                "Using DATABASE_URL from environment/backend/.env; not starting bundled PostgreSQL.\n",
                "info",
            )
            return

        if not POSTGRES_EXE.exists():
            self._skip_postgres = True
            self._append_log(self._log_backend, "PostgreSQL 16 not found. Using graph_data.json or mock data instead.\n", "warn")
            return
        if not POSTGRES_DATA.exists():
            self._skip_postgres = True
            self._append_log(self._log_backend, f"PostgreSQL data directory missing: {POSTGRES_DATA}\n", "warn")
            return
        if not (POSTGRES_DATA / "base").is_dir():
            self._skip_postgres = True
            self._append_log(self._log_backend,
                "PostgreSQL data directory exists but is not initialized (no base/ dir). "
                "Skipping postgres — app will use graph_data.json or mock data.\n", "warn")
            return

        self._remove_stale_postgres_pid()
        self._append_log(self._log_backend, f"Starting PostgreSQL on port {POSTGRES_PORT}...\n", "info")
        proc = subprocess.Popen(
            [str(POSTGRES_EXE), "-D", str(POSTGRES_DATA), "-p", str(POSTGRES_PORT)],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._postgres_proc = proc
        self._stream_output(proc, self._log_backend, "postgres")

    def _start_backend(self):
        configured_url = self._configured_database_url()
        env = {
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "LOBBYTRACE_DB_STARTUP_RETRIES": "3",
            "LOBBYTRACE_DB_STARTUP_RETRY_DELAY_SECONDS": "2",
        }
        if configured_url:
            env["DATABASE_URL"] = configured_url
        else:
            env["DATABASE_URL"] = LOCAL_DATABASE_URL
        if self._skip_postgres:
            env["LOBBYTRACE_SKIP_DB"] = "1"

        self._append_log(self._log_backend, f"Starting FastAPI on port {BACKEND_PORT}...\n", "info")
        proc = subprocess.Popen(
            [PYTHON, "-m", "uvicorn", "main:app", "--port", str(BACKEND_PORT)],
            cwd=str(BACKEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._backend_proc = proc
        self._stream_output(proc, self._log_backend, "backend")

    def _start_frontend(self, npm):
        env = {**os.environ, "VITE_API_TARGET": BACKEND_URL}
        self._append_log(self._log_frontend, f"Starting Vite on port {FRONTEND_PORT}...\n", "info")
        command = self._npm_command(npm, "run", "dev", "--", "--host", "127.0.0.1")
        proc = subprocess.Popen(
            command,
            cwd=str(FRONTEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._frontend_proc = proc
        self._stream_output(proc, self._log_frontend, "frontend")
        return proc

    def _restart_all(self):
        self._set_status("Restarting...")
        self._append_log(self._log_system, "\n-- Restarting stack --\n", "info")
        threading.Thread(target=self._do_restart, daemon=True).start()

    def _do_restart(self):
        self._stop_processes()
        self._kill_ports((BACKEND_PORT, FRONTEND_PORT))
        time.sleep(0.5)
        self._ui(self._start_all)

    def _refresh_data(self):
        if not self._wait_for_url(f"{BACKEND_URL}/health", timeout=1):
            self._set_card(self._refresh_dot, self._refresh_state, YELLOW, "Backend not ready")
            self._refresh_status.configure(text="Data update waits for the backend to finish starting.", fg=YELLOW)
            return
        self._set_card(self._refresh_dot, self._refresh_state, YELLOW, "Running")
        self._refresh_status.configure(text="Updating data...", fg=YELLOW)
        self._btn_refresh_data.configure(state="disabled")
        threading.Thread(target=self._do_refresh_data, daemon=True).start()

    def _do_refresh_data(self):
        try:
            body = self._request_json(
                [
                    f"{BACKEND_URL}/refresh-data",
                    f"{BACKEND_URL}/refresh",
                    f"{BACKEND_URL}/admin/refresh",
                ],
                method="POST",
                timeout=10,
            )
            self._append_log(self._log_system, f"Data update request accepted: {body.get('status', 'started')}\n", "ok")
            self._poll_refresh_status()
        except Exception as exc:
            self._set_card(self._refresh_dot, self._refresh_state, RED, "Failed")
            self._ui(lambda: self._refresh_status.configure(text=f"Data update failed: {exc}", fg=RED))
            self._ui(lambda: self._btn_refresh_data.configure(state="normal"))

    def _poll_refresh_status(self):
        for _ in range(240):
            time.sleep(5)
            try:
                body = self._request_json(
                    [
                        f"{BACKEND_URL}/refresh-data",
                        f"{BACKEND_URL}/refresh",
                        f"{BACKEND_URL}/admin/status",
                    ],
                    method="GET",
                    timeout=5,
                )
                if body.get("running"):
                    self._ui(lambda: self._refresh_status.configure(text="Updating data (running)...", fg=YELLOW))
                    continue

                status = body.get("last_run_status", "done")
                stats = body.get("live_graph", {})
                elapsed = body.get("elapsed_seconds", "?")
                message = f"Done ({status}) - {stats.get('nodes', 0)} nodes, {stats.get('edges', 0)} edges in {elapsed}s"
                color = GREEN if status == "ok" else RED
                state = "Complete" if status == "ok" else "Needs attention"
                self._set_card(self._refresh_dot, self._refresh_state, color, state)
                self._ui(lambda m=message, c=color: self._refresh_status.configure(text=m, fg=c))
                self._ui(lambda: self._btn_refresh_data.configure(state="normal"))
                return
            except Exception:
                pass

        self._set_card(self._refresh_dot, self._refresh_state, YELLOW, "Timed out")
        self._ui(lambda: self._btn_refresh_data.configure(state="normal"))

    def _open_browser(self):
        webbrowser.open(FRONTEND_URL)

    def _open_docs(self):
        webbrowser.open(f"{BACKEND_URL}/docs")

    def _clear_ports(self):
        self._append_log(self._log_system, "Manual port cleanup requested.\n", "info")
        threading.Thread(target=lambda: self._kill_ports((BACKEND_PORT, FRONTEND_PORT)), daemon=True).start()

    def _set_service_actions_enabled(self, enabled):
        self._set_backend_actions_enabled(enabled)
        self._set_frontend_actions_enabled(enabled)

    def _set_backend_actions_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self._ui(lambda: self._btn_docs.configure(state=state))
        self._ui(lambda: self._btn_refresh_data.configure(state=state))

    def _set_frontend_actions_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self._ui(lambda: self._btn_open.configure(state=state))

    def _on_close(self):
        self._running = False
        self._set_status("Stopping services...")
        self._append_log(self._log_system, "Stopping processes and clearing local ports...\n", "info")
        self._stop_processes()
        self._kill_ports((BACKEND_PORT, FRONTEND_PORT))
        self.destroy()

    def _stop_processes(self):
        for proc in (self._frontend_proc, self._backend_proc, self._postgres_proc):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._frontend_proc = None
        self._backend_proc = None
        self._postgres_proc = None

    def _kill_ports(self, ports):
        for port in ports:
            pids = self._pids_on_port(port)
            for pid in pids:
                self._append_log(self._log_system, f"Clearing port {port} by stopping PID {pid}\n", "warn")
                subprocess.run(["taskkill", "/F", "/PID", str(pid), "/T"], capture_output=True)

    def _pids_on_port(self, port):
        pids = set()
        try:
            output = subprocess.check_output(
                f'netstat -ano | findstr ":{port} "',
                shell=True,
                text=True,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            return []
        for line in output.splitlines():
            parts = line.split()
            if parts and parts[-1].isdigit():
                pids.add(int(parts[-1]))
        return sorted(pids)

    def _stream_output(self, proc, widget, label):
        def _read():
            if not proc.stdout:
                return
            for line in proc.stdout:
                text = line.rstrip()
                lower = text.lower()
                tag = ""
                if any(word in lower for word in ("error", "failed", "traceback", "exception")):
                    tag = "err"
                elif any(word in lower for word in ("ready", "started", "loaded", "success", "application startup complete")):
                    tag = "ok"
                elif any(word in lower for word in ("warning", "degraded")):
                    tag = "warn"
                elif any(word in lower for word in ("info:", "http", "get ", "post ")):
                    tag = "info"
                self._append_log(widget, f"{text}\n", tag)
                if label == "postgres" and "ready to accept connections" in lower:
                    self._postgres_ready.set()
                    self._append_log(self._log_backend, f"PostgreSQL ready on port {POSTGRES_PORT}\n", "ok")
                elif label == "backend" and ("application startup complete" in lower or "uvicorn running" in lower):
                    self._set_card(self._backend_dot, self._backend_state, GREEN, f"Ready on port {BACKEND_PORT}")
                elif label == "frontend" and "local:" in lower and str(FRONTEND_PORT) in text:
                    self._set_card(self._frontend_dot, self._frontend_state, GREEN, f"Ready on port {FRONTEND_PORT}")
            if self._running and label in {"backend", "frontend", "postgres"}:
                self._append_log(widget, f"{label} process stopped\n", "warn")

        threading.Thread(target=_read, daemon=True).start()

    def _request_json(self, urls, method="GET", timeout=10):
        last_exc = None
        for url in urls:
            try:
                data = b"" if method == "POST" else None
                request = urllib.request.Request(url, method=method, data=data)
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.loads(response.read())
            except Exception as exc:
                last_exc = exc
        if last_exc:
            raise last_exc
        raise RuntimeError("No request URLs provided")

    def _wait_for_url(self, url, timeout, proc=None):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc and proc.poll() is not None:
                return False
            try:
                with urllib.request.urlopen(url, timeout=2):
                    return True
            except Exception:
                time.sleep(1)
        return False

    def _npm_command(self, npm, *args):
        if os.name == "nt" and str(npm).lower().endswith((".cmd", ".bat")):
            return ["cmd.exe", "/d", "/c", str(npm), *args]
        return [str(npm), *args]

    def _find_npm(self):
        candidates = [
            shutil.which("npm"),
            str(Path(os.environ.get("APPDATA", "")) / "npm" / "npm.cmd"),
            "C:/Program Files/nodejs/npm.cmd",
            "C:/Program Files (x86)/nodejs/npm.cmd",
        ]
        for candidate in candidates:
            if candidate and Path(candidate).exists():
                return candidate
        return None

    def _remove_stale_postgres_pid(self):
        pid_file = POSTGRES_DATA / "postmaster.pid"
        if not pid_file.exists():
            return
        if self._pids_on_port(POSTGRES_PORT):
            return
        try:
            pid_file.unlink()
            self._append_log(self._log_backend, "Removed stale PostgreSQL pid file from copied data directory.\n", "info")
        except Exception as exc:
            self._append_log(self._log_backend, f"Could not remove stale PostgreSQL pid file: {exc}\n", "warn")

    def _run_and_log(self, command, cwd, widget, label):
        self._append_log(widget, f"$ {' '.join(str(part) for part in command)}\n", "info")
        try:
            proc = subprocess.Popen(
                command,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception as exc:
            self._append_log(widget, f"{label} could not start: {exc}\n", "err")
            return 1

        if proc.stdout:
            for line in proc.stdout:
                self._append_log(widget, line, self._tag_for_line(line))
        return proc.wait()

    def _tag_for_line(self, line):
        lower = line.lower()
        if any(word in lower for word in ("error", "failed", "exception")):
            return "err"
        if any(word in lower for word in ("success", "installed", "up to date", "added")):
            return "ok"
        if "warning" in lower:
            return "warn"
        return ""

    def _append_log(self, widget, text, tag=""):
        def _do():
            try:
                exists = self.winfo_exists()
            except tk.TclError:
                return
            if not exists:
                return
            widget.configure(state="normal")
            widget.insert("end", text, tag or ())
            widget.see("end")
            widget.configure(state="disabled")

        self._ui(_do)

    def _set_status(self, text):
        self._ui(lambda: self._status_label.configure(text=text))

    def _set_card(self, dot, state, color, text):
        self._ui(lambda: dot.configure(fg=color))
        self._ui(lambda: state.configure(text=text, fg=color if color in {RED, GREEN, YELLOW} else MUTED))

    def _ui(self, callback):
        try:
            self.after(0, callback)
        except tk.TclError:
            pass


if __name__ == "__main__":
    app = LobbyTraceLauncher()
    app.mainloop()
