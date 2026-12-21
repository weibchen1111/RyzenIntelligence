"""Layer 4: the inference engine (Strata, OpenAI-compatible, streaming)."""
import json
import threading
import time

import httpx

from .config import Config


class Engine:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        # trust_env=False: never route 127.0.0.1 through a system proxy.
        self.http = httpx.Client(base_url=cfg.base_url, trust_env=False,
                                 timeout=httpx.Timeout(300.0, connect=5.0))
        # One request at a time: a command that arrives during a pre-warm waits for it and then hits its cache.
        self.lock = threading.Lock()

    def healthy(self) -> bool:
        try:
            return self.http.get("/v1/models").status_code == 200
        except httpx.HTTPError:
            return False

    def chat(self, messages, max_tokens: int, effort: str | None = None, on_delta=None) -> dict:
        payload = {
            "model": self.cfg.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.0,
            "stream": True,
            "stream_options": {"include_usage": True},
            "reasoning_effort": effort or self.cfg.effort,
        }
        content, reasoning, usage = [], [], None
        with self.lock:
            t0 = time.perf_counter()
            t_first = t_content = None
            with self.http.stream("POST", "/v1/chat/completions", json=payload) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    body = line[5:].strip()
                    if body == "[DONE]":
                        break
                    obj = json.loads(body)
                    if obj.get("usage"):
                        usage = obj["usage"]
                    for ch in obj.get("choices") or []:
                        d = ch.get("delta") or {}
                        rc, c = d.get("reasoning_content") or "", d.get("content") or ""
                        now = time.perf_counter()
                        if (rc or c) and t_first is None:
                            t_first = now
                        if c and t_content is None:
                            t_content = now
                        if rc:
                            reasoning.append(rc)
                        if c:
                            content.append(c)
                            if on_delta:
                                on_delta(c)
            t_end = time.perf_counter()
        cached = ((usage or {}).get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        return {
            "content": "".join(content),
            "reasoning": "".join(reasoning),
            "ttft_ms": round(((t_first or t_end) - t0) * 1000),
            "first_content_ms": round(((t_content or t_end) - t0) * 1000),
            "total_ms": round((t_end - t0) * 1000),
            "prompt_tokens": (usage or {}).get("prompt_tokens", 0),
            "cached_tokens": cached or 0,
            "completion_tokens": (usage or {}).get("completion_tokens", 0),
        }
