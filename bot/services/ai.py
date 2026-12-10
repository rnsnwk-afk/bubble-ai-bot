"""Talking to Claude (Anthropic Python SDK, async streaming) — or a demo stand-in with the same interface.

Request shape (see the claude-api skill):
* model claude-opus-5-5, adaptive thinking (Opus 5.5 default, so `thinking` is omitted), effort low for chat,
  high when the user turns on «думать глубже»;
* the system prompt is stable per mode and cached (top-level cache_control);
* server-side refusal fallback on by default (beta server-side-fallback-2026-07-01, fallbacks="default");
* optional web search server tool (web_search_20260209); a `pause_turn` is resumed by re-sending.
History keeps only the text of past turns: no thinking blocks are replayed.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

SYSTEM = (
    "Ты Bubble AI, ассистент в Telegram. Отвечай на языке пользователя (по умолчанию по-русски). "
    "Пиши для чата: по делу, без воды и без вступлений вроде «Отличный вопрос». Используй Markdown: "
    "**жирный** для главного, списки, блоки кода с указанием языка. Если не уверен или чего-то не знаешь, "
    "скажи об этом прямо, а не выдумывай. Если пользователь прислал картинку или файл, опирайся на их содержимое."
)
MODES: dict[str, dict[str, str]] = {
    "assistant": {"title": "Ассистент", "icon": "🤖", "about": "отвечает на любые вопросы",
                  "prompt": "Режим: универсальный ассистент."},
    "coder": {"title": "Программист", "icon": "⚡", "about": "код, ошибки, ревью, архитектура",
              "prompt": "Режим: опытный разработчик. Давай рабочий код целиком, объясняй коротко, "
                        "указывай на ошибки и крайние случаи."},
    "translator": {"title": "Переводчик", "icon": "💬", "about": "русский ⇄ английский и другие языки",
                   "prompt": "Режим: переводчик. Переводи присланный текст: с русского на английский, с любого "
                             "другого языка на русский, если не сказано иное. Отвечай только переводом, "
                             "сохраняя тон и форматирование."},
    "editor": {"title": "Редактор", "icon": "✏️", "about": "исправит и улучшит текст",
               "prompt": "Режим: редактор. Исправь ошибки и сделай текст ясным и живым, сохранив смысл и голос "
                         "автора. Сначала дай исправленный текст, затем коротко главные правки."},
    "teacher": {"title": "Учитель", "icon": "📚", "about": "объяснит сложное простыми словами",
                "prompt": "Режим: терпеливый учитель. Объясняй простыми словами и на примерах, шаг за шагом, "
                          "в конце предложи вопрос для самопроверки."},
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}
MAX_PAUSES = 3


@dataclass
class AiReply:
    text: str
    refused: bool = False
    truncated: bool = False
    searches: int = 0
    model: str | None = None


def build_request(model: str, mode: str, history: list[dict], user_content: Any, web: bool, deep: bool) -> dict:
    kwargs: dict[str, Any] = {
        "model": model,
        "max_tokens": 32000,
        "system": [{"type": "text", "text": f"{SYSTEM}\n\n{MODES.get(mode, MODES['assistant'])['prompt']}"}],
        "messages": [*history, {"role": "user", "content": user_content}],
        "cache_control": {"type": "ephemeral"},
        "output_config": {"effort": "high" if deep else "low"},
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",
    }
    if web:
        kwargs["tools"] = [dict(WEB_SEARCH)]
    return kwargs


OnText = Callable[[str], Awaitable[None]]


class ClaudeAI:
    name = "claude"
    supports_deep = True

    def build(self, model: str, mode: str, history: list[dict], content: Any, web: bool, deep: bool,
              native_files: bool = True, alt_models: tuple[str, ...] = ()) -> dict:
        return build_request(self.model, mode, history, content, web, deep)

    def __init__(self, model: str) -> None:
        import anthropic                                  # imported lazily: demo mode needs no SDK
        self.anthropic = anthropic
        self.model = model
        self.client = anthropic.AsyncAnthropic()

    async def reply(self, kwargs: dict, on_text: OnText) -> AiReply:
        messages = list(kwargs["messages"])
        text, searches = "", 0
        for _ in range(MAX_PAUSES + 1):
            async with self.client.beta.messages.stream(**{**kwargs, "messages": messages}) as stream:
                async for event in stream:
                    if event.type == "text":
                        text += event.text
                        await on_text(event.text)
                msg = await stream.get_final_message()
            searches += sum(1 for b in msg.content if b.type == "server_tool_use")
            if msg.stop_reason == "pause_turn":           # a long server-tool turn: continue it
                messages.append({"role": "assistant", "content": msg.content})
                continue
            return AiReply(text, refused=msg.stop_reason == "refusal", truncated=msg.stop_reason == "max_tokens",
                           searches=searches, model=msg.model)
        return AiReply(text, searches=searches, truncated=True, model=self.model)

    def classify_error(self, e: Exception) -> str | None:
        a = self.anthropic
        if isinstance(e, a.RateLimitError):
            return "busy"
        if isinstance(e, a.APIStatusError) and e.status_code >= 500:
            return "busy"
        if isinstance(e, a.APIConnectionError):
            return "network"
        if isinstance(e, a.BadRequestError):
            return "bad_request"
        if isinstance(e, (a.AuthenticationError, a.PermissionDeniedError)):
            return "auth"
        return None

    async def close(self) -> None:
        await self.client.close()


class DemoAI:
    """No API key: streams a canned answer so the whole bot can be shown."""
    name = "demo"
    supports_deep = True
    DELAY = 0.025

    def build(self, model: str, mode: str, history: list[dict], content: Any, web: bool, deep: bool,
              native_files: bool = True, alt_models: tuple[str, ...] = ()) -> dict:
        return build_request(model, mode, history, content, web, deep)

    def __init__(self, model: str) -> None:
        self.model = model

    @staticmethod
    def _question(kwargs: dict) -> str:
        content = kwargs["messages"][-1]["content"]
        if isinstance(content, str):
            return content
        parts = [b.get("text", "") for b in content if b.get("type") == "text"]
        kinds = [b["type"] for b in content if b.get("type") in ("image", "document")]
        return " ".join(parts) + (f" [{', '.join(kinds)}]" if kinds else "")

    def _answer(self, kwargs: dict) -> str:
        q = self._question(kwargs)[:200]
        mode = next((k for k, v in MODES.items() if v["prompt"] in kwargs["system"][0]["text"]), "assistant")
        effort = kwargs["output_config"]["effort"]
        lines = [f"**Демо-режим**: ключ нейросети ещё не подключён, поэтому это пример ответа.",
                 "",
                 f"Ты спросил: _{q}_",
                 "",
                 f"• Модель: **{kwargs['model']}**",
                 f"• Режим: **{MODES[mode]['title']}**",
                 f"• Глубина размышлений: **{'высокая' if effort == 'high' else 'обычная'}**",
                 f"• Веб-поиск: **{'включён' if kwargs.get('tools') else 'выключен'}**",
                 f"• В контексте сообщений: **{len(kwargs['messages']) - 1}**"]
        if mode == "coder":
            lines += ["", "Пример блока кода:", "```python", "def hello(name: str) -> str:",
                      '    return f"Привет, {name}!"', "```"]
        lines += ["", "Добавь `OPENROUTER_API_KEY` (или `ANTHROPIC_API_KEY`) в `.env`, и здесь будет настоящий ответ."]
        return "\n".join(lines)

    async def reply(self, kwargs: dict, on_text: OnText) -> AiReply:
        text = self._answer(kwargs)
        out = ""
        for i, word in enumerate(text.split(" ")):
            chunk = word if i == 0 else " " + word
            out += chunk
            await on_text(chunk)
            await asyncio.sleep(self.DELAY)
        return AiReply(out, searches=1 if kwargs.get("tools") else 0, model="demo")

    def classify_error(self, e: Exception) -> str | None:
        return None

    async def close(self) -> None:
        pass


# ---- OpenRouter ------------------------------------------------------------------------------------
# POST https://openrouter.ai/api/v1/chat/completions, Authorization: Bearer <key>, OpenAI-style messages.
# stream=true → SSE: "data: {json}" lines, ": OPENROUTER PROCESSING" keep-alive comments, "data: [DONE]" at the
# end; text in choices[0].delta.content; a mid-stream failure is a chunk with a top-level "error" and
# finish_reason "error" (HTTP 200). Web search: plugins [{"id": "web"}]. PDFs: {"type": "file", "file":
# {"filename", "file_data": "data:application/pdf;base64,..."}}; models without native file input get the free
# "cloudflare-ai" parser instead of the paid default OCR.
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status = status


def to_openai(content: Any) -> Any:
    """Our (Anthropic-style) content blocks → OpenAI/OpenRouter content parts."""
    if isinstance(content, str):
        return content
    parts = []
    for b in content:
        if b["type"] == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif b["type"] == "image":
            src = b["source"]
            parts.append({"type": "image_url", "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
        elif b["type"] == "document":
            parts.append({"type": "file", "file": {"filename": b.get("title") or "document.pdf",
                                                   "file_data": f"data:application/pdf;base64,{b['source']['data']}"}})
    return parts


class OpenRouterAI:
    name = "openrouter"
    supports_deep = False

    def __init__(self, key: str, title: str = "Bubble AI") -> None:
        if not key:
            raise ValueError("OPENROUTER_API_KEY не задан")
        self.key, self.title = key, title
        self._session = None

    def build(self, model: str, mode: str, history: list[dict], content: Any, web: bool, deep: bool,
              native_files: bool = True, alt_models: tuple[str, ...] = ()) -> dict:
        system = f"{SYSTEM}\n\n{MODES.get(mode, MODES['assistant'])['prompt']}"
        body: dict[str, Any] = {
            "model": model, "stream": True, "max_tokens": 8000,
            "messages": [{"role": "system", "content": system}, *history, {"role": "user", "content": to_openai(content)}],
        }
        plugins = []
        if web:
            plugins.append({"id": "web", "max_results": 5})
        has_pdf = isinstance(content, list) and any(b["type"] == "document" for b in content)
        if has_pdf and not native_files:
            plugins.append({"id": "file-parser", "pdf": {"engine": "cloudflare-ai"}})
        if plugins:
            body["plugins"] = plugins
        if alt_models:                   # OpenRouter tries these in order if the first model is down/rate-limited
            body["models"] = [model, *[m for m in alt_models if m != model]][:3]
        return body

    def _http(self):
        import aiohttp
        if not self._session or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300, sock_read=120), headers={
                "Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                "X-Title": self.title, "HTTP-Referer": "https://t.me"})
        return self._session

    async def reply(self, body: dict, on_text: OnText) -> AiReply:
        import json as _json
        text, finish, served = "", None, body["model"]
        async with self._http().post(OPENROUTER_URL, json=body) as r:
            if r.status != 200:
                try:
                    err = (await r.json(content_type=None))["error"]
                    raise OpenRouterError(int(err.get("code") or r.status), str(err.get("message", "")))
                except (ValueError, KeyError, TypeError):
                    raise OpenRouterError(r.status, await r.text()) from None
            buf = b""
            async for raw in r.content.iter_any():
                buf += raw
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line or line.startswith(b":"):            # blank separator / keep-alive comment
                        continue
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        return self._done(text, finish, served)
                    chunk = _json.loads(data)
                    if chunk.get("error"):
                        e = chunk["error"]
                        raise OpenRouterError(int(e.get("code") or 500), str(e.get("message", "")))
                    served = chunk.get("model") or served
                    for ch in chunk.get("choices") or []:
                        delta = (ch.get("delta") or {}).get("content")
                        if delta:
                            text += delta
                            await on_text(delta)
                        finish = ch.get("finish_reason") or finish
        return self._done(text, finish, served)

    @staticmethod
    def _done(text: str, finish: str | None, model: str) -> AiReply:
        return AiReply(text, refused=finish == "content_filter", truncated=finish == "length", model=model)

    def classify_error(self, e: Exception) -> str | None:
        if isinstance(e, OpenRouterError):
            if e.status == 402:
                return "credits"
            if e.status in (408, 429, 500, 502, 503, 504):
                return "busy"
            if e.status in (401, 403):
                return "auth"
            if e.status == 400:
                return "bad_request"
        if type(e).__module__.startswith("aiohttp") or isinstance(e, TimeoutError):
            return "network"
        return None

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()


def build_ai(cfg) -> ClaudeAI | DemoAI | OpenRouterAI:
    if cfg.ai_mode == "openrouter":
        return OpenRouterAI(cfg.openrouter_key, cfg.brand)
    return ClaudeAI(cfg.model) if cfg.ai_mode == "claude" else DemoAI(cfg.model)
