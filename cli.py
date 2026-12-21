"""Command-line client: one task, optional dry run, with latency numbers.

  python cli.py "打开计算器算 47*16"              # live: really moves the mouse
  python cli.py "..." --dry-run                    # plan only, nothing is executed
  python cli.py --bench                            # pre-warm vs cold latency on the current screen, nothing executed
"""
import argparse
import ctypes
import json
import time

import skydive  # noqa: F401  (DPI awareness first)
from skydive import observe
from skydive.agent import Agent
from skydive.config import Config
from skydive.engine import Engine


def bench(agent: Agent, task: str):
    cfg = agent.cfg
    cfg.dry_run = True
    print("== 1) cold: capture + request in one go")
    agent.warm = None
    cold = agent.run_task(task)[0]
    print("== 2) pre-warmed: screen sent ahead while the user is still talking, then the command")
    obs = agent.observe_now()
    w = agent.prewarm(obs)
    print(f"   prewarm took {w.ms} ms (hidden behind speech), capture {obs.capture_ms} ms, UIA {obs.uia_ms} ms "
          f"({len(obs.elements)} elements)")
    hot = agent.run_task(task)[0]
    print(json.dumps({"cold": cold, "prewarmed": hot}, ensure_ascii=False, indent=1))
    print(f"\n首字延迟: cold {cold['ttft_ms']} ms -> prewarmed {hot['ttft_ms']} ms "
          f"(cached {hot['cached']}/{hot['prompt']} tokens)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", nargs="?", default="看看屏幕上是什么，把鼠标移到屏幕正中间。")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--effort", default="off", choices=["off", "low", "high"])
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds to wait before moving mouse")
    a = ap.parse_args()

    ctypes.windll.kernel32.SetConsoleTitleW("Skydive-Qwen4 console")
    cfg = Config(base_url=a.url, effort=a.effort, dry_run=a.dry_run, prewarm=False)
    eng = Engine(cfg)
    if not eng.healthy():
        raise SystemExit(f"Strata is not answering at {a.url}; run start-strata.ps1 first")
    agent = Agent(cfg, eng)
    if a.bench:
        bench(agent, a.task)
        return
    if not a.dry_run and a.delay > 0:
        print(f"{a.delay:g} 秒后开始操作桌面（把鼠标甩到屏幕左上角可随时中止）...")
        time.sleep(a.delay)
    t0 = time.perf_counter()
    rep = agent.run_task(a.task)
    print(f"\n总耗时 {time.perf_counter() - t0:.1f} s, {len(rep)} 轮")


if __name__ == "__main__":
    main()
