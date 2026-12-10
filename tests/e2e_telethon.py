"""Careful live e2e from ONE real account: /start, one real question to a free model, the model menu.

    API_ID=... API_HASH=... ADMIN_SESSION=... BOT_USERNAME=... python -m tests.e2e_telethon
"""
from __future__ import annotations

import asyncio
import os

from telethon import TelegramClient
from telethon.tl import types

BOT = os.environ["BOT_USERNAME"]
results: list[bool] = []


def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra)


async def main():
    c = TelegramClient(os.environ["ADMIN_SESSION"], int(os.environ["API_ID"]), os.environ["API_HASH"])
    await c.start()
    bot = await c.get_entity(BOT)
    s = await c.send_message(bot, "/start")
    m = None
    for _ in range(40):
        m = next((x for x in await c.get_messages(bot, limit=3) if x.id > s.id and not x.out), None)
        if m:
            break
        await asyncio.sleep(0.5)
    ce = sum(isinstance(x, types.MessageEntityCustomEmoji) for x in (m.entities or [])) if m else 0
    check("/start: баннер, приветствие, клавиатура", m and m.photo and m.reply_markup, f"премиум-эмодзи: {ce}")
    await asyncio.sleep(3)

    s = await c.send_message(bot, "Назови три самые высокие горы мира списком, коротко.")
    answer, edits = None, set()
    for _ in range(120):                                   # watch the live edits until the cursor disappears
        msgs = [x for x in await c.get_messages(bot, limit=3) if x.id > s.id and not x.out]
        if msgs:
            answer = msgs[-1]
            edits.add(answer.raw_text[:60])
            if answer.raw_text and "▌" not in answer.raw_text and "Думаю" not in answer.raw_text:
                break
        await asyncio.sleep(0.5)
    text = answer.raw_text if answer else ""
    check("ответ нейросети пришёл", text and ("Эверест" in text or "Everest" in text or "Джомолунгма" in text), text[:90].replace("\n", " "))
    check("ответ печатался по ходу (живые правки)", len(edits) > 1, f"{len(edits)} состояний")
    await asyncio.sleep(3)

    s = await c.send_message(bot, "/model")
    menu = None
    for _ in range(20):
        menu = next((x for x in await c.get_messages(bot, limit=3) if x.id > s.id and not x.out), None)
        if menu:
            break
        await asyncio.sleep(0.5)
    rows = len(menu.buttons or []) if menu else 0
    locked = sum(1 for row in (menu.buttons or []) for b in row if "Opus" in b.text or "GPT" in b.text) if menu else 0
    check("меню моделей: бесплатные + Premium", menu and rows >= 6 and "Бесплатные" in menu.raw_text, f"{rows} моделей")
    await c.disconnect()
    print(f"\n{sum(results)}/{len(results)} passed")


asyncio.run(main())
