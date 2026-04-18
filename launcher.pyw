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
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
PYTHON = sys.executable

BACKEND_PORT = 8081
FRONTEND_PORT = 5173

BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
GREEN = "#3fb950"
RED = "#f85149"
YELLOW = "#d29922"
BLUE = "#58a6ff"
ACCENT = "#1f6feb"


class LobbyTraceLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LobbyTrace Launcher")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.geometry("820x600")
        self.minsize(640, 480)

        self._backend_proc = None
        self._frontend_proc = None
        self._running = True

        self._build_ui()
        self._kill_ports()
        self.after(200, self._start_all)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        header = tk.Frame(self, bg=PANEL, pady=10)
        header.pack(fill="x")
        tk.Label(header, text="LobbyTrace", font=("Segoe UI", 18, "bold"), bg=PANEL, fg=TEXT).pack(side="left", padx=18)
        tk.Label(header, text="Political Influence Tracker", font=("Segoe UI", 10), bg=PANEL, fg=MUTED).pack(side="left")

        status_frame = tk.Frame(self, bg=PANEL, pady=6)
        status_frame.pack(fill="x")
        tk.Frame(status_frame, bg=BORDER, height=1).pack(fill="x")

        inner = tk.Frame(status_frame, bg=PANEL)
        inner.pack(fill="x", padx=12, pady=6)

        self._backend_dot = tk.Label(inner, text="●", font=("Segoe UI", 14), bg=PANEL, fg=YELLOW)
        self._backend_dot.pack(side="left")
        tk.Label(inner, text="Backend ", font=("Segoe UI", 9), bg=PANEL, fg=MUTED).pack(side="left")

        tk.Label(inner, text="  ", bg=PANEL).pack(side="left")

        self._frontend_dot = tk.Label(inner, text="●", font=("Segoe UI", 14), bg=PANEL, fg=YELLOW)
        self._frontend_dot.pack(side="left")
        tk.Label(inner, text="Frontend ", font=("Segoe UI", 9), bg=PANEL, fg=MUTED).pack(side="left")

        self._status_label = tk.Label(inner, text="Starting...", font=("Segoe UI", 9, "italic"), bg=PANEL, fg=MUTED)
        self._status_label.pack(side="left", padx=(18, 0))

        btn_frame = tk.Frame(self, bg=BG, pady=8)
        btn_frame.pack(fill="x", padx=12)

        self._btn_open = self._make_btn(btn_frame, "Open Browser", self._open_browser, ACCENT)
        self._btn_open.pack(side="left", padx=(0, 8))

        self._btn_restart = self._make_btn(btn_frame, "Restart", self._restart_all, BORDER)
        self._btn_restart.pack(side="left", padx=(0, 8))

        self._btn_refresh_data = self._make_btn(btn_frame, "Refresh Data", self._refresh_data, "#2ea043")
        self._btn_refresh_data.pack(side="left", padx=(0, 8))

        self._refresh_status = tk.Label(btn_frame, text="", font=("Segoe UI", 9, "italic"), bg=BG, fg=MUTED)
        self._refresh_status.pack(side="left", padx=(8, 0))

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=12, pady=(4, 12))

        self._log_backend = self._make_log_tab(notebook, "Backend")
        self._log_frontend = self._make_log_tab(notebook, "Frontend")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=[12, 4], font=("Segoe UI", 9))
        style.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", TEXT)])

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
            font=("Segoe UI", 9),
            padx=14,
            pady=5,
            cursor="hand2",
            bd=0,
        )

    def _make_log_tab(self, notebook, title):
        frame = tk.Frame(notebook, bg=BG)
        notebook.add(frame, text=title)
        widget = scrolledtext.ScrolledText(
            frame,
            bg="#010409",
            fg=TEXT,
            insertbackground=TEXT,
            font=("Consolas", 9),
            relief="flat",
            bd=0,
            state="disabled",
            wrap="word",
        )
        widget.pack(fill="both", expand=True, padx=2, pady=2)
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
                if label == "backend":
                    self._check_backend_ready(line)
                elif label == "frontend":
                    self._check_frontend_ready(line)
            if self._running:
                dot = self._backend_dot if label == "backend" else self._frontend_dot
                self.after(0, lambda: dot.configure(fg=RED))

        threading.Thread(target=_read, daemon=True).start()

    def _check_backend_ready(self, line):
        if "application startup complete" in line.lower() or "uvicorn running" in line.lower():
            self.after(0, lambda: self._backend_dot.configure(fg=GREEN))
            self.after(0, lambda: self._set_status(f"Backend ready on {BACKEND_PORT}"))

    def _check_frontend_ready(self, line):
        if "local:" in line.lower() and str(FRONTEND_PORT) in line:
            self.after(0, lambda: self._frontend_dot.configure(fg=GREEN))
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
        threading.Thread(target=self._start_backend, daemon=True).start()
        threading.Thread(target=lambda: (time.sleep(3), self._start_frontend()), daemon=True).start()

    def _restart_all(self):
        self._set_status("Restarting...")
        self._backend_dot.configure(fg=YELLOW)
        self._frontend_dot.configure(fg=YELLOW)
        self._append_log(self._log_backend, "\n-- Restarting --\n", "info")
        self._append_log(self._log_frontend, "\n-- Restarting --\n", "info")
        threading.Thread(target=self._do_restart, daemon=True).start()

    def _do_restart(self):
        for proc in (self._backend_proc, self._frontend_proc):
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
        time.sleep(0.5)
        self._kill_ports()
        self.after(0, self._start_all)

    def _open_browser(self):
        import webbrowser

        webbrowser.open(f"http://localhost:{FRONTEND_PORT}")

    def _refresh_data(self):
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
                        self.after(0, lambda m=msg, c=color: self._refresh_status.configure(text=m, fg=c))
                        self.after(0, lambda: self._btn_refresh_data.configure(state="normal"))
                        return
                    self.after(0, lambda: self._refresh_status.configure(text="Refreshing data (running)...", fg=YELLOW))
                except Exception:
                    pass
            self.after(0, lambda: self._btn_refresh_data.configure(state="normal"))

        threading.Thread(target=_poll, daemon=True).start()

    def _on_close(self):
        self._running = False
        for proc in (self._backend_proc, self._frontend_proc):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        self.destroy()


if __name__ == "__main__":
    app = LobbyTraceLauncher()
    app.mainloop()
