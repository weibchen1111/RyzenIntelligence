"""Layer 2a: what the model sees - the primary screen, the open windows, and UI Automation elements."""
import base64
import ctypes
import io
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field

import mss
import numpy as np
import uiautomation as auto
import win32con
import win32gui
from PIL import Image

from .config import Config

_tls = threading.local()

INTERESTING = {
    "ButtonControl", "EditControl", "MenuItemControl", "ListItemControl", "TabItemControl",
    "HyperlinkControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl", "TreeItemControl",
    "DocumentControl", "SplitButtonControl", "MenuBarControl", "SliderControl", "DataItemControl",
}


def _sct():
    if not hasattr(_tls, "sct"):
        _tls.sct = mss.mss()
    return _tls.sct


def primary_monitor() -> dict:
    mons = _sct().monitors[1:]
    for m in mons:
        if m["left"] == 0 and m["top"] == 0:
            return m
    return mons[0]


def grab():
    m = primary_monitor()
    s = _sct().grab(m)
    return Image.frombytes("RGB", s.size, s.bgra, "raw", "BGRX"), m


def thumb(img: Image.Image | None = None) -> np.ndarray:
    if img is None:
        img, _ = grab()
    return np.asarray(img.resize((64, 36)).convert("L"), dtype=np.int16)


def diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a - b).mean())


def wait_stable(max_s: float = 2.0, settle: float = 0.6) -> None:
    """Wait until two consecutive thumbnails 120 ms apart agree (the UI stopped animating)."""
    time.sleep(0.15)
    t_end = time.perf_counter() + max_s
    prev = thumb()
    while time.perf_counter() < t_end:
        time.sleep(0.12)
        cur = thumb()
        if diff(cur, prev) < settle:
            return
        prev = cur


# ----------------------------------------------------------------------------- windows

def _cloaked(hwnd: int) -> bool:
    v = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:  # noqa: BLE001
        return False
    return v.value != 0


def is_own(hwnd: int, cfg: Config, exclude: set) -> bool:
    if hwnd in exclude:
        return True
    try:
        return win32gui.GetWindowText(hwnd).startswith(cfg.own_title_prefix)
    except Exception:  # noqa: BLE001
        return False


def list_windows(cfg: Config, exclude: set) -> list:
    out = []

    def cb(h, _):
        try:
            if is_own(h, cfg, exclude) or not win32gui.IsWindowVisible(h) or win32gui.IsIconic(h):
                return True
            title = win32gui.GetWindowText(h).strip()
            if not title or title == "Program Manager":
                return True
            if win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW:
                return True
            if _cloaked(h):
                return True
            l, t, r, b = win32gui.GetWindowRect(h)
            if r - l < 80 or b - t < 60:
                return True
            out.append((h, title[:60]))
        except Exception:  # noqa: BLE001
            pass
        return True

    win32gui.EnumWindows(cb, None)
    return out[:12]  # z-order, topmost first


# ----------------------------------------------------------------------------- UI Automation

def list_elements(hwnd: int, mon: dict, cfg: Config) -> list:
    out = []
    if not hwnd:
        return out
    t0 = time.perf_counter()
    with auto.UIAutomationInitializerInThread(debug=False):
        try:
            root = auto.ControlFromHandle(hwnd)
            for c, _depth in auto.WalkControl(root, includeTop=False, maxDepth=16):
                if time.perf_counter() - t0 > cfg.uia_budget_s or len(out) >= cfg.uia_max_elements:
                    break
                try:
                    ct = c.ControlTypeName
                    if ct not in INTERESTING:
                        continue
                    r = c.BoundingRectangle
                    if r.width() <= 3 or r.height() <= 3 or c.IsOffscreen:
                        continue
                    name = (c.Name or c.AutomationId or "").replace("\n", " ").strip()[:40]
                    if not name and ct not in ("EditControl", "DocumentControl"):
                        continue
                    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                    if not (mon["left"] <= cx < mon["left"] + mon["width"] and mon["top"] <= cy < mon["top"] + mon["height"]):
                        continue
                    out.append({
                        "id": len(out) + 1,
                        "type": ct[:-7],
                        "name": name,
                        "x": round((cx - mon["left"]) * 1000 / mon["width"]),
                        "y": round((cy - mon["top"]) * 1000 / mon["height"]),
                        "px": cx, "py": cy,
                    })
                except Exception:  # noqa: BLE001
                    continue
        except Exception:  # noqa: BLE001
            pass
    return out


# ----------------------------------------------------------------------------- observation

@dataclass
class Observation:
    image_url: str
    thumb: np.ndarray
    mon: dict
    target_hwnd: int
    target_title: str
    windows: list = field(default_factory=list)    # [(hwnd, title)]
    elements: list = field(default_factory=list)
    capture_ms: int = 0
    uia_ms: int = 0

    def text(self) -> str:
        lines = [
            f"[SCREEN] primary screen {self.mon['width']}x{self.mon['height']}, coordinates normalized 0-1000.",
            f'Foreground window: "{self.target_title}"',
            "Open windows: " + " ; ".join(f'[w{i + 1}] "{t}"' for i, (_h, t) in enumerate(self.windows)),
            "UI elements of the foreground window (id type \"name\" @x,y):",
        ]
        lines += [f'[{e["id"]}] {e["type"]} "{e["name"]}" @{e["x"]},{e["y"]}' for e in self.elements] or ["(none)"]
        return "\n".join(lines)

    def message(self) -> dict:
        return {"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": self.image_url}},
            {"type": "text", "text": self.text()},
        ]}


def capture(target_hwnd: int | None, cfg: Config, exclude: set) -> Observation:
    t0 = time.perf_counter()
    img, mon = grab()
    th = thumb(img)
    small = img.resize((cfg.frame_w, cfg.frame_h), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    small.save(buf, format="JPEG", quality=cfg.jpeg_quality)
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    t1 = time.perf_counter()

    windows = list_windows(cfg, exclude)
    if not target_hwnd or is_own(target_hwnd, cfg, exclude) or not win32gui.IsWindow(target_hwnd):
        fg = win32gui.GetForegroundWindow()
        target_hwnd = fg if fg and not is_own(fg, cfg, exclude) else (windows[0][0] if windows else 0)
    title = win32gui.GetWindowText(target_hwnd)[:60] if target_hwnd else ""
    elements = list_elements(target_hwnd, mon, cfg)
    t2 = time.perf_counter()
    return Observation(url, th, mon, target_hwnd, title, windows, elements,
                       round((t1 - t0) * 1000), round((t2 - t1) * 1000))
