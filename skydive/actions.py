"""Layer 2b: the hands - deterministic mouse / keyboard primitives (the "engineering gains" of the video)."""
import ctypes
import math
import os
import threading
import time

import pyautogui
import pyperclip
import win32con
import win32gui

from .observe import Observation

pyautogui.FAILSAFE = True   # slam the mouse into the top-left corner to abort immediately
pyautogui.PAUSE = 0.01

APP_ALIASES = {
    "calc": "calc.exe", "calculator": "calc.exe", "计算器": "calc.exe",
    "notepad": "notepad.exe", "记事本": "notepad.exe",
    "paint": "mspaint.exe", "mspaint": "mspaint.exe", "画图": "mspaint.exe",
    "whiteboard": "ms-whiteboard-cmd:", "白板": "ms-whiteboard-cmd:",
    "explorer": "explorer.exe", "资源管理器": "explorer.exe",
    "clock": "ms-clock:", "时钟": "ms-clock:", "settings": "ms-settings:", "设置": "ms-settings:",
}


class Stopped(Exception):
    pass


def focus_window(hwnd: int) -> None:
    """SetForegroundWindow with the AttachThreadInput trick (no stray Alt press)."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        return
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        fg = u32.GetForegroundWindow()
        if fg == hwnd:
            return
        fg_thread = u32.GetWindowThreadProcessId(fg, None)
        me = k32.GetCurrentThreadId()
        u32.AttachThreadInput(fg_thread, me, True)
        u32.SetForegroundWindow(hwnd)
        u32.BringWindowToTop(hwnd)
        u32.AttachThreadInput(fg_thread, me, False)
    except Exception:  # noqa: BLE001
        pass


class Executor:
    def __init__(self, stop: threading.Event):
        self.stop = stop

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _px(obs: Observation, x, y):
        m = obs.mon
        x = min(max(float(x), 0.0), 1000.0)
        y = min(max(float(y), 0.0), 1000.0)
        return int(m["left"] + x * (m["width"] - 1) / 1000), int(m["top"] + y * (m["height"] - 1) / 1000)

    def _xy(self, a: dict, obs: Observation):
        if "id" in a:
            el = next((e for e in obs.elements if e["id"] == int(a["id"])), None)
            if el is None:
                raise ValueError(f"element id {a['id']} not in this observation")
            return el["px"], el["py"]
        return self._px(obs, a["x"], a["y"])

    def _check(self):
        if self.stop.is_set():
            raise Stopped()

    def _stroke(self, pts):
        pyautogui.moveTo(*pts[0])
        pyautogui.mouseDown()
        try:
            for p in pts[1:]:
                self._check()
                pyautogui.moveTo(*p, duration=0.0, _pause=False)
                time.sleep(0.008)
        finally:
            pyautogui.mouseUp()

    @staticmethod
    def _paste(text: str):
        try:
            old = pyperclip.paste()
        except Exception:  # noqa: BLE001
            old = None
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.08)
        if old is not None:
            try:
                pyperclip.copy(old)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ main
    def run(self, actions: list, obs: Observation, log=print) -> int:
        focus_window(obs.target_hwnd)
        done = 0
        for a in actions:
            self._check()
            t = (a.get("type") or "").lower()
            try:
                self._one(t, a, obs)
                done += 1
                log(f"  ✓ {t} {self._brief(a)}")
            except Stopped:
                raise
            except Exception as e:  # noqa: BLE001
                log(f"  ✗ {t} {self._brief(a)}: {e}")
        return done

    @staticmethod
    def _brief(a: dict) -> str:
        return ", ".join(f"{k}={v}" for k, v in a.items() if k != "type")[:80]

    def _one(self, t: str, a: dict, obs: Observation):
        if t in ("click", "click_element"):
            pyautogui.click(*self._xy(a, obs))
        elif t == "double_click":
            pyautogui.doubleClick(*self._xy(a, obs))
        elif t == "right_click":
            pyautogui.rightClick(*self._xy(a, obs))
        elif t == "move":
            pyautogui.moveTo(*self._xy(a, obs))
        elif t in ("drag", "line"):
            p1, p2 = self._px(obs, a["x1"], a["y1"]), self._px(obs, a["x2"], a["y2"])
            n = 12
            self._stroke([(p1[0] + (p2[0] - p1[0]) * i // n, p1[1] + (p2[1] - p1[1]) * i // n) for i in range(n + 1)])
        elif t == "path":
            pts = [self._px(obs, x, y) for x, y in a["points"]]
            if len(pts) >= 2:
                self._stroke(pts)
        elif t == "circle":
            cx, cy = self._px(obs, a["cx"], a["cy"])
            r = float(a["r"]) * obs.mon["width"] / 1000          # r in x units: round on screen
            self._stroke([(int(cx + r * math.cos(2 * math.pi * i / 48)), int(cy + r * math.sin(2 * math.pi * i / 48)))
                          for i in range(49)])
        elif t == "type":
            txt = str(a.get("text", ""))
            if txt.isascii() and "\n" not in txt and len(txt) <= 40:
                pyautogui.write(txt, interval=0.02)
            else:
                self._paste(txt)
        elif t == "key":
            keys = a.get("keys") or [a.get("key")]
            keys = [str(k).lower().replace("windows", "win") for k in keys if k]
            pyautogui.hotkey(*keys) if len(keys) > 1 else pyautogui.press(keys[0])
        elif t == "scroll":
            if "x" in a:
                pyautogui.moveTo(*self._px(obs, a["x"], a["y"]))
            pyautogui.scroll(int(a.get("amount", -3)) * 120)
        elif t == "launch":
            target = str(a["target"]).strip()
            prev_fg = win32gui.GetForegroundWindow()
            os.startfile(APP_ALIASES.get(target.lower(), target))
            deadline = time.perf_counter() + 2.0
            while time.perf_counter() < deadline:
                self._check()
                fg = win32gui.GetForegroundWindow()
                if fg and fg != prev_fg and win32gui.IsWindowVisible(fg):
                    time.sleep(0.18)
                    break
                time.sleep(0.05)
        elif t == "focus":
            idx = int(str(a["window"]).lstrip("wW")) - 1
            focus_window(obs.windows[idx][0])
            time.sleep(0.1)
        elif t == "snap":
            pyautogui.hotkey("win", "left" if str(a.get("side", "left")).lower() == "left" else "right")
            time.sleep(0.2)
            pyautogui.press("esc")    # dismiss Snap Assist's "pick the other half" overlay
        elif t == "wait":
            time.sleep(min(float(a.get("ms", 500)), 5000) / 1000)
        else:
            raise ValueError("unknown action")
