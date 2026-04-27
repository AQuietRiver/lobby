"""
LobbyTrace launcher GUI.
Starts the backend and frontend, opens the browser, and can trigger data refresh.
"""
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import scrolledtext, ttk
import urllib.request

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
PYTHON = sys.executable
POSTGRES_EXE = Path("C:/Program Files/PostgreSQL/16/bin/postgres.exe")
POSTGRES_DATA = ROOT / ".postgres" / "live"
POSTGRES_PORT = 5440
POSTGRES_STARTUP_TIMEOUT_SECONDS = 90

BACKEND_PORT = 8081
FRONTEND_PORT = 5173
PREVIEW_PORT  = 4173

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
        self.resizable(True, True)
        self.geometry("980x680")
        self.minsize(780, 560)

        self._backend_proc = None
        self._frontend_proc = None
        self._postgres_proc = None
        self._preview_proc  = None
        self._running = True
        self._postgres_ready = threading.Event()

        self._build_ui()
        self._kill_ports()
        self.after(200, self._start_all)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        shell = tk.Frame(self, bg=BG)
        shell.pack(fill="both", expand=True, padx=18, pady=16)

        header = tk.Frame(shell, bg=BG)
        header.pack(fill="x", pady=(0, 14))

        title_block = tk.Frame(header, bg=BG)
        title_block.pack(side="left", fill="x", expand=True)
        tk.Label(title_block, text="LobbyTrace", font=("Segoe UI", 26, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(
            title_block,
            text="Political Influence Tracker",
            font=("Segoe UI", 10, "bold"),
            bg=BG,
            fg=BLUE,
        ).pack(anchor="w", pady=(1, 0))

        self._status_label = tk.Label(
            header,
            text="Starting services...",
            font=("Segoe UI", 10, "italic"),
            bg=BG,
            fg=MUTED,
        )
        self._status_label.pack(side="right", padx=(12, 0))

        hero = tk.Frame(shell, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        hero.pack(fill="x", pady=(0, 12))

        hero_left = tk.Frame(hero, bg=PANEL)
        hero_left.pack(side="left", fill="both", expand=True, padx=16, pady=14)
        tk.Label(hero_left, text="Local graph stack", font=("Segoe UI", 14, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w")
        tk.Label(
            hero_left,
            text=f"Frontend http://localhost:{FRONTEND_PORT}    Backend http://localhost:{BACKEND_PORT}",
            font=("Segoe UI", 9),
            bg=PANEL,
            fg=MUTED,
        ).pack(anchor="w", pady=(4, 0))

        action_bar = tk.Frame(hero, bg=PANEL)
        action_bar.pack(side="right", padx=16, pady=14)
        self._btn_open = self._make_btn(action_bar, "Open App", self._open_browser, ACCENT)
        self._btn_open.pack(side="left", padx=(0, 8))
        self._btn_preview = self._make_btn(action_bar, "Preview Build", self._start_preview, TEAL)
        self._btn_preview.pack(side="left", padx=(0, 8))
        self._btn_restart = self._make_btn(action_bar, "Restart", self._restart_all, PANEL_SOFT)
        self._btn_restart.pack(side="left", padx=(0, 8))
        self._btn_refresh_data = self._make_btn(action_bar, "Refresh Data", self._refresh_data, GREEN)
        self._btn_refresh_data.pack(side="left")

        status_grid = tk.Frame(shell, bg=BG)
        status_grid.pack(fill="x", pady=(0, 12))
        self._backend_dot, self._backend_state = self._make_status_card(
            status_grid,
            "Backend API",
            f"FastAPI on port {BACKEND_PORT}",
            BLUE,
        )
        self._frontend_dot, self._frontend_state = self._make_status_card(
            status_grid,
            "Frontend",
            f"Vite on port {FRONTEND_PORT}",
            TEAL,
        )
        self._preview_dot, self._preview_state = self._make_status_card(
            status_grid,
            "Preview",
            "Idle",
            ACCENT,
        )
        self._refresh_dot, self._refresh_state = self._make_status_card(
            status_grid,
            "Data Refresh",
            "Idle",
            ORANGE,
        )

        self._refresh_status = tk.Label(shell, text="", font=("Segoe UI", 9, "italic"), bg=BG, fg=MUTED)
        self._refresh_status.pack(fill="x", pady=(0, 8))

        notebook = ttk.Notebook(shell)
        notebook.pack(fill="both", expand=True)

        self._log_backend = self._make_log_tab(notebook, "Backend")
        self._log_frontend = self._make_log_tab(notebook, "Frontend")
        self._log_preview = self._make_log_tab(notebook, "Preview")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=PANEL_SOFT,
            foreground=MUTED,
            padding=[14, 7],
            font=("Segoe UI", 9, "bold"),
        )
        style.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", TEXT)])

    def _make_status_card(self, parent, title, subtitle, accent):
        card = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(side="left", fill="x", expand=True, padx=(0, 10))

        inner = tk.Frame(card, bg=PANEL)
        inner.pack(fill="x", padx=14, pady=12)

        dot = tk.Label(inner, text="*", font=("Segoe UI", 15, "bold"), bg=PANEL, fg=YELLOW)
        dot.pack(side="left", padx=(0, 10))

        copy = tk.Frame(inner, bg=PANEL)
        copy.pack(side="left", fill="x", expand=True)
        tk.Label(copy, text=title, font=("Segoe UI", 11, "bold"), bg=PANEL, fg=TEXT).pack(anchor="w")
        state = tk.Label(copy, text=subtitle, font=("Segoe UI", 9), bg=PANEL, fg=MUTED)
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
            padx=16,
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
        return widget

    def _kill_ports(self):
        for port in (BACKEND_PORT, FRONTEND_PORT):
            try:
                output = subprocess.check_output(
                    f'netstat -ano | findstr ":{port} "',
                    shell=True,
                    text=True,
                    stderr=subprocess.DEVNULL,
                )
                for line in output.strip().splitlines():
                    parts = line.split()
                    if parts and parts[-1].isdigit():
                        subprocess.run(["taskkill", "/F", "/PID", parts[-1]], capture_output=True)
            except Exception:
                pass
        time.sleep(0.5)

    def _start_backend(self):
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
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

    def _start_postgres(self):
        if not POSTGRES_EXE.exists():
            self._append_log(self._log_backend, f"PostgreSQL executable not found: {POSTGRES_EXE}\n", "err")
            return
        if not POSTGRES_DATA.exists():
            self._append_log(self._log_backend, f"PostgreSQL data directory not found: {POSTGRES_DATA}\n", "err")
            return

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

    def _start_frontend(self):
        node_path = self._find_node()
        npm = str(node_path / "npm.cmd") if node_path else "npm"
        env = {**os.environ, "VITE_API_TARGET": f"http://localhost:{BACKEND_PORT}"}
        proc = subprocess.Popen(
            [npm, "run", "dev"],
            cwd=str(FRONTEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            shell=False,
            env=env,
        )
        self._frontend_proc = proc
        self._stream_output(proc, self._log_frontend, "frontend")

    def _find_node(self):
        for candidate in [
            Path(os.environ.get("APPDATA", "")) / "npm",
            Path("C:/Program Files/nodejs"),
            Path("C:/Program Files (x86)/nodejs"),
        ]:
            if (candidate / "npm.cmd").exists():
                return candidate
        return None

    def _stream_output(self, proc, widget, label):
        def _read():
            for line in proc.stdout:
                line = line.rstrip()
                lower = line.lower()
                tag = ""
                if any(word in lower for word in ("error", "failed", "traceback", "exception")):
                    tag = "err"
                elif any(word in lower for word in ("ready", "started", "loaded", "success", "application startup complete")):
                    tag = "ok"
                elif any(word in lower for word in ("info:", "http", "get ", "post ")):
                    tag = "info"
                self._append_log(widget, f"{line}\n", tag)
                if label == "postgres":
                    self._check_postgres_ready(line)
                elif label == "backend":
                    self._check_backend_ready(line)
                elif label == "frontend":
                    self._check_frontend_ready(line)
            if self._running:
                if label == "postgres":
                    self.after(0, lambda: self._append_log(self._log_backend, "PostgreSQL process stopped\n", "err"))
                else:
                    dot = self._backend_dot if label == "backend" else self._frontend_dot
                    state = self._backend_state if label == "backend" else self._frontend_state
                    self.after(0, lambda: dot.configure(fg=RED))
                    self.after(0, lambda: state.configure(text="Stopped", fg=RED))

        threading.Thread(target=_read, daemon=True).start()

    def _check_postgres_ready(self, line):
        if "ready to accept connections" in line.lower():
            self._postgres_ready.set()
            self.after(0, lambda: self._append_log(self._log_backend, f"PostgreSQL ready on port {POSTGRES_PORT}\n", "ok"))

    def _check_backend_ready(self, line):
        if "application startup complete" in line.lower() or "uvicorn running" in line.lower():
            self.after(0, lambda: self._backend_dot.configure(fg=GREEN))
            self.after(0, lambda: self._backend_state.configure(text=f"Ready on port {BACKEND_PORT}", fg=GREEN))
            self.after(0, lambda: self._set_status(f"Backend ready on {BACKEND_PORT}"))

    def _check_frontend_ready(self, line):
        if "local:" in line.lower() and str(FRONTEND_PORT) in line:
            self.after(0, lambda: self._frontend_dot.configure(fg=GREEN))
            self.after(0, lambda: self._frontend_state.configure(text=f"Ready on port {FRONTEND_PORT}", fg=GREEN))
            self.after(0, lambda: self._set_status(f"Ready - http://localhost:{FRONTEND_PORT}"))

    def _append_log(self, widget, text, tag=""):
        def _do():
            widget.configure(state="normal")
            widget.insert("end", text, tag or ())
            widget.see("end")
            widget.configure(state="disabled")

        self.after(0, _do)

    def _set_status(self, msg):
        self._status_label.configure(text=msg)

    def _start_all(self):
        self._set_status("Starting backend...")
        self._backend_dot.configure(fg=YELLOW)
        self._frontend_dot.configure(fg=YELLOW)
        self._backend_state.configure(text="Starting...", fg=MUTED)
        self._frontend_state.configure(text="Waiting for backend...", fg=MUTED)
        self._postgres_ready.clear()
        threading.Thread(target=self._start_stack, daemon=True).start()

    def _start_stack(self):
        self._start_postgres()
        ready = self._postgres_ready.wait(timeout=POSTGRES_STARTUP_TIMEOUT_SECONDS)
        if not ready:
            self._append_log(
                self._log_backend,
                f"PostgreSQL was not ready after {POSTGRES_STARTUP_TIMEOUT_SECONDS}s; starting backend anyway.\n",
                "err",
            )
        self._start_backend()
        time.sleep(3)
        self._start_frontend()

    def _restart_all(self):
        self._set_status("Restarting...")
        self._backend_dot.configure(fg=YELLOW)
        self._frontend_dot.configure(fg=YELLOW)
        self._backend_state.configure(text="Restarting...", fg=MUTED)
        self._frontend_state.configure(text="Restarting...", fg=MUTED)
        self._append_log(self._log_backend, "\n-- Restarting --\n", "info")
        self._append_log(self._log_frontend, "\n-- Restarting --\n", "info")
        threading.Thread(target=self._do_restart, daemon=True).start()

    def _do_restart(self):
        for proc in (self._backend_proc, self._frontend_proc, self._postgres_proc):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._backend_proc = None
        self._frontend_proc = None
        self._postgres_proc = None
        time.sleep(0.5)
        self._kill_ports()
        self.after(0, self._start_all)

    def _open_browser(self):
        import webbrowser

        webbrowser.open(f"http://localhost:{FRONTEND_PORT}")

    def _refresh_data(self):
        self._refresh_dot.configure(fg=YELLOW)
        self._refresh_state.configure(text="Running...", fg=YELLOW)
        self._refresh_status.configure(text="Refreshing data...", fg=YELLOW)
        self._btn_refresh_data.configure(state="disabled")
        threading.Thread(target=self._do_refresh_data, daemon=True).start()

    def _request_json(self, urls, method="GET", timeout=10):
        import json

        last_exc = None
        for url in urls:
            try:
                data = b"" if method == "POST" else None
                request = urllib.request.Request(url, method=method, data=data)
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.loads(response.read())
            except Exception as exc:
                last_exc = exc
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("No request URLs provided")

    def _do_refresh_data(self):
        try:
            body = self._request_json(
                [
                    f"http://localhost:{BACKEND_PORT}/refresh-data",
                    f"http://localhost:{BACKEND_PORT}/refresh",
                    f"http://localhost:{BACKEND_PORT}/admin/refresh",
                ],
                method="POST",
                timeout=10,
            )
            msg = body.get("status", "started")
            self.after(0, lambda: self._refresh_status.configure(text=f"Data refresh {msg}", fg=GREEN))
            self._poll_refresh_status()
        except Exception as exc:
            self.after(0, lambda: self._refresh_dot.configure(fg=RED))
            self.after(0, lambda: self._refresh_state.configure(text="Failed", fg=RED))
            self.after(0, lambda: self._refresh_status.configure(text=f"Refresh failed: {exc}", fg=RED))
            self.after(0, lambda: self._btn_refresh_data.configure(state="normal"))

    def _poll_refresh_status(self):
        def _poll():
            for _ in range(120):
                time.sleep(5)
                try:
                    body = self._request_json(
                        [
                            f"http://localhost:{BACKEND_PORT}/refresh-data",
                            f"http://localhost:{BACKEND_PORT}/refresh",
                            f"http://localhost:{BACKEND_PORT}/admin/status",
                        ],
                        method="GET",
                        timeout=5,
                    )
                    if not body.get("running"):
                        status = body.get("last_run_status", "done")
                        stats = body.get("live_graph", {})
                        elapsed = body.get("elapsed_seconds", "?")
                        msg = f"Done ({status}) - {stats.get('nodes', 0)} nodes, {stats.get('edges', 0)} edges in {elapsed}s"
                        color = GREEN if status == "ok" else RED
                        state = "Complete" if status == "ok" else "Needs attention"
                        self.after(0, lambda m=msg, c=color: self._refresh_status.configure(text=m, fg=c))
                        self.after(0, lambda c=color: self._refresh_dot.configure(fg=c))
                        self.after(0, lambda s=state, c=color: self._refresh_state.configure(text=s, fg=c))
                        self.after(0, lambda: self._btn_refresh_data.configure(state="normal"))
                        return
                    self.after(0, lambda: self._refresh_status.configure(text="Refreshing data (running)...", fg=YELLOW))
                except Exception:
                    pass
            self.after(0, lambda: self._refresh_state.configure(text="Timed out", fg=YELLOW))
            self.after(0, lambda: self._btn_refresh_data.configure(state="normal"))

        threading.Thread(target=_poll, daemon=True).start()

    def _start_preview(self):
        self._btn_preview.configure(state="disabled", text="Building...")
        self._preview_dot.configure(fg=YELLOW)
        self._preview_state.configure(text="Building...", fg=YELLOW)
        self._append_log(self._log_preview, "\n-- Starting production build --\n", "info")
        threading.Thread(target=self._do_preview, daemon=True).start()

    def _do_preview(self):
        # Kill any existing preview process
        if self._preview_proc and self._preview_proc.poll() is None:
            try:
                self._preview_proc.terminate()
                self._preview_proc.wait(timeout=5)
            except Exception:
                pass
        self._preview_proc = None

        # Kill port 4173 if something else holds it
        try:
            out = subprocess.check_output(
                f'netstat -ano | findstr ":{PREVIEW_PORT} "',
                shell=True, text=True, stderr=subprocess.DEVNULL,
            )
            for line in out.strip().splitlines():
                parts = line.split()
                if parts and parts[-1].isdigit():
                    subprocess.run(["taskkill", "/F", "/PID", parts[-1]], capture_output=True)
        except Exception:
            pass

        node_path = self._find_node()
        npm = str(node_path / "npm.cmd") if node_path else "npm"
        env = {**os.environ, "VITE_API_TARGET": f"http://localhost:{BACKEND_PORT}"}

        # Step 1 — build
        build_proc = subprocess.Popen(
            [npm, "run", "build"],
            cwd=str(FRONTEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=env,
        )
        for line in build_proc.stdout:
            self._append_log(self._log_preview, line)
        build_proc.wait()

        if build_proc.returncode != 0:
            self.after(0, lambda: self._preview_dot.configure(fg=RED))
            self.after(0, lambda: self._preview_state.configure(text="Build failed", fg=RED))
            self.after(0, lambda: self._btn_preview.configure(state="normal", text="Preview Build"))
            return

        self._append_log(self._log_preview, "\n-- Build complete, starting preview server --\n", "ok")
        self.after(0, lambda: self._preview_state.configure(text="Starting server...", fg=YELLOW))
        self.after(0, lambda: self._btn_preview.configure(text="Previewing..."))

        # Step 2 — serve production build
        proc = subprocess.Popen(
            [npm, "run", "preview", "--", "--port", str(PREVIEW_PORT), "--strictPort"],
            cwd=str(FRONTEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=env,
        )
        self._preview_proc = proc

        for line in proc.stdout:
            line = line.rstrip()
            self._append_log(self._log_preview, f"{line}\n")
            if str(PREVIEW_PORT) in line and ("localhost" in line.lower() or "local:" in line.lower()):
                self.after(0, lambda: self._preview_dot.configure(fg=GREEN))
                self.after(0, lambda: self._preview_state.configure(
                    text=f"Ready on port {PREVIEW_PORT}", fg=GREEN))
                self.after(0, lambda: self._btn_preview.configure(
                    state="normal", text="Preview Build"))
                import webbrowser
                self.after(200, lambda: webbrowser.open(f"http://localhost:{PREVIEW_PORT}"))

        if self._running:
            self.after(0, lambda: self._preview_dot.configure(fg=RED))
            self.after(0, lambda: self._preview_state.configure(text="Stopped", fg=RED))
            self.after(0, lambda: self._btn_preview.configure(state="normal", text="Preview Build"))

    def _on_close(self):
        self._running = False
        for proc in (self._backend_proc, self._frontend_proc, self._postgres_proc, self._preview_proc):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        self.destroy()


if __name__ == "__main__":
    app = LobbyTraceLauncher()
    app.mainloop()
