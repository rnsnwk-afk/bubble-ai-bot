from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup as Kb
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from bot import texts
from bot.services.ai import MODES
from bot.ui import DANGER, SUCCESS, btn, markup


def main() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=texts.BTN_NEW), KeyboardButton(text=texts.BTN_MODEL)],
                                         [KeyboardButton(text=texts.BTN_MODE), KeyboardButton(text=texts.BTN_SETTINGS)],
                                         [KeyboardButton(text=texts.BTN_PREMIUM)]],
                               resize_keyboard=True, input_field_placeholder="Спроси что угодно…")


def stop() -> Kb:
    return markup([btn("Стоп", "🛑", style=DANGER, callback_data="stop")])


def modes(current: str) -> Kb:
    rows = [[btn(f"{m['title']}{' ✓' if k == current else ''}", m["icon"], style=SUCCESS if k == current else None,
                 callback_data=f"mode:{k}")] for k, m in MODES.items()]
    return markup(*rows)


def model_list(catalog, premium: bool, current_id: str, only_vision: bool = False) -> Kb:
    """Buttons carry the model's index (ids can exceed Telegram's 64-byte callback limit)."""
    rows = []
    for i, m in enumerate(catalog.all):
        if only_vision and not m.vision:
            continue
        locked = not m.free and not premium
        mark = " ✓" if m.id == current_id else ""
        rows.append([btn(f"{m.name}{mark}", "🔒" if locked else ("✨" if m.free else "💎"),
                         style=SUCCESS if mark else None, callback_data=f"model:{i}")])
    return markup(*rows)


def settings(user, premium: bool, deep_ok: bool = True) -> Kb:
    on = lambda v: "вкл" if v and premium else "выкл"      # noqa: E731
    return markup([btn(f"Веб-поиск: {on(user['web_search'])}", "🔍", callback_data="set:web_search")],
                  *([[btn(f"Думать глубже: {on(user['deep'])}", "✨", callback_data="set:deep")]] if deep_ok else []),
                  *([] if premium else [[btn("Подключить Premium", "💎", style=SUCCESS, callback_data="premium")]]))


def plans(plans_: list[dict], demo: bool) -> Kb:
    rows = [[btn(f"{p['title']} · {p['stars']} ⭐" + (f"  {p['badge']}" if p.get("badge") else ""), "💎",
                 style=SUCCESS, callback_data=f"buy:{p['id']}")] for p in plans_]
    if demo:
        rows.append([btn("Включить на неделю (демо)", "🧪", callback_data="demo_premium")])
    return markup(*rows)


def premium_cta() -> Kb:
    return markup([btn("Подключить Premium", "💎", style=SUCCESS, callback_data="premium")])
