import json
import os
from dataclasses import dataclass, asdict

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")

@dataclass
class AppConfig:
    app_mode: str = "chaoxing"      # "chaoxing" or "ulearning"
    cdp_port: int = 9222
    browser_type: str = "edge"
    video_speed: float = 1.0       # Playback speed: 1.0 - 16.0
    video_mute: bool = True
    auto_next_chapter: bool = True
    auto_submit_test: bool = True  # True: submit automatically; False: only fill, wait for user review
    answer_delay: float = 2.0      # Delay in seconds between answers to simulate human action
    deepseek_mode: str = "web"     # "web" (default) or "api"
    deepseek_api_key: str = ""
    deepseek_api_url: str = "https://api.deepseek.com"
    custom_browser_path: str = ""

    def save(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(asdict(self), f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving config: {e}")

    @classmethod
    def load(cls) -> "AppConfig":
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    config = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
                    config.browser_type = "edge"
                    return config
            except Exception as e:
                print(f"Error loading config: {e}")
        return cls()
