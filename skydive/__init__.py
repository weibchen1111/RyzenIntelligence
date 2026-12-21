"""Skydive-Qwen4: a Windows replica of the video's local "Skydive" computer-use stack.

Layers (same split as the video's "同一个模型, 改了四层"):
  client   -> app.py (floating input bar, hidden from screenshots) / cli.py
  desktop  -> observe.py (screen + UI Automation) and actions.py (mouse / keyboard)
  loop     -> agent.py (screen pre-warming, batched action planning, closed loop)
  engine   -> engine.py (Strata Qwen4-35B-A3B, GPU vision reader, conversation cache)
"""
import ctypes

# Must happen before tkinter / pyautogui / uiautomation touch the screen: physical pixels everywhere.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:  # noqa: BLE001
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass
