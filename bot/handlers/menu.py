from __future__ import annotations

import hmac
from pathlib import Path

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, FSInputFile, LabeledPrice, Message, PreCheckoutQuery

from bot import keyboards as kb
from bot import texts
from bot.config import Config
from bot.db import MODES, Database
from bot.services.tg import tg_call

router = Router(name="menu")
router.message.filter(F.chat.type == "private")
BANNER = Path(__file__).resolve().parent.parent / "assets" / "welcome.png"
_banner: tuple[float, str] | None = None


async def _user(obj, db: Database):
    u = obj.from_user
    return await db.upsert_user(u.id, u.username, u.first_name)


@router.message(CommandStart())
async def start(message: Message, db: Database, cfg: Config, ai) -> None:
    await _user(message, db)
    text = texts.welcome(cfg, message.from_user.first_name or "друг", ai.name == "demo")
    global _banner
    if BANNER.exists():
        mtime = BANNER.stat().st_mtime
        cached = _banner[1] if _banner and _banner[0] == mtime else None
        try:
            sent = await message.answer_photo(cached or FSInputFile(BANNER), caption=text, reply_markup=kb.main())
            _banner = (mtime, sent.photo[-1].file_id)
            return
        except TelegramBadRequest:
            _banner = None
    await message.answer(text, reply_markup=kb.main())


@router.message(Command("help"))
async def help_(message: Message) -> None:
    await message.answer(texts.HELP, reply_markup=kb.main())


@router.message(Command("new"))
@router.message(F.text == texts.BTN_NEW)
async def new(message: Message, db: Database) -> None:
    await _user(message, db)
    await db.new_dialog(message.from_user.id)
    await message.answer(texts.NEW_DIALOG, reply_markup=kb.main())


@router.message(Command("mode"))
@router.message(F.text == texts.BTN_MODE)
async def mode(message: Message, db: Database) -> None:
    user = await _user(message, db)
    await message.answer(texts.modes_text(user["mode"]), reply_markup=kb.modes(user["mode"]))


@router.callback_query(F.data.startswith("mode:"))
async def set_mode(cb: CallbackQuery, db: Database) -> None:
    m = cb.data[5:]
    if m not in MODES:
        return await cb.answer()
    await _user(cb, db)
    await db.set_mode(cb.from_user.id, m)
    await cb.answer(f"Режим: {texts.MODES[m]['title']}")
    await tg_call(lambda: cb.message.edit_text(texts.modes_text(m), reply_markup=kb.modes(m)), "mode edit")
    await cb.message.answer(texts.mode_set(m))


@router.message(Command("model"))
@router.message(F.text == texts.BTN_MODEL)
async def model(message: Message, db: Database, catalog) -> None:
    user = await _user(message, db)
    await catalog.refresh()
    p = db.is_premium(user)
    cur = catalog.for_user(user["model"], p).id
    await message.answer(texts.models_text(catalog, cur, p), reply_markup=kb.model_list(catalog, p, cur))


@router.callback_query(F.data.startswith("model:"))
async def set_model(cb: CallbackQuery, db: Database, catalog) -> None:
    user = await _user(cb, db)
    try:
        m = catalog.all[int(cb.data[6:])]
    except (ValueError, IndexError):
        return await cb.answer("Список моделей обновился, открой его заново", show_alert=True)
    p = db.is_premium(user)
    if not m.free and not p:
        await cb.answer("Эта модель доступна в Premium", show_alert=True)
        return
    await db.set_model(cb.from_user.id, m.id)
    await cb.answer(m.name)
    await tg_call(lambda: cb.message.edit_text(texts.models_text(catalog, m.id, p), reply_markup=kb.model_list(catalog, p, m.id)),
                  "model edit")
    await cb.message.answer(texts.model_set(m))


@router.message(Command("settings"))
@router.message(F.text == texts.BTN_SETTINGS)
async def settings(message: Message, db: Database, ai) -> None:
    user = await _user(message, db)
    p = db.is_premium(user)
    await message.answer(texts.settings(user, p, ai.supports_deep), reply_markup=kb.settings(user, p, ai.supports_deep))


@router.callback_query(F.data.startswith("set:"))
async def toggle(cb: CallbackQuery, db: Database, ai) -> None:
    field = cb.data[4:]
    if field not in ("web_search", "deep") or (field == "deep" and not ai.supports_deep):
        return await cb.answer()
    user = await _user(cb, db)
    if not db.is_premium(user):
        await cb.answer("Доступно в Premium", show_alert=True)
        return
    await db.toggle(cb.from_user.id, field)
    user = await db.get_user(cb.from_user.id)
    await cb.answer("Сохранено")
    await tg_call(lambda: cb.message.edit_text(texts.settings(user, True, ai.supports_deep),
                                               reply_markup=kb.settings(user, True, ai.supports_deep)), "settings edit")


@router.message(Command("premium"))
@router.message(F.text == texts.BTN_PREMIUM)
async def premium(message: Message, db: Database, cfg: Config) -> None:
    user = await _user(message, db)
    await message.answer(texts.premium(cfg, user), reply_markup=kb.plans(cfg.plans, cfg.demo_payments))


@router.callback_query(F.data == "premium")
async def premium_cb(cb: CallbackQuery, db: Database, cfg: Config) -> None:
    user = await _user(cb, db)
    await cb.message.answer(texts.premium(cfg, user), reply_markup=kb.plans(cfg.plans, cfg.demo_payments))
    await cb.answer()


@router.callback_query(F.data.startswith("buy:"))
async def buy(cb: CallbackQuery, db: Database, cfg: Config) -> None:
    plan = cfg.plan(cb.data[4:])
    if not plan:
        return await cb.answer()
    await _user(cb, db)
    o = await db.create_order(cb.from_user.id, plan)
    await cb.message.answer_invoice(
        title=f"{cfg.brand} Premium · {plan['title']}"[:32],
        description=f"{cfg.premium_daily} запросов в день, веб-поиск и глубокие ответы на {plan['days']} дн.",
        payload=f"o:{o['id']}:{o['token']}", currency="XTR", provider_token="",
        prices=[LabeledPrice(label=plan["title"], amount=plan["stars"])])
    await cb.answer()


@router.callback_query(F.data == "demo_premium")
async def demo_premium(cb: CallbackQuery, db: Database, cfg: Config) -> None:
    if not cfg.demo_payments:
        return await cb.answer()
    await _user(cb, db)
    o = await db.create_order(cb.from_user.id, cfg.plans[0])
    await db.pay_and_apply(o["id"], f"demo-{o['id']}")
    user = await db.get_user(cb.from_user.id)
    await cb.answer("Premium включён (демо)")
    await cb.message.answer(texts.paid(o, user))


async def _order(db: Database, payload: str):
    try:
        _, oid, token = payload.split(":")
        o = await db.get_order(int(oid))
    except (ValueError, TypeError):
        return None
    return o if o and hmac.compare_digest(o["token"], token) else None


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery, db: Database) -> None:
    o = await _order(db, q.invoice_payload)
    err = None
    if not o or o["user_id"] != q.from_user.id:
        err = "Счёт не найден. Открой Premium заново."
    elif o["status"] != "pending":
        err = "Этот счёт уже оплачен."
    elif q.currency != "XTR" or q.total_amount != o["stars"]:
        err = "Сумма не совпадает. Открой Premium заново."
    await q.answer(ok=err is None, error_message=err)


@router.message(F.successful_payment)
async def paid(message: Message, db: Database, cfg: Config) -> None:
    p = message.successful_payment
    o = await _order(db, p.invoice_payload)
    if not o or o["user_id"] != message.from_user.id or p.total_amount != o["stars"] or p.currency != "XTR":
        for aid in cfg.admin_ids:
            await tg_call(lambda aid=aid: message.bot.send_message(
                aid, f"⚠️ Платёж без заказа от {message.from_user.id}: {p.total_amount} ⭐, "
                     f"charge {p.telegram_payment_charge_id}"), "alert")
        return
    if await db.pay_and_apply(o["id"], p.telegram_payment_charge_id):
        user = await db.get_user(message.from_user.id)
        await message.answer(texts.paid(o, user))
        for aid in cfg.admin_ids:
            await tg_call(lambda aid=aid: message.bot.send_message(
                aid, f"💰 Premium #{o['id']}: {message.from_user.id} · {o['plan_id']} · {o['stars']} ⭐"), "sale alert")


@router.message(Command("profile"))
async def profile(message: Message, db: Database, cfg: Config, catalog) -> None:
    user = await _user(message, db)
    p = db.is_premium(user)
    await message.answer(texts.profile(cfg, user, await db.used_today(user["user_id"]),
                                       await db.dialog_len(user["user_id"]), p, catalog.for_user(user["model"], p).name))


@router.message(Command("admin"))
async def admin(message: Message, db: Database, cfg: Config, ai) -> None:
    if message.from_user.id in cfg.admin_ids:
        await message.answer(texts.admin(await db.stats(), cfg, ai.name))


@router.message(Command("paysupport"))
async def paysupport(message: Message, cfg: Config) -> None:
    who = f"@{cfg.support_username}" if cfg.support_username else "администратору бота"
    await message.answer(f"По вопросам оплаты Premium и возвратов напиши {who} и укажи дату платежа.")
