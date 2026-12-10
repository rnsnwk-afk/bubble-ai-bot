from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

from bot.services.ai import MODES  # noqa: F401  (re-exported for handlers)
from bot.ui import LINE, e

BTN_NEW, BTN_MODE, BTN_SETTINGS, BTN_PREMIUM = "🆕 Новый диалог", "🎭 Режим", "⚙️ Настройки", "💎 Premium"
BTN_MODEL = "🧠 Модель"


def h(t: Any) -> str:
    return escape(str(t or ""), quote=False)


def welcome(cfg: Any, name: str, demo: bool) -> str:
    note = f"\n\n{e('🧪')} <i>Демо-режим: ключ Claude API не подключён, ответы примерные.</i>" if demo else ""
    return (f"{e('🤖')} <b>{h(cfg.brand)}</b>\n<i>ИИ-ассистент на Claude прямо в Telegram</i>\n{LINE}\n"
            f"Привет, <b>{h(name)}</b>! {e('👋')} Просто напиши вопрос: я помню контекст диалога.\n\n"
            f"{e('✨')} Отвечаю на вопросы, пишу и проверяю код, перевожу, редактирую тексты\n"
            f"{e('🎨')} Понимаю фото и скриншоты, читаю PDF и текстовые файлы\n"
            f"{e('🔍')} В Premium ищу свежую информацию в интернете и думаю глубже\n\n"
            f"Бесплатно: <b>{cfg.free_daily}</b> запросов в день. Новая тема: {BTN_NEW}{note}")


HELP = (f"{e('ℹ️')} <b>Как пользоваться</b>\n{LINE}\n"
        f"• Пиши как в обычном чате: я помню последние сообщения диалога\n"
        f"• {BTN_NEW} очищает контекст, когда меняешь тему\n"
        f"• {BTN_MODE}: программист, переводчик, редактор, учитель\n"
        f"• Пришли фото, скриншот, PDF или файл с кодом и задай вопрос в подписи\n"
        f"• Кнопка «Стоп» под ответом останавливает генерацию\n\n"
        f"Команды: /new /mode /settings /premium /profile")

THINKING = f"{e('⏳')} Думаю…"
BUSY_SELF = f"{e('⏳')} Я ещё отвечаю на прошлое сообщение. Дождись или нажми «Стоп»."
NEW_DIALOG = f"{e('🔄')} Новый диалог: прошлый контекст забыт. О чём поговорим?"
STOPPED = "\n\n<i>⏹ Остановлено</i>"
REFUSED = f"{e('⚠️')} Не могу помочь с этим запросом. Попробуй переформулировать."
TRUNCATED = "\n\n<i>…ответ слишком длинный и обрезан. Напиши «продолжай».</i>"
ERRORS = {
    "busy": f"{e('⏳')} Сервис сейчас перегружен. Попробуй через минуту, запрос не списан.",
    "network": f"{e('⚠️')} Не удалось связаться с сервисом. Попробуй ещё раз, запрос не списан.",
    "bad_request": f"{e('⚠️')} Запрос не принят: возможно, файл слишком большой или контекст переполнен. "
                   f"Начни {BTN_NEW} и попробуй снова.",
    "auth": f"{e('⚠️')} Ошибка доступа к ИИ. Администратор уже знает.",
    "credits": f"{e('⚠️')} Эта модель временно недоступна. Выбери другую в {BTN_MODEL} или попробуй позже, запрос не списан.",
    None: f"{e('⚠️')} Что-то пошло не так. Попробуй ещё раз, запрос не списан.",
}
UNSUPPORTED = f"{e('📎')} Пока понимаю текст, фото, PDF и текстовые файлы (код, txt, md, csv, json)."
TOO_BIG = f"{e('⚠️')} Файл слишком большой. Максимум {{mb}} МБ."


def limit_reached(cfg: Any, premium: bool) -> str:
    if premium:
        return f"{e('⏳')} На сегодня лимит Premium ({cfg.premium_daily} запросов) исчерпан. Завтра снова можно."
    return (f"{e('⏳')} <b>Бесплатные запросы на сегодня закончились</b> ({cfg.free_daily} в день).\n"
            f"Завтра лимит обновится, а с Premium их {cfg.premium_daily} в день, плюс веб-поиск и глубокие ответы.")


def modes_text(current: str) -> str:
    rows = "\n".join(f"{e(m['icon'])} <b>{m['title']}</b>: {m['about']}" for m in MODES.values())
    return f"{e('🎯')} <b>Режим ответа</b>\n{LINE}\n{rows}\n\nСейчас: <b>{MODES[current]['title']}</b>"


def models_text(catalog, current_id: str, premium: bool) -> str:
    free = "\n".join(f"• {h(m.name)}{' · видит фото' if m.vision else ''}" for m in catalog.free) or "—"
    paid = "\n".join(f"• {h(m.name)}{' · видит фото' if m.vision else ''}" for m in catalog.paid)
    cur = catalog.for_user(current_id, premium)
    tail = "" if premium or not catalog.paid else f"\n\n{e('🔒')} Модели из Premium открываются после покупки {BTN_PREMIUM}."
    return (f"{e('🧠')} <b>Модель</b>\n{LINE}\n<b>Бесплатные</b>\n{free}"
            + (f"\n\n<b>Premium</b>\n{paid}" if paid else "") + f"\n\nСейчас: <b>{h(cur.name)}</b>{tail}")


def served_by(name: str) -> str:
    return f"\n\n<i>Выбранная модель перегружена, ответила {h(name)}</i>"


def model_set(m) -> str:
    return f"{e('✅')} Модель «{h(m.name)}». Пиши, я готов."


def no_vision(model, vision_models) -> str:
    names = ", ".join(h(m.name) for m in vision_models[:4]) or "в Premium"
    return f"{e('🎨')} «{h(model.name)}» не видит изображения. Выбери модель, которая видит: {names}."


def mode_set(mode: str) -> str:
    return f"{e('✅')} Режим «{MODES[mode]['title']}». Пиши, я готов."


def settings(user, premium: bool, deep_ok: bool = True) -> str:
    lock = "" if premium else f"\n\n{e('🔒')} Веб-поиск{' и глубокие ответы доступны' if deep_ok else ' доступен'} в Premium."
    deep = (f"\n{e('✨')} Думать глубже: <b>{'вкл' if user['deep'] and premium else 'выкл'}</b>: дольше, но точнее на сложных задачах"
            if deep_ok else "")
    return (f"{e('⚙️')} <b>Настройки</b>\n{LINE}\n"
            f"{e('🔍')} Веб-поиск: <b>{'вкл' if user['web_search'] and premium else 'выкл'}</b>: ищу свежие данные в интернете"
            f"{deep}{lock}")


def premium(cfg: Any, user) -> str:
    until = (f"{e('💎')} Premium активен до <b>{datetime.fromtimestamp(user['premium_until']):%d.%m.%Y}</b>. "
             f"Продление добавит дни.\n\n" if user["premium_until"] and user["premium_until"] > datetime.now().timestamp() else "")
    return (f"{e('💎')} <b>Premium</b>\n{LINE}\n{until}"
            f"{e('⚡')} <b>{cfg.premium_daily}</b> запросов в день вместо {cfg.free_daily}\n"
            f"{e('🧠')} Топовые платные модели: Claude, GPT, Gemini Pro, Grok\n"
            f"{e('🔍')} Веб-поиск: свежие новости, курсы, документация\n"
            f"{e('✨')} Режим «думать глубже» для сложных задач\n\nВыбери срок:")


def profile(cfg: Any, user, used: int, dialog_len: int, premium_: bool, model_name: str = "") -> str:
    limit = cfg.premium_daily if premium_ else cfg.free_daily
    plan = (f"Premium до {datetime.fromtimestamp(user['premium_until']):%d.%m.%Y}" if premium_ else "Бесплатный")
    return (f"{e('👤')} <b>Профиль</b>\n{LINE}\n"
            f"Тариф: <b>{plan}</b>\n"
            f"Запросов сегодня: <b>{used}</b> из {limit}\n"
            f"Режим: <b>{MODES[user['mode']]['title']}</b>\n"
            f"Модель: <b>{h(model_name)}</b>\n"
            f"Сообщений в текущем диалоге: <b>{dialog_len}</b>")


def paid(o, user) -> str:
    return (f"{e('🎉')} <b>Premium включён!</b>\n{LINE}\n"
            f"До <b>{datetime.fromtimestamp(user['premium_until']):%d.%m.%Y}</b> · {o['stars']} ⭐\n"
            f"Веб-поиск и «думать глубже» можно включить в {BTN_SETTINGS}.")


def admin(st: dict, cfg: Any, mode: str) -> str:
    return (f"{e('⚙️')} <b>{h(cfg.brand)} · админ</b>\n{LINE}\n"
            f"ИИ: <b>{'Claude · ' + cfg.model if mode == 'claude' else '🧪 демо'}</b>\n"
            f"{e('👥')} Пользователей: <b>{st['users']}</b> · Premium: <b>{st['premium']}</b>\n"
            f"{e('📈')} Запросов сегодня: <b>{st['today']}</b>\n"
            f"{e('💰')} За 30 дней: <b>{st['stars30']}</b> ⭐")
