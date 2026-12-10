from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

DEFAULT_PLANS = [
    {"id": "w1", "title": "Неделя", "days": 7, "stars": 49},
    {"id": "m1", "title": "Месяц", "days": 30, "stars": 149},
    {"id": "y1", "title": "Год", "days": 365, "stars": 1190, "badge": "−33%"},
]


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str
    admin_ids: frozenset[int]
    brand: str
    support_username: str | None
    ai_mode: str = "demo"                  # demo | claude | openrouter
    openrouter_key: str = ""
    free_models: tuple[str, ...] = ()      # empty = pick automatically from the OpenRouter catalogue
    paid_models: tuple[str, ...] = ()
    model: str = "claude-opus-5-5"
    free_daily: int = 15
    premium_daily: int = 300
    history_messages: int = 30             # last N messages sent as context
    max_file_mb: int = 15
    plans: list[dict] = field(default_factory=list)
    demo_payments: bool = False

    def plan(self, pid: str) -> dict | None:
        return next((p for p in self.plans if p["id"] == pid), None)


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан (см. .env.example)")
    mode = os.getenv("AI_MODE", "").lower() or ("openrouter" if os.getenv("OPENROUTER_API_KEY")
                                                else "claude" if os.getenv("ANTHROPIC_API_KEY") else "demo")
    split = lambda v: tuple(x.strip() for x in os.getenv(v, "").split(",") if x.strip())   # noqa: E731
    return Config(
        bot_token=token,
        db_path=os.getenv("DB_PATH", "ai.db"),
        admin_ids=frozenset(int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x),
        brand=os.getenv("BRAND", "Bubble AI"),
        support_username=(os.getenv("SUPPORT_USERNAME") or "").lstrip("@") or None,
        ai_mode=mode,
        openrouter_key=os.getenv("OPENROUTER_API_KEY", ""),
        free_models=split("FREE_MODELS"),
        paid_models=split("PAID_MODELS"),
        model=os.getenv("CLAUDE_MODEL", "claude-opus-5-5"),
        free_daily=int(os.getenv("FREE_DAILY", "15")),
        premium_daily=int(os.getenv("PREMIUM_DAILY", "300")),
        history_messages=int(os.getenv("HISTORY_MESSAGES", "30")),
        max_file_mb=int(os.getenv("MAX_FILE_MB", "15")),
        plans=DEFAULT_PLANS,
        demo_payments=os.getenv("DEMO_PAYMENTS", "0") == "1",
    )
