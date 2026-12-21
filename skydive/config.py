from dataclasses import dataclass


@dataclass
class Config:
    base_url: str = "http://127.0.0.1:8090"
    model: str = "qwen4-35b-a3b-balanced"
    # "off" is the fast path the video ends up recommending; "low" helps drawing tasks but costs seconds.
    effort: str = "off"
    max_tokens_off: int = 600
    max_tokens_think: int = 1600
    # 1280x720 JPEG ~= 1070 prompt tokens with the Strata GPU reader (measured).
    frame_w: int = 1280
    frame_h: int = 720
    jpeg_quality: int = 80
    max_steps: int = 12
    uia_budget_s: float = 0.35
    uia_max_elements: int = 60
    prewarm: bool = True
    prewarm_min_interval_s: float = 1.0
    dry_run: bool = False
    own_title_prefix: str = "Skydive-Qwen4"

    def max_tokens(self) -> int:
        return self.max_tokens_off if self.effort == "off" else self.max_tokens_think
