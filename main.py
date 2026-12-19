import ast
import operator
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
import webbrowser
import subprocess
import sys
import os
import queue
import threading
import importlib.util
import shutil
import errno
import signal

APP_NAME = "MultiUse"
APP_VERSION = "0.3.2"

BG = "#10141c"
PANEL = "#181f2b"
PANEL_HOVER = "#222c3b"
TEXT = "#f2f5f9"
MUTED = "#9aa8ba"
ACCENT = "#6ea8fe"
BORDER = "#2a3545"


class SafeCalculator:
    """Small arithmetic evaluator; it does not execute arbitrary Python."""
    OPS = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
        ast.Mod: operator.mod,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    @classmethod
    def evaluate(cls, expression):
        def visit(node):
            if isinstance(node, ast.Expression):
                return visit(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return node.value
            if isinstance(node, ast.BinOp) and type(node.op) in cls.OPS:
                left, right = visit(node.left), visit(node.right)
                if isinstance(node.op, ast.Pow) and abs(right) > 8:
                    raise ValueError("Exponent is too large.")
                result = cls.OPS[type(node.op)](left, right)
                if abs(result) > 1e100:
                    raise ValueError("Result is too large.")
                return result
            if isinstance(node, ast.UnaryOp) and type(node.op) in cls.OPS:
                return cls.OPS[type(node.op)](visit(node.operand))
            raise ValueError("Use numbers and +, -, *, /, %, and ** only.")
        return visit(ast.parse(expression, mode="eval"))


class UnixPTYProcess:
    """Popen-like wrapper for a shell started with pty.fork()."""
    def __init__(self, pid):
        self.pid = pid
        self.returncode = None

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        try:
            waited_pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            self.returncode = 0
            return self.returncode
        if waited_pid == 0:
            return None
        if os.WIFEXITED(status):
            self.returncode = os.WEXITSTATUS(status)
        elif os.WIFSIGNALED(status):
            self.returncode = -os.WTERMSIG(status)
        else:
            self.returncode = 1
        return self.returncode

    def terminate(self):
        if self.poll() is not None:
            return
        try:
            os.killpg(self.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def kill(self):
        if self.poll() is not None:
            return
        try:
            os.killpg(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


class MultiUseApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — Multi-purpose workspace")
        self.geometry("1100x720")
        self.minsize(850, 580)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.current_page = "Home"
        self.dark_mode = True
        self.content = None
        self.nav_buttons = {}
        self._monitor_after_id = None
        self._terminal_process = None
        self._terminal_pty_master = None
        self._terminal_queue = queue.Queue()
        self._terminal_poll_id = None
        self.plugins = []
        self._build_shell()
        self.load_plugins()
        self.show_page("Home")

    def _build_shell(self):
        self.sidebar = tk.Frame(self, bg=PANEL, width=225)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = tk.Frame(self.sidebar, bg=PANEL)
        brand.pack(fill="x", padx=20, pady=(25, 30))
        tk.Label(brand, text="◆  MULTIUSE", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(brand, text="YOUR DESKTOP WORKSPACE", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(5, 0))

        tk.Label(self.sidebar, text="WORKSPACE", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=20, pady=(0, 9))

        for name, symbol in [
            ("Home", "⌂"), ("Notes", "▤"), ("Calculator", "＋"),
            ("File Tools", "▣"), ("Web", "◎"), ("Minecraft", "◇"),
            ("System Monitor", "▥"), ("Terminal", ">_"), ("Plugins", "✣")
        ]:
            btn = tk.Button(
                self.sidebar, text=f"  {symbol}    {name}", anchor="w",
                command=lambda n=name: self.show_page(n),
                bg=PANEL, fg=TEXT, activebackground=PANEL_HOVER,
                activeforeground=TEXT, relief="flat", bd=0,
                padx=14, pady=12, font=("Segoe UI", 10), cursor="hand2"
            )
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[name] = btn

        tk.Frame(self.sidebar, bg=BORDER, height=1).pack(fill="x", padx=18, pady=18)
        tk.Label(self.sidebar, text="APP", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=20, pady=(0, 9))
        for name, symbol in [("Settings", "⚙"), ("About", "ⓘ")]:
            btn = tk.Button(
                self.sidebar, text=f"  {symbol}    {name}", anchor="w",
                command=lambda n=name: self.show_page(n),
                bg=PANEL, fg=TEXT, activebackground=PANEL_HOVER,
                activeforeground=TEXT, relief="flat", bd=0,
                padx=14, pady=12, font=("Segoe UI", 10), cursor="hand2"
            )
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[name] = btn

        tk.Label(self.sidebar, text=f"Version {APP_VERSION}", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8)).pack(side="bottom", anchor="w", padx=22, pady=18)

        self.main = tk.Frame(self, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        topbar = tk.Frame(self.main, bg=BG)
        topbar.pack(fill="x", padx=34, pady=(24, 10))
        self.page_title = tk.Label(topbar, text="Home", bg=BG, fg=TEXT,
                                   font=("Segoe UI", 22, "bold"))
        self.page_title.pack(side="left")
        tk.Label(topbar, text="MULTI-PURPOSE DESKTOP APP", bg=BG, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(side="right", pady=10)

        # Scrollable page area: keeps the top bar fixed while allowing long
        # pages (especially Home) to scroll vertically.
        content_shell = tk.Frame(self.main, bg=BG)
        content_shell.pack(fill="both", expand=True, padx=34, pady=(12, 20))

        self.content_canvas = tk.Canvas(
            content_shell, bg=BG, highlightthickness=0, borderwidth=0
        )
        self.content_scrollbar = tk.Scrollbar(
            content_shell, orient="vertical", command=self.content_canvas.yview
        )
        self.content_canvas.configure(yscrollcommand=self.content_scrollbar.set)
        self.content_scrollbar.pack(side="right", fill="y")
        self.content_canvas.pack(side="left", fill="both", expand=True)

        self.content = tk.Frame(self.content_canvas, bg=BG)
        self.content_window = self.content_canvas.create_window(
            (0, 0), window=self.content, anchor="nw"
        )
        self.content.bind("<Configure>", self._update_content_scrollregion)
        self.content_canvas.bind("<Configure>", self._resize_content_window)
        self.content_canvas.bind("<Enter>", self._bind_mousewheel)
        self.content_canvas.bind("<Leave>", self._unbind_mousewheel)

    def _update_content_scrollregion(self, _event=None):
        self.content_canvas.configure(
            scrollregion=self.content_canvas.bbox("all")
        )

    def _resize_content_window(self, event):
        self.content_canvas.itemconfigure(self.content_window, width=event.width)

    def _bind_mousewheel(self, _event=None):
        self.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_mousewheel(self, _event=None):
        self.unbind_all("<MouseWheel>")

    def _on_mousewheel(self, event):
        if event.delta:
            self.content_canvas.yview_scroll(int(-event.delta / 120), "units")

    def clear_content(self):
        for child in self.content.winfo_children():
            child.destroy()
        self.content_canvas.yview_moveto(0)

    def show_page(self, name):
        self._stop_monitor_refresh()
        self.current_page = name
        self.page_title.config(text=name)
        for nav_name, button in self.nav_buttons.items():
            selected = nav_name == name
            button.config(bg=PANEL_HOVER if selected else PANEL,
                          fg=ACCENT if selected else TEXT)
        self.clear_content()
        getattr(self, f"page_{name.lower().replace(' ', '_')}")()

    def section_label(self, parent, text):
        tk.Label(parent, text=text, bg=BG, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(4, 10))

    def card(self, parent, title, description, action_text, command, tag="PLACEHOLDER"):
        frame = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        tk.Label(frame, text=tag, bg=PANEL, fg=ACCENT,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=18, pady=(16, 5))
        tk.Label(frame, text=title, bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=18)
        tk.Label(frame, text=description, bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9), wraplength=250, justify="left").pack(
                     anchor="w", padx=18, pady=(6, 16))
        tk.Button(frame, text=action_text, command=command, bg=ACCENT, fg="#08111f",
                  activebackground="#8bbaff", relief="flat", bd=0,
                  font=("Segoe UI", 9, "bold"), padx=13, pady=8,
                  cursor="hand2").pack(anchor="w", padx=18, pady=(0, 17))
        return frame

    def page_home(self):
        welcome = tk.Frame(self.content, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        welcome.pack(fill="x", pady=(0, 24))
        tk.Label(welcome, text="One place for your tools.", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 21, "bold")).pack(anchor="w", padx=24, pady=(22, 5))
        tk.Label(welcome, text="A starter workspace. Use the menu to open working tools or replace the placeholders with your own modules.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 10), wraplength=700,
                 justify="left").pack(anchor="w", padx=24, pady=(0, 22))

        self.section_label(self.content, "QUICK ACCESS")
        grid = tk.Frame(self.content, bg=BG)
        grid.pack(fill="x")
        cards = [
            ("Notes", "Write a note and save it as a text file.", "Open Notes",
             lambda: self.show_page("Notes"), "WORKING TOOL"),
            ("Calculator", "Perform basic arithmetic in a simple panel.", "Open Calculator",
             lambda: self.show_page("Calculator"), "WORKING TOOL"),
            ("File Tools", "Choose a folder and open it in Windows Explorer or Finder.", "Open File Tools",
             lambda: self.show_page("File Tools"), "WORKING TOOL"),
            ("Web shortcuts", "Open a useful website in your default browser.", "Open Web",
             lambda: self.show_page("Web"), "WORKING TOOL"),
            ("Minecraft", "Launch the bundled Eaglercraft game in its own fullscreen app window.", "Launch Minecraft",
             self.launch_minecraft, "HTML APP"),
            ("System Monitor", "View CPU, memory, storage, network and running processes.", "Open Monitor",
             lambda: self.show_page("System Monitor"), "SYSTEM TOOL"),
            ("Terminal", "Run commands in a built-in local command shell.", "Open Terminal",
             lambda: self.show_page("Terminal"), "DEVELOPER TOOL"),
            ("Plugin System", "Load extra features from Python files in the plugins folder.", "Manage Plugins",
             lambda: self.show_page("Plugins"), "EXTENSIONS"),
            ("Your next feature", "This card is a placeholder. Connect your own action here.", "Example action",
             lambda: messagebox.showinfo("Placeholder", "This is where your next feature will go."), "PLACEHOLDER"),
            ("Your next feature", "Add another tool without changing the overall menu design.", "Example action",
             lambda: messagebox.showinfo("Placeholder", "You can replace this with your own function."), "PLACEHOLDER"),
        ]
        for i, data in enumerate(cards):
            card = self.card(grid, *data)
            card.grid(row=i // 2, column=i % 2, sticky="nsew",
                      padx=(0, 12) if i % 2 == 0 else (12, 0), pady=10)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

    def page_minecraft(self):
        """Show the Minecraft launcher page in the MultiUse workspace."""
        self.section_label(self.content, "EAGLERCRAFT")
        panel = tk.Frame(
            self.content, bg=PANEL, padx=24, pady=24,
            highlightbackground=BORDER, highlightthickness=1
        )
        panel.pack(fill="x", anchor="nw")

        tk.Label(
            panel, text="Minecraft", bg=PANEL, fg=TEXT,
            font=("Segoe UI", 20, "bold")
        ).pack(anchor="w")
        tk.Label(
            panel,
            text="Launch the bundled Eaglercraft HTML game in a separate fullscreen window. "
                 "The game runs locally using the built-in web view; it does not open your default browser.",
            bg=PANEL, fg=MUTED, font=("Segoe UI", 10),
            wraplength=680, justify="left"
        ).pack(anchor="w", pady=(8, 18))

        game_file = self.resource_path("eaglercraft-26.2-zeus-skins.html")
        status = "Game file found" if game_file.is_file() else "Game file missing"
        status_color = ACCENT if game_file.is_file() else "#ff7777"
        tk.Label(
            panel, text=status, bg=PANEL, fg=status_color,
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", pady=(0, 14))

        tk.Button(
            panel, text="Launch Minecraft", command=self.launch_minecraft,
            bg=ACCENT, fg="#08111f", activebackground="#8bbaff",
            relief="flat", bd=0, font=("Segoe UI", 10, "bold"),
            padx=18, pady=11, cursor="hand2"
        ).pack(anchor="w")

    def launch_minecraft(self):
        """Launch the bundled HTML game in a separate native webview process."""
        html_path = self.resource_path("eaglercraft-26.2-zeus-skins.html")
        if not html_path.is_file():
            messagebox.showerror("Minecraft not found", f"The game file is missing:\n{html_path}")
            return

        try:
            if getattr(sys, "frozen", False):
                command = [sys.executable, "--html-window", str(html_path)]
            else:
                command = [sys.executable, str(Path(__file__).resolve()), "--html-window", str(html_path)]
            subprocess.Popen(command, cwd=str(html_path.parent))
        except Exception as exc:
            messagebox.showerror("Could not launch Minecraft", str(exc))

    def _on_close(self):
        self._stop_monitor_refresh()
        process = self._terminal_process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass
        if self._terminal_pty_master is not None:
            try:
                os.close(self._terminal_pty_master)
            except OSError:
                pass
            self._terminal_pty_master = None
        self.destroy()

    @staticmethod
    def resource_path(filename):
        """Find bundled resources in development and PyInstaller builds."""
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        return base / filename

    def page_notes(self):
        self.section_label(self.content, "QUICK NOTE")
        tk.Label(self.content, text="Type something below. Save it to a .txt file when you're ready.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 12))
        editor = tk.Text(self.content, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                         relief="flat", wrap="word", font=("Segoe UI", 11),
                         padx=14, pady=14, height=18,
                         highlightbackground=BORDER, highlightthickness=1)
        editor.pack(fill="both", expand=True)
        editor.insert("1.0", "Start writing here...")
        actions = tk.Frame(self.content, bg=BG)
        actions.pack(fill="x", pady=14)
        def save_note():
            path = filedialog.asksaveasfilename(
                defaultextension=".txt", filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
            )
            if path:
                Path(path).write_text(editor.get("1.0", "end-1c"), encoding="utf-8")
                messagebox.showinfo("Saved", f"Note saved to:\n{path}")
        tk.Button(actions, text="Save note", command=save_note, bg=ACCENT, fg="#08111f",
                  relief="flat", padx=16, pady=9, font=("Segoe UI", 9, "bold")).pack(side="left")

    def page_calculator(self):
        self.section_label(self.content, "BASIC CALCULATOR")
        panel = tk.Frame(self.content, bg=PANEL, padx=20, pady=20,
                         highlightbackground=BORDER, highlightthickness=1)
        panel.pack(anchor="nw", fill="x")
        expression = tk.StringVar()
        result = tk.StringVar(value="Enter an expression to begin.")
        entry = tk.Entry(panel, textvariable=expression, bg="#0d1118", fg=TEXT,
                         insertbackground=TEXT, relief="flat", font=("Segoe UI", 16))
        entry.pack(fill="x", ipady=12, pady=(0, 12))
        def calculate():
            try:
                answer = SafeCalculator.evaluate(expression.get())
                result.set(f"Result: {answer:g}" if isinstance(answer, float) else f"Result: {answer}")
            except Exception as exc:
                result.set(f"Error: {exc}")
        tk.Button(panel, text="Calculate", command=calculate, bg=ACCENT, fg="#08111f",
                  relief="flat", padx=16, pady=9, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(panel, textvariable=result, bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 12)).pack(anchor="w", pady=(18, 0))
        tk.Label(self.content, text="Supported: +  −  *  /  %  **  and brackets.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=12)
        entry.bind("<Return>", lambda _event: calculate())
        entry.focus_set()

    def page_file_tools(self):
        self.section_label(self.content, "FILE & FOLDER SHORTCUTS")
        panel = tk.Frame(self.content, bg=PANEL, padx=20, pady=20,
                         highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="x")
        tk.Label(panel, text="Choose a folder to open", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(panel, text="This uses your computer's normal file manager.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(5, 15))
        def choose_folder():
            folder = filedialog.askdirectory()
            if folder:
                import os
                os.startfile(folder) if hasattr(os, "startfile") else webbrowser.open(Path(folder).as_uri())
        tk.Button(panel, text="Choose and open folder", command=choose_folder,
                  bg=ACCENT, fg="#08111f", relief="flat", padx=16, pady=9,
                  font=("Segoe UI", 9, "bold")).pack(anchor="w")

    def page_web(self):
        self.section_label(self.content, "WEB SHORTCUTS")
        grid = tk.Frame(self.content, bg=BG)
        grid.pack(fill="x")
        for i, (name, url, desc) in enumerate([
            ("GitHub", "https://github.com", "Code hosting and repositories."),
            ("Python", "https://www.python.org", "Python language and documentation."),
            ("OpenAI", "https://openai.com", "OpenAI website."),
        ]):
            c = self.card(grid, name, desc, "Open website",
                          lambda u=url: webbrowser.open(u), "WEB SHORTCUT")
            c.grid(row=i, column=0, sticky="ew", pady=7)
            grid.columnconfigure(0, weight=1)

    # ------------------------- System Monitor -------------------------
    def page_system_monitor(self):
        try:
            import psutil
        except ImportError:
            tk.Label(self.content, text="System Monitor needs psutil. Run: py -3 -m pip install -r requirements.txt",
                     bg=BG, fg="#ff8888", font=("Segoe UI", 10)).pack(anchor="w")
            return

        self.section_label(self.content, "LIVE SYSTEM OVERVIEW")
        summary = tk.Frame(self.content, bg=BG)
        summary.pack(fill="x")
        self.monitor_vars = {key: tk.StringVar(value="Reading…") for key in ("cpu", "memory", "disk", "network")}
        for i, (key, label) in enumerate((("cpu", "CPU"), ("memory", "MEMORY"), ("disk", "SYSTEM DRIVE"), ("network", "NETWORK"))):
            card = tk.Frame(summary, bg=PANEL, padx=16, pady=15, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 3 else 6), pady=5)
            tk.Label(card, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, textvariable=self.monitor_vars[key], bg=PANEL, fg=TEXT, font=("Segoe UI", 17, "bold")).pack(anchor="w", pady=(8, 0))
            summary.columnconfigure(i, weight=1)

        process_panel = tk.Frame(self.content, bg=PANEL, padx=16, pady=14, highlightbackground=BORDER, highlightthickness=1)
        process_panel.pack(fill="both", expand=True, pady=(16, 0))
        header = tk.Frame(process_panel, bg=PANEL)
        header.pack(fill="x")
        tk.Label(header, text="TOP PROCESSES", bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Button(header, text="Refresh", command=self._refresh_system_monitor, bg=ACCENT, fg="#08111f", relief="flat", padx=12, pady=6).pack(side="right")
        columns = ("name", "pid", "cpu", "memory")
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("MultiUse.Treeview", background=PANEL, foreground=TEXT,
                        fieldbackground=PANEL, rowheight=27, borderwidth=0)
        style.configure("MultiUse.Treeview.Heading", background=PANEL_HOVER,
                        foreground=TEXT, relief="flat")
        style.map("MultiUse.Treeview", background=[("selected", ACCENT)],
                  foreground=[("selected", "#08111f")])
        self.process_tree = ttk.Treeview(process_panel, columns=columns, show="headings",
                                         height=12, style="MultiUse.Treeview")
        for col, heading, width in (("name", "Process", 330), ("pid", "PID", 90), ("cpu", "CPU %", 100), ("memory", "Memory %", 110)):
            self.process_tree.heading(col, text=heading)
            self.process_tree.column(col, width=width, anchor="w" if col == "name" else "center")
        self.process_tree.pack(fill="both", expand=True, pady=(12, 0))
        self._psutil = psutil
        psutil.cpu_percent(interval=None)
        for proc in psutil.process_iter():
            try: proc.cpu_percent(None)
            except (psutil.Error, OSError): pass
        self._refresh_system_monitor()
        self._schedule_monitor_refresh()

    def _refresh_system_monitor(self):
        if self.current_page != "System Monitor" or not hasattr(self, "_psutil"):
            return
        psutil = self._psutil
        try:
            self.monitor_vars["cpu"].set(f"{psutil.cpu_percent(interval=None):.0f}%")
            mem = psutil.virtual_memory()
            self.monitor_vars["memory"].set(f"{mem.percent:.0f}%  ({mem.used / (1024**3):.1f} / {mem.total / (1024**3):.1f} GB)")
            disk = psutil.disk_usage(str(Path.home().anchor or "/"))
            self.monitor_vars["disk"].set(f"{disk.percent:.0f}% used")
            net = psutil.net_io_counters()
            self.monitor_vars["network"].set(f"↑ {net.bytes_sent / (1024**2):.1f}  ↓ {net.bytes_recv / (1024**2):.1f} MB")
            rows = []
            for proc in psutil.process_iter(["pid", "name", "memory_percent"]):
                try:
                    rows.append((proc.info.get("name") or "Unknown", proc.info.get("pid", ""), proc.cpu_percent(None), proc.info.get("memory_percent") or 0))
                except (psutil.Error, OSError):
                    continue
            rows.sort(key=lambda item: (item[2], item[3]), reverse=True)
            for item in self.process_tree.get_children():
                self.process_tree.delete(item)
            for name, pid, cpu, memory in rows[:20]:
                self.process_tree.insert("", "end", values=(name, pid, f"{cpu:.1f}", f"{memory:.1f}"))
        except Exception as exc:
            self.monitor_vars["cpu"].set(f"Monitor error: {exc}")

    def _schedule_monitor_refresh(self):
        self._monitor_after_id = self.after(2000, self._monitor_tick)

    def _monitor_tick(self):
        self._monitor_after_id = None
        if self.current_page == "System Monitor":
            self._refresh_system_monitor()
            self._schedule_monitor_refresh()

    def _stop_monitor_refresh(self):
        if self._monitor_after_id is not None:
            try: self.after_cancel(self._monitor_after_id)
            except tk.TclError: pass
            self._monitor_after_id = None

    # ---------------------------- Terminal ----------------------------
    def page_terminal(self):
        self.section_label(self.content, "LOCAL COMMAND LINE")
        tk.Label(self.content, text="Commands run on your computer using your normal user account. Only run commands you understand.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=750, justify="left").pack(anchor="w", pady=(0, 10))
        panel = tk.Frame(self.content, bg="#090d13", highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="both", expand=True)
        self.terminal_output = tk.Text(panel, bg="#090d13", fg="#d7e5f5", insertbackground=TEXT,
                                       relief="flat", wrap="word", font=("Cascadia Mono", 10), padx=12, pady=12)
        self.terminal_output.pack(fill="both", expand=True)
        self.terminal_output.insert("end", "MultiUse Terminal\nType a command below and press Enter.\n\n")
        self.terminal_output.configure(state="disabled")
        command_row = tk.Frame(self.content, bg=BG)
        command_row.pack(fill="x", pady=(10, 0))
        self.terminal_entry = tk.Entry(command_row, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                                       relief="flat", font=("Cascadia Mono", 10))
        self.terminal_entry.pack(side="left", fill="x", expand=True, ipady=10)
        self.terminal_entry.bind("<Return>", self._terminal_send)
        tk.Button(command_row, text="Run", command=self._terminal_send, bg=ACCENT, fg="#08111f",
                  relief="flat", padx=18, pady=8).pack(side="left", padx=(8, 0))
        tk.Button(command_row, text="Clear", command=self._terminal_clear, bg=PANEL_HOVER, fg=TEXT,
                  relief="flat", padx=14, pady=8).pack(side="left", padx=(8, 0))
        self._start_terminal()
        self._poll_terminal_queue()
        self.terminal_entry.focus_set()

    def _start_terminal(self):
        if self._terminal_process is not None and self._terminal_process.poll() is None:
            return

        # Windows keeps its native PowerShell/cmd pipe implementation.
        if os.name == "nt":
            powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
            if powershell:
                shell = [powershell, "-NoLogo", "-NoProfile", "-Command", "-"]
                banner = "PowerShell ready."
            else:
                shell = [os.environ.get("COMSPEC", "cmd.exe"), "/Q"]
                banner = "Windows command shell (cmd.exe) ready."
            try:
                self._terminal_process = subprocess.Popen(
                    shell, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                    errors="replace", bufsize=1
                )
                self._terminal_pty_master = None
                self._terminal_append(banner + "\n")
                threading.Thread(target=self._terminal_reader,
                                 args=(self._terminal_process, None), daemon=True).start()
            except Exception as exc:
                self._terminal_append(f"Could not start shell: {exc}\n")
            return

        # Release a previous PTY if the shell was restarted after `exit`.
        if self._terminal_pty_master is not None:
            try:
                os.close(self._terminal_pty_master)
            except OSError:
                pass
            self._terminal_pty_master = None

        shell_path = os.environ.get("SHELL") or "/bin/zsh"
        if not Path(shell_path).is_file():
            shell_path = "/bin/bash" if Path("/bin/bash").is_file() else "/bin/sh"

        master_fd = None
        try:
            import pty
            pid, master_fd = pty.fork()
            if pid == 0:
                # pty.fork() creates a new session and controlling terminal.
                env = os.environ.copy()
                env.setdefault("TERM", "xterm-256color")
                env.setdefault("COLORTERM", "truecolor")
                try:
                    os.execvpe(shell_path, [shell_path, "-i"], env)
                except Exception as exc:
                    os.write(2, f"MultiUse could not launch shell: {exc}\n".encode())
                    os._exit(127)

            self._terminal_process = UnixPTYProcess(pid)
            self._terminal_pty_master = master_fd
            master_fd = None
            self._terminal_append(
                f"Terminal ready: {shell_path}\n"
                "macOS PTY mode: controlling terminal enabled.\n"
            )
            threading.Thread(
                target=self._terminal_reader,
                args=(self._terminal_process, self._terminal_pty_master),
                daemon=True
            ).start()
        except Exception as exc:
            self._terminal_append(f"Could not start terminal: {exc}\n")
        finally:
            if master_fd is not None:
                try:
                    os.close(master_fd)
                except OSError:
                    pass

    def _terminal_reader(self, process, pty_fd=None):
        try:
            if pty_fd is None:
                for line in iter(process.stdout.readline, ""):
                    self._terminal_queue.put(line)
            else:
                while True:
                    try:
                        chunk = os.read(pty_fd, 4096)
                    except OSError as exc:
                        if exc.errno == errno.EIO:
                            break
                        raise
                    if not chunk:
                        break
                    self._terminal_queue.put(chunk.decode("utf-8", errors="replace"))
        except Exception as exc:
            self._terminal_queue.put(f"\n[Terminal reader error: {exc}]\n")
        finally:
            if pty_fd is not None:
                try:
                    os.close(pty_fd)
                except OSError:
                    pass
                if self._terminal_pty_master == pty_fd:
                    self._terminal_pty_master = None
            if pty_fd is not None:
                try:
                    process.poll()
                except Exception:
                    pass
            self._terminal_queue.put("\n[Shell process ended]\n")

    def _terminal_send(self, _event=None):
        command = self.terminal_entry.get().strip()
        if not command:
            return "break"
        self.terminal_entry.delete(0, "end")
        self._terminal_append(f"> {command}\n")
        process = self._terminal_process
        if process is None or process.poll() is not None:
            self._start_terminal()
            process = self._terminal_process
        try:
            if self._terminal_pty_master is not None:
                os.write(self._terminal_pty_master, (command + "\n").encode("utf-8"))
            elif process is not None:
                process.stdin.write(command + "\n")
                process.stdin.flush()
            else:
                raise RuntimeError("The shell could not be started.")
        except Exception as exc:
            self._terminal_append(f"[Could not send command: {exc}]\n")
        return "break"

    def _terminal_append(self, value):
        if not hasattr(self, "terminal_output") or not self.terminal_output.winfo_exists():
            return
        self.terminal_output.configure(state="normal")
        self.terminal_output.insert("end", value)
        self.terminal_output.see("end")
        self.terminal_output.configure(state="disabled")

    def _poll_terminal_queue(self):
        if self.current_page != "Terminal" or not hasattr(self, "terminal_output"):
            return
        try:
            while True:
                self._terminal_append(self._terminal_queue.get_nowait())
        except queue.Empty:
            pass
        self._terminal_poll_id = self.after(100, self._poll_terminal_queue)

    def _terminal_clear(self):
        if hasattr(self, "terminal_output"):
            self.terminal_output.configure(state="normal")
            self.terminal_output.delete("1.0", "end")
            self.terminal_output.configure(state="disabled")

    # ----------------------------- Plugins ----------------------------
    def register_plugin(self, name, description, action_label, callback):
        """Plugin API: callback(parent_frame, app) builds or runs its UI."""
        if not name or not callable(callback):
            raise ValueError("A plugin needs a name and callable callback.")
        self.plugins.append({"name": str(name), "description": str(description),
                             "action_label": str(action_label), "callback": callback})

    def load_plugins(self):
        if getattr(sys, "frozen", False):
            plugin_dir = Path.home() / ".multiuse" / "plugins"
            plugin_dir.mkdir(parents=True, exist_ok=True)
            bundled_example = self.resource_path("plugins") / "example_hello.py"
            example_target = plugin_dir / "example_hello.py"
            if bundled_example.is_file() and not example_target.exists():
                shutil.copy2(bundled_example, example_target)
        else:
            plugin_dir = Path(__file__).resolve().parent / "plugins"
            plugin_dir.mkdir(exist_ok=True)
        loaded, errors = [], []
        self.plugins = []
        for file in sorted(plugin_dir.glob("*.py")):
            if file.name.startswith("_"):
                continue
            try:
                module_name = f"multiuse_plugin_{file.stem}"
                spec = importlib.util.spec_from_file_location(module_name, file)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.register(self)
                loaded.append(file.name)
            except Exception as exc:
                errors.append(f"{file.name}: {exc}")
        return loaded, errors

    def page_plugins(self):
        self.section_label(self.content, "EXTENSIONS")
        intro = tk.Frame(self.content, bg=PANEL, padx=18, pady=16, highlightbackground=BORDER, highlightthickness=1)
        intro.pack(fill="x", pady=(0, 12))
        tk.Label(intro, text="Extend MultiUse with Python plugins.", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(intro, text="Place a .py plugin in the plugins folder, then reload. Only install plugins from sources you trust: plugins run with the same permissions as MultiUse.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=730, justify="left").pack(anchor="w", pady=(6, 10))
        tk.Button(intro, text="Reload plugins", command=self._reload_plugins, bg=ACCENT, fg="#08111f",
                  relief="flat", padx=14, pady=8).pack(anchor="w")
        self.plugin_list_frame = tk.Frame(self.content, bg=BG)
        self.plugin_list_frame.pack(fill="x")
        self._render_plugins()

    def _reload_plugins(self):
        loaded, errors = self.load_plugins()
        self._render_plugins()
        message = f"Loaded {len(loaded)} plugin(s)."
        if errors:
            message += "\n\nErrors:\n" + "\n".join(errors)
        messagebox.showinfo("Plugin reload", message)

    def _render_plugins(self):
        if not hasattr(self, "plugin_list_frame") or not self.plugin_list_frame.winfo_exists():
            return
        for child in self.plugin_list_frame.winfo_children(): child.destroy()
        if not self.plugins:
            tk.Label(self.plugin_list_frame, text="No plugins loaded. Add a .py file to the plugins folder.",
                     bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", pady=12)
        for plugin in self.plugins:
            card = tk.Frame(self.plugin_list_frame, bg=PANEL, padx=18, pady=14,
                            highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill="x", pady=6)
            tk.Label(card, text=plugin["name"], bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w")
            tk.Label(card, text=plugin["description"], bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                     wraplength=700, justify="left").pack(anchor="w", pady=(4, 10))
            tk.Button(card, text=plugin["action_label"], command=lambda p=plugin: self._run_plugin(p),
                      bg=ACCENT, fg="#08111f", relief="flat", padx=12, pady=7).pack(anchor="w")

    def _run_plugin(self, plugin):
        window = tk.Toplevel(self)
        window.title(f"MultiUse Plugin — {plugin['name']}")
        window.geometry("600x420")
        window.configure(bg=BG)
        try:
            plugin["callback"](window, self)
        except Exception as exc:
            window.destroy()
            messagebox.showerror("Plugin error", f"{plugin['name']} failed:\n{exc}")

    def page_settings(self):
        self.section_label(self.content, "PREFERENCES")
        panel = tk.Frame(self.content, bg=PANEL, padx=20, pady=20,
                         highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="x")
        tk.Label(panel, text="Appearance", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(panel, text="The starter version uses a dark theme. Theme switching can be added next.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=650,
                 justify="left").pack(anchor="w", pady=(7, 14))
        tk.Button(panel, text="Reset window size", command=lambda: self.geometry("1100x720"),
                  bg=ACCENT, fg="#08111f", relief="flat", padx=14, pady=8).pack(anchor="w")

    def page_about(self):
        self.section_label(self.content, "ABOUT THIS PROJECT")
        panel = tk.Frame(self.content, bg=PANEL, padx=22, pady=22,
                         highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="x")
        tk.Label(panel, text="MultiUse", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 20, "bold")).pack(anchor="w")
        tk.Label(panel, text=f"Version {APP_VERSION}\n\nA multi-purpose desktop workspace built with Python and Tkinter.\n\nIncludes Notes, Calculator, File Tools, Web shortcuts, Minecraft launcher, System Monitor, Terminal and Python plugins.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 10),
                 justify="left").pack(anchor="w", pady=(10, 0))


def run_html_window(html_file):
    """Run the HTML app in pywebview; this runs in its own process."""
    try:
        import webview
    except ImportError:
        messagebox.showerror(
            "Missing dependency",
            "pywebview is not installed. Run: py -m pip install -r requirements.txt",
        )
        return 1

    html_path = Path(html_file).resolve()
    if not html_path.is_file():
        messagebox.showerror("HTML file not found", str(html_path))
        return 1

    webview.create_window(
        "MultiUse — Minecraft",
        html_path.as_uri(),
        fullscreen=True,
        text_select=False,
        zoomable=False,
    )
    # pywebview uses WebView2 on Windows and WKWebView on macOS.
    webview.start(debug=False)
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--html-window":
        raise SystemExit(run_html_window(sys.argv[2]))
    app = MultiUseApp()
    app.mainloop()
