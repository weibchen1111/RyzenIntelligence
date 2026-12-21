"""Layer 1: the client - a floating command bar that screenshots cannot see.

* Always on top at the bottom of the screen; SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE) keeps it out of
  every frame, so the model sees your real desktop, not the bar.
* The window you used last (not the bar) stays the target.
* Voice: click the box and press Win+H (Windows voice typing). While you talk the screen is already pre-warmed.
* Enter runs the command, Esc stops a running task, drag the bar with the right mouse button, x closes.
"""
import ctypes
import queue
import threading
import tkinter as tk

import skydive  # noqa: F401  (DPI awareness before tkinter)
from skydive.agent import Agent
from skydive.config import Config
from skydive.engine import Engine

WDA_EXCLUDEFROMCAPTURE = 0x11
u32 = ctypes.windll.user32


class Bar:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.engine = Engine(cfg)
        self.hwnd = 0
        self.last_target = 0
        self.q: queue.Queue = queue.Queue()
        self.agent = Agent(cfg, self.engine, target_fn=lambda: self.last_target,
                           exclude_fn=lambda: {self.hwnd}, log=self.log)

        self.root = root = tk.Tk()
        root.title("Skydive-Qwen4 bar")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.94)
        root.configure(bg="#14161c")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = 1100, 92
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{sh - h - 90}")

        top = tk.Frame(root, bg="#14161c")
        top.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(top, text="◆ Qwen4", fg="#7fd1ff", bg="#14161c", font=("Segoe UI", 12, "bold")).pack(side="left")
        self.entry = tk.Entry(top, font=("Microsoft YaHei UI", 14), bg="#1f232c", fg="#f0f0f0",
                              insertbackground="#f0f0f0", relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, padx=10, ipady=4)
        self.entry.bind("<Return>", self.on_enter)
        self.entry.bind("<Escape>", lambda _e: self.agent.stop.set())
        tk.Button(top, text="✕", command=self.close, bg="#14161c", fg="#999", relief="flat",
                  activebackground="#333").pack(side="right")
        self.status = tk.Label(root, text="连接 Strata…", fg="#9aa4b2", bg="#14161c", anchor="w",
                               font=("Microsoft YaHei UI", 10))
        self.status.pack(fill="x", padx=14)
        for wdg in (root, self.status):
            wdg.bind("<ButtonPress-3>", self._drag_start)
            wdg.bind("<B3-Motion>", self._drag_move)

        root.after(50, self._setup_window)
        root.after(200, self._track_target)
        root.after(100, self._drain)
        threading.Thread(target=self._connect, daemon=True).start()

    # ---------------------------------------------------------------- window plumbing
    def _setup_window(self):
        self.root.update_idletasks()
        self.hwnd = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        if not u32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE):
            self.log("警告: 无法把输入条排除出截图（需要 Win10 2004+）", kind="error")

    def _track_target(self):
        fg = u32.GetForegroundWindow()
        if fg and fg != self.hwnd:
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(fg, buf, 256)
            if not buf.value.startswith(self.cfg.own_title_prefix):
                self.last_target = fg
        self.root.after(200, self._track_target)

    def _drag_start(self, e):
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    # ---------------------------------------------------------------- logging (thread-safe)
    def log(self, text: str, kind: str = ""):
        print(text, flush=True)
        self.q.put((text, kind))

    def _drain(self):
        try:
            while True:
                text, kind = self.q.get_nowait()
                color = {"error": "#ff8080", "step": "#9be89b", "prewarm": "#6b7380"}.get(kind, "#9aa4b2")
                self.status.config(text=text[:160], fg=color)
        except queue.Empty:
            pass
        self.root.after(80, self._drain)

    # ---------------------------------------------------------------- actions
    def _connect(self):
        if self.engine.healthy():
            self.log("Strata 已连接 · 屏幕预热中 · 输入指令回车执行（Win+H 语音输入）")
            self.agent.start_prewarm_loop()
        else:
            self.log(f"连不上 {self.cfg.base_url}，请先运行 start-strata.ps1", kind="error")

    def on_enter(self, _e=None):
        task = self.entry.get().strip()
        if not task or self.agent.busy.is_set():
            return
        self.entry.delete(0, "end")
        self.log(f"▶ {task}")
        threading.Thread(target=self._run, args=(task,), daemon=True).start()

    def _run(self, task: str):
        try:
            rep = self.agent.run_task(task)
            if rep:
                self.log(f"✔ {rep[-1]['say']}  ({len(rep)} 轮, 首轮首字 {rep[0]['ttft_ms']} ms)", kind="step")
        except Exception as e:  # noqa: BLE001
            self.log(f"出错: {e}", kind="error")

    def close(self):
        self.agent.quit.set()
        self.agent.stop.set()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--effort", default="off", choices=["off", "low", "high"])
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    ctypes.windll.kernel32.SetConsoleTitleW("Skydive-Qwen4 console")
    Bar(Config(base_url=a.url, effort=a.effort, dry_run=a.dry_run)).run()
