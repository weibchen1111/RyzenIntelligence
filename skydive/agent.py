"""Layer 3: the task loop - screen pre-warming, batched planning, closed-loop execution."""
import json
import re
import threading
import time
from dataclasses import dataclass

from . import observe
from .actions import Executor, Stopped
from .config import Config
from .engine import Engine

SYSTEM = """You are Skydive-Win, a fast computer-use agent operating a real Windows 11 desktop for the user.
Every turn you get a screenshot of the whole primary screen, the open windows, and the UI elements (Windows UI Automation) of the foreground window with their centers.
Coordinates are integers 0-1000 relative to the full screen: x from the left edge, y from the top edge.

Reply with ONLY one JSON object, no prose, no code fences:
{"say": "<one short sentence for the user, in the user's language>", "actions": [ ... ], "done": true|false}

Actions:
{"type":"click_element","id":N}              click a listed UI element (most reliable, prefer it)
{"type":"click","x":X,"y":Y}                 also "double_click", "right_click", "move"
{"type":"drag","x1":..,"y1":..,"x2":..,"y2":..}  press, move, release (also draws a straight line)
{"type":"path","points":[[x,y],[x,y],...]}   hold the left button along the points (freehand drawing)
{"type":"circle","cx":..,"cy":..,"r":..}     draw a circle with the left button held (r in x units)
{"type":"type","text":"..."}                 type text into the focused field
{"type":"key","keys":["ctrl","s"]}           press a key or a key combination
{"type":"scroll","x":..,"y":..,"amount":-5}  negative scrolls down
{"type":"launch","target":"calc"}            start an app, file or URL (calc, notepad, mspaint, whiteboard, clock, https://...)
{"type":"focus","window":"w2"}               bring a listed window to the front
{"type":"snap","side":"left"}                snap the foreground window to the left or right half
{"type":"wait","ms":500}

Rules:
- Batch: put every action you can already do confidently into one reply. For deterministic keyboard-only flows after launching an app (e.g. launch calc -> type "47*16" -> press enter), you MAY batch them in one turn and set "done": true immediately. Only end the batch early with "done": false when you must visually read a result or click a new UI element on the next screen.
- Do NOT waste a turn calling "focus" on a window that is ALREADY the Foreground window; when switching to another visible window (like Notepad), combine focus + editing actions in the same batch.
- Use click_element whenever the target is in the element list; ids are valid only for this turn.
- In a calculator, NEVER click digit buttons by x/y coordinates: focus the calculator (or right after launch calc), press ["esc"] to clear if needed, use "type" with the expression (e.g. "268+157"), and press ["enter"]. If there are MULTIPLE calculations to do, batch ALL of them in ONE turn (each separated by ["esc"], type, ["enter"]) — Windows Calculator keeps every result in its right-side History panel so you can read all results together on the next turn!
- Do NOT add redundant "wait" actions after launch/snap/focus/enter (they already wait internally).
- In Notepad or plain text editors, NEVER guess pixel y-coordinates to click between tight text lines (it easily misses by one line). Instead, click inside the editor once (or focus it), press ["ctrl","home"] to go to line 1, then use ["down"] and ["end"] to move reliably to the end of any specific line before typing. You can combine focus + all line edits + ["ctrl","s"] + "done": true in ONE final turn.
- When you do need to copy a result from one app to another, read the actual result shown on the screen before copying it.
- If the task is impossible or unclear, set "done": true and say why."""


def parse_plan(text: str) -> dict:
    t = re.sub(r"```(?:json)?", "", text).strip()
    # Repair occasional missing opening quote on JSON keys, e.g. `, y": 89` -> `, "y": 89`
    t = re.sub(r'([,{]\s*)([A-Za-z_][A-Za-z0-9_]*)":', r'\1"\2":', t)
    start = t.find("{")
    if start < 0:
        raise ValueError(f"no JSON in reply: {text[:120]!r}")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            esc = (ch == "\\") and not esc
            if ch == '"' and not esc:
                in_str = False
            elif ch != "\\":
                esc = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                obj = json.loads(t[start:i + 1])
                obj.setdefault("actions", [])
                obj.setdefault("done", False)
                obj.setdefault("say", "")
                return obj
    raise ValueError(f"unterminated JSON in reply: {text[:160]!r}")


@dataclass
class Warm:
    obs: observe.Observation
    ack: str
    effort: str
    ms: int


class Agent:
    def __init__(self, cfg: Config, engine: Engine, target_fn=lambda: None, exclude_fn=lambda: set(), log=None):
        log = log or (lambda s, kind="": print(s, flush=True))
        self.cfg, self.engine, self.log = cfg, engine, log
        self.target_fn, self.exclude_fn = target_fn, exclude_fn
        self.stop = threading.Event()
        self.busy = threading.Event()
        self.quit = threading.Event()
        self.exec = Executor(self.stop)
        self.warm: Warm | None = None
        self._last_warm_t = 0.0

    # ------------------------------------------------------------------ pre-warming ("话还没说完, 画面先到了")
    def observe_now(self) -> observe.Observation:
        return observe.capture(self.target_fn(), self.cfg, self.exclude_fn())

    def prewarm(self, obs: observe.Observation) -> Warm:
        r = self.engine.chat([{"role": "system", "content": SYSTEM}, obs.message()], max_tokens=1, effort=self.cfg.effort)
        w = Warm(obs, r["content"] or "OK", self.cfg.effort, r["total_ms"])
        self.warm = w
        self._last_warm_t = time.perf_counter()
        return w

    def start_prewarm_loop(self):
        threading.Thread(target=self._prewarm_loop, daemon=True, name="prewarm").start()

    def _prewarm_loop(self):
        last = None
        while not self.quit.is_set():
            time.sleep(0.25)
            if self.busy.is_set() or not self.cfg.prewarm:
                continue
            try:
                th = observe.thumb()
                fresh = self.warm and self.warm.effort == self.cfg.effort and observe.diff(th, self.warm.obs.thumb) < 1.5
                stable = last is not None and observe.diff(th, last) < 1.0
                last = th
                if fresh or not stable or time.perf_counter() - self._last_warm_t < self.cfg.prewarm_min_interval_s:
                    continue
                obs = self.observe_now()
                if self.busy.is_set():
                    continue
                w = self.prewarm(obs)
                self.log(f"[prewarm] {len(obs.elements)} UIA elements, window \"{obs.target_title}\" - {w.ms} ms", kind="prewarm")
            except Exception as e:  # noqa: BLE001
                self.log(f"[prewarm] {e}", kind="prewarm")
                time.sleep(2)

    def _take_warm(self):
        w = self.warm
        if w and w.effort == self.cfg.effort and observe.diff(observe.thumb(), w.obs.thumb) < 1.5:
            return w.obs, w.ack, True
        return self.observe_now(), "OK", False

    # ------------------------------------------------------------------ the loop
    def run_task(self, task: str) -> list:
        self.stop.clear()
        self.busy.set()
        history, report = [], []
        try:
            for step in range(1, self.cfg.max_steps + 1):
                if step == 1:
                    obs, ack, warm_hit = self._take_warm()
                else:
                    observe.wait_stable()
                    obs, ack, warm_hit = self.observe_now(), "OK", False
                ask = f"Task: {task}\n"
                if history:
                    ask += "Done so far:\n" + "\n".join(history[-8:]) + "\n"
                ask += "Reply with the JSON for the next batch."
                msgs = [{"role": "system", "content": SYSTEM}, obs.message(),
                        {"role": "assistant", "content": ack}, {"role": "user", "content": ask}]
                r = self.engine.chat(msgs, max_tokens=self.cfg.max_tokens(), effort=self.cfg.effort)
                try:
                    plan = parse_plan(r["content"])
                except ValueError as e:
                    self.log(f"[step {step}] unparsable reply: {e}", kind="error")
                    history.append(f"step {step}: (your reply was not valid JSON; reply with JSON only)")
                    continue
                acts = plan["actions"] if isinstance(plan["actions"], list) else []
                info = {"step": step, "warm_hit": warm_hit, "cached": r["cached_tokens"], "prompt": r["prompt_tokens"],
                        "ttft_ms": r["ttft_ms"], "total_ms": r["total_ms"], "capture_ms": obs.capture_ms,
                        "uia_ms": obs.uia_ms, "say": plan["say"], "actions": acts, "done": bool(plan["done"])}
                report.append(info)
                self.log(f"[step {step}] {'预热命中' if warm_hit else '冷启动'} cached {r['cached_tokens']}/{r['prompt_tokens']} tok, "
                         f"首字 {r['ttft_ms']} ms, 全部 {r['total_ms']} ms -> {len(acts)} 个动作: {plan['say']}", kind="step")
                if self.cfg.dry_run:
                    for a in acts:
                        self.log(f"  (dry-run) {json.dumps(a, ensure_ascii=False)}", kind="action")
                    break
                n = self.exec.run(acts, obs, log=lambda s: self.log(s, kind="action")) if acts else 0
                history.append(f"step {step}: {plan['say']} | executed {n}/{len(acts)}: "
                               + json.dumps(acts, ensure_ascii=False)[:400])
                if plan["done"] or not acts:
                    break
        except Stopped:
            self.log("[stopped]", kind="error")
        finally:
            self.warm = None
            self.busy.clear()
        return report
