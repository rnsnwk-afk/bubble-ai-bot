"""Model catalogue.

OpenRouter: GET https://openrouter.ai/api/v1/models → {"data": [{id, name, created, context_length,
pricing: {prompt, completion} (strings), architecture: {input_modalities: [...]}}]}. Free models end in ":free"
with zero prompt/completion price; "-1" marks dynamic routers (skipped). Picked automatically unless
FREE_MODELS / PAID_MODELS are set in .env. Refreshed every few hours; the last good list is kept on errors.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass

import aiohttp

log = logging.getLogger(__name__)
MODELS_URL = "https://openrouter.ai/api/v1/models"
REFRESH_SEC = 6 * 3600
MAX_FREE = 6
# free models only from well-known labs (the free tier also has many tiny/experimental ones), ≤ 2 per lab
FREE_VENDORS = ("google", "deepseek", "meta", "meta-llama", "nvidia", "qwen", "mistralai", "openai", "moonshotai",
                "z-ai", "microsoft")
PER_VENDOR = 2
# newest model of each family is offered in Premium; narrow or cut-down variants are skipped
PAID_FAMILIES = (("anthropic/claude-opus", ""), ("anthropic/claude-sonnet", ""), ("openai/gpt-", ""),
                 ("google/gemini-", ""), ("x-ai/grok", ""), ("deepseek/deepseek", ""))
SKIP_WORDS = {"cyber", "codex", "mini", "nano", "lite", "flash", "banana", "omni", "image", "audio", "realtime",
              "search", "multi", "agent", "exp", "preview", "vision"}


def _narrow(slug: str) -> bool:
    """Whole hyphen-separated words only: 'gemini' must not match 'mini'. A trailing 4-digit date is a snapshot."""
    words = slug.lower().split("-")
    return any(w in SKIP_WORDS for w in words) or bool(re.fullmatch(r"\d{4}", words[-1]))


@dataclass(frozen=True)
class ModelInfo:
    id: str
    name: str
    free: bool
    vision: bool = False
    files: bool = False


def _short(name: str) -> str:
    """'DeepSeek: DeepSeek V3 (free)' → 'DeepSeek V3'."""
    name = name.split(": ", 1)[-1]
    return name.replace(" (free)", "").strip()[:40]


def _info(m: dict) -> ModelInfo:
    mods = (m.get("architecture") or {}).get("input_modalities") or []
    free = m["id"].endswith(":free") and str(m["pricing"].get("prompt")) == "0" and str(m["pricing"].get("completion")) == "0"
    return ModelInfo(m["id"], _short(m.get("name") or m["id"]), free, "image" in mods, "file" in mods)


def pick(data: list[dict], free_ids: tuple[str, ...] = (), paid_ids: tuple[str, ...] = ()) -> tuple[list, list]:
    """Choose the free and paid lists from a /models payload."""
    by_id = {m["id"]: m for m in data}
    usable = [m for m in data if "text" in ((m.get("architecture") or {}).get("input_modalities") or ["text"])
              and str(m.get("pricing", {}).get("prompt")) != "-1" and not m["id"].startswith(("~", "openrouter/"))]
    if free_ids:
        free = [_info(by_id[i]) for i in free_ids if i in by_id]
    else:
        cands = sorted((m for m in usable if _info(m).free and (m.get("context_length") or 0) >= 16000),
                       key=lambda m: -(m.get("created") or 0))
        known = [m for m in cands if m["id"].split("/")[0] in FREE_VENDORS]
        free, count = [], {}
        for rnd in range(PER_VENDOR):                            # round 1: newest per lab, round 2: second per lab
            for vendor in FREE_VENDORS:
                for m in known:
                    v = m["id"].split("/")[0]
                    if v == vendor and count.get(v, 0) == rnd and all(f.id != m["id"] for f in free):
                        free.append(_info(m))
                        count[v] = rnd + 1
                        break
        free = free[:MAX_FREE]
    if paid_ids:
        paid = [_info(by_id[i]) for i in paid_ids if i in by_id]
    else:
        paid = []
        for prefix, must in PAID_FAMILIES:
            fam = [m for m in usable if m["id"].startswith(prefix) and must in m["id"] and ":" not in m["id"]
                   and not _info(m).free and not _narrow(m["id"].split("/", 1)[1])]
            if fam:
                paid.append(_info(max(fam, key=lambda m: m.get("created") or 0)))
    return free, paid


DEMO_FREE = [ModelInfo("deepseek/deepseek-chat:free", "DeepSeek V3", True),
             ModelInfo("google/gemma-3-27b-it:free", "Gemma 3 27B", True, vision=True),
             ModelInfo("meta-llama/llama-4-maverick:free", "Llama 4 Maverick", True, vision=True),
             ModelInfo("qwen/qwen3-235b-a22b:free", "Qwen3 235B", True)]
DEMO_PAID = [ModelInfo("anthropic/claude-opus-5.5", "Claude Opus 5.5", False, True, True),
             ModelInfo("openai/gpt-5.2", "GPT-5.2", False, True, True),
             ModelInfo("google/gemini-3-pro", "Gemini 3 Pro", False, True, True),
             ModelInfo("x-ai/grok-4", "Grok 4", False, True)]


class Catalog:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._at = 0.0
        if cfg.ai_mode == "claude":
            self.free, self.paid = [ModelInfo(cfg.model, "Claude Opus 5.5", True, True, True)], []
            self._at = float("inf")
        else:
            self.free, self.paid = list(DEMO_FREE), list(DEMO_PAID)
            if cfg.ai_mode != "openrouter":
                self._at = float("inf")                          # demo: fixed example list

    async def refresh(self, force: bool = False) -> None:
        if not force and time.time() - self._at < REFRESH_SEC:
            return
        import json as _json
        data = None
        for attempt in range(3):                                 # the list is several MB; flaky links cut it off
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90)) as s:
                    async with s.get(MODELS_URL) as r:
                        r.raise_for_status()
                        data = _json.loads(await r.read())["data"]
                break
            except Exception as e:
                log.warning("model catalogue attempt %d failed: %s", attempt + 1, e)
                await asyncio.sleep(2 * (attempt + 1))
        try:
            if data is None:
                raise RuntimeError("no data after 3 attempts")
            free, paid = pick(data, self.cfg.free_models, self.cfg.paid_models)
            if free or paid:
                self.free, self.paid = free, paid
            self._at = time.time()
            log.info("OpenRouter catalogue: %d free, %d paid", len(free), len(paid))
        except Exception as e:                                   # keep the last good list
            log.warning("model catalogue refresh failed: %s", e)
            self._at = time.time() - REFRESH_SEC + 600           # retry in 10 minutes

    @property
    def all(self) -> list[ModelInfo]:
        return [*self.free, *self.paid]

    def get(self, model_id: str | None) -> ModelInfo | None:
        return next((m for m in self.all if m.id == model_id), None)

    def for_user(self, model_id: str | None, premium: bool) -> ModelInfo:
        """The user's chosen model if still offered and allowed, else the first free one."""
        m = self.get(model_id)
        if m and (m.free or premium):
            return m
        return self.free[0] if self.free else self.paid[0]

    def vision_models(self, premium: bool) -> list[ModelInfo]:
        return [m for m in self.all if m.vision and (m.free or premium)]
