"""Chat: text, photos and files go to the model; the answer streams into one message that is edited live."""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import time
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot import texts
from bot.config import Config
from bot.db import Database
from bot.services.ai import AiReply
from bot.services.md import LIMIT, split, to_html

log = logging.getLogger(__name__)
router = Router(name="chat")
router.message.filter(F.chat.type == "private")
EDIT_EVERY = 1.2                     # seconds between live edits (Telegram flood limits)
TEXT_EXT = {".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".html", ".css", ".xml", ".yaml", ".yml", ".sql",
            ".java", ".kt", ".go", ".rs", ".c", ".cpp", ".h", ".cs", ".php", ".rb", ".sh", ".log", ".ini", ".toml"}
MAX_TEXT_FILE = 400_000
_running: dict[int, asyncio.Task] = {}


class Unsupported(Exception):
    pass


class TooBig(Exception):
    pass


async def _download(bot: Bot, file_id: str, size: int | None, max_mb: int) -> bytes:
    if size and size > max_mb * 1024 * 1024:
        raise TooBig
    buf = io.BytesIO()
    await bot.download(file_id, destination=buf)
    return buf.getvalue()


async def build_content(message: Message, bot: Bot, cfg: Config) -> tuple[object, object]:
    """(content for the API, short version stored in history). Images/files are not kept in history."""
    text = (message.text or message.caption or "").strip()
    if message.photo:
        p = message.photo[-1]
        data = await _download(bot, p.file_id, p.file_size, cfg.max_file_mb)
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                 "data": base64.standard_b64encode(data).decode()}},
                   {"type": "text", "text": text or "Что на изображении?"}]
        return content, f"[фото] {text}".strip()
    if message.document:
        d = message.document
        name = d.file_name or "file"
        ext = Path(name).suffix.lower()
        if d.mime_type == "application/pdf" or ext == ".pdf":
            data = await _download(bot, d.file_id, d.file_size, cfg.max_file_mb)
            content = [{"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                        "data": base64.standard_b64encode(data).decode()},
                        "title": name[:200]},
                       {"type": "text", "text": text or "Кратко перескажи этот документ."}]
            return content, f"[PDF: {name}] {text}".strip()
        if (d.mime_type or "").startswith("text/") or ext in TEXT_EXT:
            if (d.file_size or 0) > MAX_TEXT_FILE:
                raise TooBig
            raw = await _download(bot, d.file_id, d.file_size, cfg.max_file_mb)
            body = raw.decode("utf-8", errors="replace")
            content = f"Файл «{name}»:\n```\n{body}\n```\n\n{text or 'Разбери этот файл.'}"
            return content, f"[файл: {name}] {text}".strip()
        raise Unsupported
    if not text:
        raise Unsupported
    return text, text


class LiveMessage:
    """Edits one Telegram message as text streams in, at most once per EDIT_EVERY seconds."""

    def __init__(self, msg: Message) -> None:
        self.msg, self.text, self._last, self._pending = msg, "", 0.0, False

    async def push(self, delta: str) -> None:
        self.text += delta
        if time.monotonic() - self._last >= EDIT_EVERY:
            await self._edit()
        else:
            self._pending = True

    async def _edit(self) -> None:
        self._last = time.monotonic()
        self._pending = False
        shown = self.text if len(self.text) <= LIMIT else "…" + self.text[-(LIMIT - 1):]
        try:
            await self.msg.edit_text(shown + " ▌", parse_mode=None, reply_markup=kb.stop())
        except TelegramRetryAfter as e:
            self._last = time.monotonic() + e.retry_after       # back off, keep streaming
        except TelegramBadRequest:
            pass                                                 # "message is not modified" etc.

    async def finish(self, tail_html: str = "") -> None:
        """Final render: Markdown → HTML, split into several messages if long."""
        chunks = split(self.text) if self.text.strip() else []
        if not chunks:
            await _safe_edit(self.msg, tail_html.strip() or "…")
            return
        for i, chunk in enumerate(chunks):
            html = to_html(chunk) + (tail_html if i == len(chunks) - 1 else "")
            if i == 0:
                await _safe_edit(self.msg, html, chunk)
            else:
                try:
                    await self.msg.answer(html)
                except TelegramBadRequest:
                    await self.msg.answer(chunk, parse_mode=None)


async def _safe_edit(msg: Message, html: str, plain: str | None = None) -> None:
    try:
        await msg.edit_text(html, reply_markup=None)
    except TelegramBadRequest as e:
        if "not modified" in str(e):
            return
        await msg.edit_text(plain or html, parse_mode=None, reply_markup=None)   # HTML rejected: plain text


@router.message(F.text & ~F.text.startswith("/") | F.photo | F.document)
async def chat(message: Message, bot: Bot, db: Database, cfg: Config, ai, catalog) -> None:
    uid = message.from_user.id
    user = await db.upsert_user(uid, message.from_user.username, message.from_user.first_name)
    if uid in _running and not _running[uid].done():
        await message.answer(texts.BUSY_SELF)
        return
    premium = db.is_premium(user)
    try:
        content, short = await build_content(message, bot, cfg)
    except Unsupported:
        await message.answer(texts.UNSUPPORTED)
        return
    except TooBig:
        await message.answer(texts.TOO_BIG.format(mb=cfg.max_file_mb))
        return
    model = catalog.for_user(user["model"], premium)
    has_image = isinstance(content, list) and any(b["type"] == "image" for b in content)
    if has_image and not model.vision:
        await message.answer(texts.no_vision(model, catalog.vision_models(premium)),
                             reply_markup=kb.model_list(catalog, premium, model.id, only_vision=True))
        return
    if not await db.take_request(uid, cfg.premium_daily if premium else cfg.free_daily):
        await message.answer(texts.limit_reached(cfg, premium), reply_markup=None if premium else kb.premium_cta())
        return

    await bot.send_chat_action(message.chat.id, "typing")
    placeholder = await message.answer(texts.THINKING, reply_markup=kb.stop())
    live = LiveMessage(placeholder)
    kwargs = ai.build(model.id, user["mode"], await db.history(uid, cfg.history_messages), content,
                      web=bool(user["web_search"] and premium), deep=bool(user["deep"] and premium and ai.supports_deep),
                      native_files=model.files,
                      alt_models=tuple(m.id for m in catalog.free if m.id != model.id) if model.free else ())
    task = asyncio.create_task(ai.reply(kwargs, live.push))
    _running[uid] = task
    try:
        reply: AiReply = await task
    except asyncio.CancelledError:
        if not task.cancelled():
            raise
        await live.finish(texts.STOPPED)
        if live.text.strip():
            await db.add_turn(uid, short, live.text + "\n\n[ответ остановлен пользователем]")
        return
    except Exception as e:                                   # API/network error: don't charge the request
        kind = ai.classify_error(e)
        log.warning("ai error (%s): %r", kind, e)
        await db.give_back(uid)
        if kind in ("auth", "credits"):
            for aid in cfg.admin_ids:
                await bot.send_message(aid, f"⚠️ Нейросеть ({ai.name}): {'закончились кредиты' if kind == 'credits' else 'ошибка доступа'}"
                                            f" — {str(e)[:200]}")
        await _safe_edit(placeholder, texts.ERRORS.get(kind, texts.ERRORS[None]))
        return
    finally:
        _running.pop(uid, None)

    if reply.refused and not reply.text.strip():
        await _safe_edit(placeholder, texts.REFUSED)
        return
    live.text = reply.text
    tail = texts.TRUNCATED if reply.truncated else ""
    if reply.model and ai.name == "openrouter" and reply.model.split(":")[0] != model.id.split(":")[0]:
        sub = catalog.get(reply.model) or catalog.get(reply.model + ":free")
        tail += texts.served_by(sub.name if sub else reply.model)
    await live.finish(tail)
    await db.add_turn(uid, short, reply.text)


@router.callback_query(F.data == "stop")
async def stop(cb: CallbackQuery) -> None:
    task = _running.get(cb.from_user.id)
    if task and not task.done():
        task.cancel()
        await cb.answer("Остановлено")
    else:
        await cb.answer()


@router.message(F.voice | F.video_note | F.video | F.sticker | F.audio)
async def unsupported(message: Message) -> None:
    await message.answer(texts.UNSUPPORTED)
