"""Offline tests for Bubble AI. Nothing here calls Telegram or the Claude API.

    python -m unittest -v tests.test_ai
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from dataclasses import replace
from types import SimpleNamespace

os.environ.setdefault("BOT_TOKEN", "123456:TEST")

from bot.config import load_config  # noqa: E402
from bot.db import Database  # noqa: E402
from bot.handlers import chat  # noqa: E402
from bot.services import ai as ai_mod  # noqa: E402
from bot.services.ai import ClaudeAI, DemoAI, build_request  # noqa: E402
from bot.services.md import split, to_html  # noqa: E402
from bot.services.models import Catalog, pick  # noqa: E402
from bot.services.ai import OpenRouterAI, OpenRouterError, to_openai  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestServer  # noqa: E402

U1 = 101


class MarkdownTest(unittest.TestCase):
    def test_inline_and_escape(self):
        html = to_html("**Жирный** и *курсив*, `a<b>`, [сайт](https://x.ru/?a=1&b=2)\n# Заголовок\n- пункт\n> цитата")
        self.assertIn("<b>Жирный</b>", html)
        self.assertIn("<i>курсив</i>", html)
        self.assertIn("<code>a&lt;b&gt;</code>", html)
        self.assertIn('<a href="https://x.ru/?a=1&amp;b=2">сайт</a>', html)
        self.assertIn("<b>Заголовок</b>", html)
        self.assertIn("• пункт", html)
        self.assertIn("<blockquote>цитата</blockquote>", html)

    def test_code_block_untouched(self):
        html = to_html("Код:\n```python\nx = a * b * c  # **не жирный** <tag>\n```\nконец")
        self.assertIn('<pre><code class="language-python">x = a * b * c  # **не жирный** &lt;tag&gt;</code></pre>', html)

    def test_unclosed_code_block_while_streaming(self):
        self.assertIn("<pre><code", to_html("```js\nlet a = 1"))

    def test_math_stars_are_not_italic(self):
        self.assertNotIn("<i>", to_html("2 * 3 * 4 = 24"))

    def test_split_keeps_code_blocks_valid(self):
        md = "Начало\n\n```python\n" + "\n".join(f"print({i})" for i in range(900)) + "\n```\n\nКонец"
        parts = split(md, limit=1000)
        self.assertGreater(len(parts), 3)
        for p in parts:
            self.assertLessEqual(len(p), 1000 + 20)
            self.assertEqual(p.count("```") % 2, 0, p[:50])          # every chunk has balanced fences
        self.assertTrue(parts[-1].endswith("Конец"))


class RequestTest(unittest.TestCase):
    def test_shape(self):
        hist = [{"role": "user", "content": "привет"}, {"role": "assistant", "content": "здравствуй"}]
        k = build_request("claude-opus-5-5", "coder", hist, "напиши код", web=False, deep=False)
        self.assertEqual(k["model"], "claude-opus-5-5")
        self.assertNotIn("thinking", k)                                  # adaptive by default on Opus 5.5
        self.assertEqual(k["output_config"], {"effort": "low"})
        self.assertEqual((k["betas"], k["fallbacks"]), (["server-side-fallback-2026-07-01"], "default"))
        self.assertEqual(k["cache_control"], {"type": "ephemeral"})
        self.assertIn("разработчик", k["system"][0]["text"])
        self.assertEqual(k["messages"][-1], {"role": "user", "content": "напиши код"})
        self.assertNotIn("tools", k)
        k2 = build_request("claude-opus-5-5", "assistant", [], "новости", web=True, deep=True)
        self.assertEqual(k2["output_config"]["effort"], "high")
        self.assertEqual(k2["tools"][0]["type"], "web_search_20260209")

    def test_system_prompt_is_stable_for_cache(self):
        a = build_request("m", "assistant", [], "a", False, False)["system"]
        b = build_request("m", "assistant", [{"role": "user", "content": "x"}], "b", True, True)["system"]
        self.assertEqual(a, b)                                           # nothing volatile in the cached prefix


class FakeStream:
    def __init__(self, deltas, final):
        self.deltas, self.final = deltas, final

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def gen():
            for d in self.deltas:
                yield SimpleNamespace(type="text", text=d)
        return gen()

    async def get_final_message(self):
        return self.final


class ClaudeWrapperTest(unittest.IsolatedAsyncioTestCase):
    async def test_streams_and_resumes_pause_turn(self):
        calls = []
        turns = [
            FakeStream(["Ищу"], SimpleNamespace(stop_reason="pause_turn", model="claude-opus-5-5",
                                                content=[SimpleNamespace(type="server_tool_use")])),
            FakeStream([" и нашёл."], SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5",
                                                      content=[SimpleNamespace(type="text")])),
        ]

        def stream(**kw):
            calls.append(kw)
            return turns[len(calls) - 1]
        c = ClaudeAI.__new__(ClaudeAI)
        c.model = "claude-opus-5-5"
        c.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
        got = []

        async def on_text(t):
            got.append(t)
        r = await c.reply(build_request("claude-opus-5-5", "assistant", [], "q", web=True, deep=False), on_text)
        self.assertEqual(r.text, "Ищу и нашёл.")
        self.assertEqual((r.searches, r.refused, len(calls)), (1, False, 2))
        self.assertEqual(calls[1]["messages"][-1]["role"], "assistant")  # paused turn re-sent
        self.assertEqual("".join(got), r.text)

    async def test_refusal_flag(self):
        c = ClaudeAI.__new__(ClaudeAI)
        c.model = "m"
        c.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(
            stream=lambda **kw: FakeStream([], SimpleNamespace(stop_reason="refusal", model="m", content=[])))))

        async def noop(t):
            pass
        r = await c.reply(build_request("m", "assistant", [], "q", False, False), noop)
        self.assertTrue(r.refused)


class DbTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(os.path.join(tempfile.mkdtemp(), "a.db"))
        await self.db.connect()
        await self.db.upsert_user(U1, "u", "U")

    async def asyncTearDown(self):
        await self.db.close()

    async def test_limit_is_atomic(self):
        res = await asyncio.gather(*(self.db.take_request(U1, 5) for _ in range(20)))
        self.assertEqual(sum(res), 5)
        await self.db.give_back(U1)
        self.assertTrue(await self.db.take_request(U1, 5))
        self.assertFalse(await self.db.take_request(U1, 5))

    async def test_history_and_new_dialog(self):
        for i in range(20):
            await self.db.add_turn(U1, f"q{i}", f"a{i}")
        h = await self.db.history(U1, 7)                       # odd limit: must still start with the user
        self.assertEqual(h[0]["role"], "user")
        self.assertEqual(h[-1], {"role": "assistant", "content": "a19"})
        await self.db.new_dialog(U1)
        self.assertEqual(await self.db.history(U1, 30), [])

    async def test_premium_once_and_extends(self):
        plan = {"id": "w1", "days": 7, "stars": 49}
        o = await self.db.create_order(U1, plan)
        self.assertTrue(await self.db.pay_and_apply(o["id"], "c"))
        self.assertFalse(await self.db.pay_and_apply(o["id"], "c"))
        first = (await self.db.get_user(U1))["premium_until"]
        o2 = await self.db.create_order(U1, plan)
        await self.db.pay_and_apply(o2["id"], "c2")
        self.assertEqual((await self.db.get_user(U1))["premium_until"], first + 7 * 86400)


class FakeMsg:
    """Enough of aiogram's Message for the chat handler."""
    def __init__(self, log, text=None, photo=None, document=None, caption=None):
        self.log, self.text, self.photo, self.document, self.caption = log, text, photo, document, caption
        self.from_user = SimpleNamespace(id=U1, username="u", first_name="U")
        self.chat = SimpleNamespace(id=U1)
        self.edits: list[str] = []

    async def answer(self, text, **kw):
        m = FakeMsg(self.log)
        m.first = text
        self.log.append(("answer", text))
        return m

    async def edit_text(self, text, **kw):
        self.edits.append(text)
        self.log.append(("edit", text))


class FakeBot:
    def __init__(self, files=None):
        self.files = files or {}

    async def send_chat_action(self, *a, **k):
        pass

    async def download(self, file_id, destination):
        destination.write(self.files[file_id])

    async def send_message(self, *a, **k):
        pass


class SlowAI(DemoAI):
    DELAY = 0.05


class BrokenAI(DemoAI):
    async def reply(self, kwargs, on_text):
        raise RuntimeError("api down")


class HandlerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(os.path.join(tempfile.mkdtemp(), "h.db"))
        await self.db.connect()
        self.cfg = replace(load_config(), free_daily=3, admin_ids=frozenset())
        self.catalog = Catalog(self.cfg)
        chat.EDIT_EVERY = 0.05
        DemoAI.DELAY = 0.001

    async def asyncTearDown(self):
        await self.db.close()

    async def test_answer_streams_then_renders_html_and_saves_history(self):
        log = []
        msg = FakeMsg(log, text="Как дела?")
        await chat.chat(msg, FakeBot(), self.db, self.cfg, DemoAI("m"), self.catalog)
        edits = [t for k, t in log if k == "edit"]
        self.assertTrue(any(t.endswith("▌") for t in edits))                  # live updates
        self.assertIn("<b>Демо-режим</b>", edits[-1])                          # final HTML
        h = await self.db.history(U1, 10)
        self.assertEqual([m["role"] for m in h], ["user", "assistant"])
        self.assertEqual(h[0]["content"], "Как дела?")
        self.assertEqual(await self.db.used_today(U1), 1)

    async def test_limit_reached(self):
        for _ in range(3):
            await chat.chat(FakeMsg([], text="q"), FakeBot(), self.db, self.cfg, DemoAI("m"), self.catalog)
        log = []
        await chat.chat(FakeMsg(log, text="ещё"), FakeBot(), self.db, self.cfg, DemoAI("m"), self.catalog)
        self.assertIn("закончились", log[-1][1])

    async def test_api_error_does_not_charge(self):
        log = []
        await chat.chat(FakeMsg(log, text="q"), FakeBot(), self.db, self.cfg, BrokenAI("m"), self.catalog)
        self.assertIn("запрос не списан", log[-1][1])
        self.assertEqual(await self.db.used_today(U1), 0)
        self.assertEqual(await self.db.history(U1, 10), [])

    async def test_stop_keeps_partial_answer(self):
        log = []
        DemoAI.DELAY = 0.02
        run = asyncio.create_task(chat.chat(FakeMsg(log, text="длинный ответ"), FakeBot(), self.db, self.cfg, SlowAI("m"), self.catalog))
        await asyncio.sleep(0.3)
        busy = []
        await chat.chat(FakeMsg(busy, text="второй"), FakeBot(), self.db, self.cfg, SlowAI("m"), self.catalog)
        self.assertIn("ещё отвечаю", busy[-1][1])                              # one answer at a time
        await chat.stop(SimpleNamespace(from_user=SimpleNamespace(id=U1), answer=lambda *a, **k: asyncio.sleep(0)))
        await run
        self.assertIn("Остановлено", log[-1][1])
        h = await self.db.history(U1, 10)
        self.assertIn("остановлен", h[-1]["content"])

    async def test_photo_and_pdf_and_text_file(self):
        bot = FakeBot({"p": b"\xff\xd8jpeg", "d": b"%PDF-1.4", "t": "def f():\n    return 1\n".encode()})
        photo = [SimpleNamespace(file_id="p", file_size=10)]
        content, short = await chat.build_content(FakeMsg([], photo=photo, caption="что это?"), bot, self.cfg)
        self.assertEqual((content[0]["type"], content[0]["source"]["media_type"], content[1]["text"]),
                         ("image", "image/jpeg", "что это?"))
        self.assertEqual(short, "[фото] что это?")
        pdf = SimpleNamespace(file_id="d", file_size=10, file_name="cv.pdf", mime_type="application/pdf")
        content, short = await chat.build_content(FakeMsg([], document=pdf), bot, self.cfg)
        self.assertEqual(content[0]["type"], "document")
        txt = SimpleNamespace(file_id="t", file_size=30, file_name="a.py", mime_type="text/x-python")
        content, _ = await chat.build_content(FakeMsg([], document=txt, caption="ревью"), bot, self.cfg)
        self.assertIn("def f()", content)
        zip_ = SimpleNamespace(file_id="z", file_size=10, file_name="a.zip", mime_type="application/zip")
        with self.assertRaises(chat.Unsupported):
            await chat.build_content(FakeMsg([], document=zip_), bot, self.cfg)
        big = [SimpleNamespace(file_id="p", file_size=999 * 1024 * 1024)]
        with self.assertRaises(chat.TooBig):
            await chat.build_content(FakeMsg([], photo=big), bot, self.cfg)

    async def test_web_and_deep_only_for_premium(self):
        seen = []

        class Spy(DemoAI):
            async def reply(self, kwargs, on_text):
                seen.append(kwargs)
                return ai_mod.AiReply("ok")
        await self.db.upsert_user(U1, "u", "U")
        await self.db.toggle(U1, "web_search")
        await self.db.toggle(U1, "deep")
        await chat.chat(FakeMsg([], text="q"), FakeBot(), self.db, self.cfg, Spy("m"), self.catalog)
        self.assertNotIn("tools", seen[-1])
        self.assertEqual(seen[-1]["output_config"]["effort"], "low")
        o = await self.db.create_order(U1, {"id": "w1", "days": 7, "stars": 49})
        await self.db.pay_and_apply(o["id"], "c")
        await chat.chat(FakeMsg([], text="q2"), FakeBot(), self.db, self.cfg, Spy("m"), self.catalog)
        self.assertIn("tools", seen[-1])
        self.assertEqual(seen[-1]["output_config"]["effort"], "high")


SAMPLE_MODELS = [
    {"id": "deepseek/deepseek-chat-v3:free", "name": "DeepSeek: DeepSeek V3 (free)", "created": 300, "context_length": 64000,
     "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text"]}},
    {"id": "deepseek/deepseek-r1:free", "name": "DeepSeek: R1 (free)", "created": 100, "context_length": 64000,
     "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text"]}},
    {"id": "google/gemma-3-27b-it:free", "name": "Google: Gemma 3 27B (free)", "created": 200, "context_length": 96000,
     "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text", "image"]}},
    {"id": "tiny/model:free", "name": "Tiny (free)", "created": 999, "context_length": 4000,
     "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"input_modalities": ["text"]}},
    {"id": "anthropic/claude-opus-5", "name": "Anthropic: Claude Opus 5", "created": 10,
     "pricing": {"prompt": "0.000005", "completion": "0.000025"}, "architecture": {"input_modalities": ["text", "image", "file"]}},
    {"id": "anthropic/claude-opus-5.5", "name": "Anthropic: Claude Opus 5.5", "created": 20,
     "pricing": {"prompt": "0.000004", "completion": "0.00002"}, "architecture": {"input_modalities": ["text", "image", "file"]}},
    {"id": "openai/gpt-5.2", "name": "OpenAI: GPT-5.2", "created": 30,
     "pricing": {"prompt": "0.00001", "completion": "0.00003"}, "architecture": {"input_modalities": ["text", "image"]}},
    {"id": "openai/gpt-5.2-mini", "name": "OpenAI: GPT-5.2 Mini", "created": 31,
     "pricing": {"prompt": "0.000001", "completion": "0.000002"}, "architecture": {"input_modalities": ["text"]}},
    {"id": "google/gemini-3-flash", "name": "Google: Gemini 3 Flash", "created": 40,
     "pricing": {"prompt": "0.000001", "completion": "0.000002"}, "architecture": {"input_modalities": ["text", "image"]}},
    {"id": "openrouter/auto", "name": "Auto Router", "created": 50,
     "pricing": {"prompt": "-1", "completion": "-1"}, "architecture": {"input_modalities": ["text"]}},
]


class CatalogTest(unittest.TestCase):
    def test_pick_free_and_paid(self):
        free, paid = pick(SAMPLE_MODELS)
        self.assertEqual([m.id for m in free], ["google/gemma-3-27b-it:free", "deepseek/deepseek-chat-v3:free",
                                                "deepseek/deepseek-r1:free"])          # newest per lab first, tiny ctx out
        self.assertEqual(free[1].name, "DeepSeek V3")
        self.assertTrue(free[0].vision)
        self.assertEqual([m.id for m in paid], ["anthropic/claude-opus-5.5", "openai/gpt-5.2"])   # newest per family,
        self.assertTrue(paid[0].files)                                                         # no mini/flash/router

    def test_narrow_variant_filter(self):
        from bot.services.models import _narrow
        self.assertFalse(_narrow("gemini-4-neon"))                      # "gemini" contains "mini" — must pass
        self.assertTrue(_narrow("gpt-5.6-cyber"))
        self.assertTrue(_narrow("gemini-omni-1.2-flash"))
        self.assertTrue(_narrow("deepseek-v4-pro-0813"))               # dated snapshot
        self.assertFalse(_narrow("claude-opus-5.5"))

    def test_explicit_lists_win(self):
        free, paid = pick(SAMPLE_MODELS, ("deepseek/deepseek-r1:free",), ("openai/gpt-5.2-mini", "nope/missing"))
        self.assertEqual(([m.id for m in free], [m.id for m in paid]), (["deepseek/deepseek-r1:free"], ["openai/gpt-5.2-mini"]))

    def test_access_rules(self):
        cat = Catalog(replace(load_config(), ai_mode="demo"))
        paid = cat.paid[0].id
        self.assertEqual(cat.for_user(paid, premium=False).id, cat.free[0].id)       # paid model, no Premium → free
        self.assertEqual(cat.for_user(paid, premium=True).id, paid)
        self.assertEqual(cat.for_user("gone/model", premium=True).id, cat.free[0].id)
        self.assertTrue(all(m.free for m in cat.vision_models(premium=False)))


class OpenRouterTest(unittest.IsolatedAsyncioTestCase):
    def test_build_and_content_conversion(self):
        o = OpenRouterAI("key")
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}},
                   {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": "UERG"},
                    "title": "cv.pdf"},
                   {"type": "text", "text": "что тут?"}]
        parts = to_openai(content)
        self.assertEqual(parts[0], {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}})
        self.assertEqual(parts[1], {"type": "file", "file": {"filename": "cv.pdf", "file_data": "data:application/pdf;base64,UERG"}})
        b = o.build("x/y:free", "coder", [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}],
                    content, web=True, deep=True, native_files=False)
        self.assertEqual(b["messages"][0]["role"], "system")
        self.assertTrue(b["stream"])
        self.assertEqual(b["plugins"], [{"id": "web", "max_results": 5}, {"id": "file-parser", "pdf": {"engine": "cloudflare-ai"}}])
        self.assertNotIn("plugins", o.build("x", "assistant", [], "hi", web=False, deep=False))
        fb = o.build("a:free", "assistant", [], "hi", False, False, alt_models=("b:free", "a:free", "c:free", "d:free"))
        self.assertEqual(fb["models"], ["a:free", "b:free", "c:free"])      # chosen first, no duplicates, max 3
        self.assertNotIn("models", o.build("paid/x", "assistant", [], "hi", False, False))

    async def _server(self, handler):
        app = web.Application()
        app.router.add_post("/api/v1/chat/completions", handler)
        server = TestServer(app)
        await server.start_server()
        import bot.services.ai as m
        self._old_url, m.OPENROUTER_URL = m.OPENROUTER_URL, str(server.make_url("/api/v1/chat/completions"))
        self.addAsyncCleanup(server.close)
        self.addCleanup(lambda: setattr(m, "OPENROUTER_URL", self._old_url))

    async def test_sse_stream(self):
        seen = {}

        async def handler(request):
            seen["auth"] = request.headers.get("Authorization")
            seen["body"] = await request.json()
            resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            for line in (b": OPENROUTER PROCESSING\n\n",
                         b'data: {"choices":[{"index":0,"delta":{"content":"\xd0\x9f\xd1\x80\xd0\xb8"}}]}\n\n',
                         b'data: {"choices":[{"index":0,"delta":{"content":"\xd0\xb2\xd0\xb5\xd1\x82!"},',
                         b'"finish_reason":"stop"}]}\n\n',
                         b'data: {"choices":[{"index":0,"delta":{"content":""},"finish_reason":"stop"}],"usage":{}}\n\n',
                         b"data: [DONE]\n\n"):
                await resp.write(line)
            return resp
        await self._server(handler)
        o = OpenRouterAI("sk-test")
        got = []

        async def on_text(t):
            got.append(t)
        r = await o.reply(o.build("m:free", "assistant", [], "hi", False, False), on_text)
        await o.close()
        self.assertEqual((r.text, r.truncated, r.refused), ("Привет!", False, False))
        self.assertEqual(got, ["При", "вет!"])
        self.assertEqual(seen["auth"], "Bearer sk-test")
        self.assertEqual(seen["body"]["model"], "m:free")

    async def test_errors(self):
        async def mid_stream(request):
            resp = web.StreamResponse()
            await resp.prepare(request)
            await resp.write(b'data: {"choices":[{"delta":{"content":"a"}}]}\n\n')
            await resp.write(b'data: {"error":{"code":429,"message":"rate"},"choices":[{"delta":{"content":""},"finish_reason":"error"}]}\n\n')
            return resp
        await self._server(mid_stream)
        o = OpenRouterAI("k")

        async def noop(t):
            pass
        with self.assertRaises(OpenRouterError) as cm:
            await o.reply(o.build("m", "assistant", [], "q", False, False), noop)
        self.assertEqual(o.classify_error(cm.exception), "busy")
        await o.close()
        self.assertEqual(o.classify_error(OpenRouterError(402, "no credits")), "credits")
        self.assertEqual(o.classify_error(OpenRouterError(401, "bad key")), "auth")

    async def test_http_error_body(self):
        async def h402(request):
            return web.json_response({"error": {"code": 402, "message": "Insufficient credits"}}, status=402)
        await self._server(h402)
        o = OpenRouterAI("k")

        async def noop(t):
            pass
        with self.assertRaises(OpenRouterError) as cm:
            await o.reply(o.build("m", "assistant", [], "q", False, False), noop)
        await o.close()
        self.assertEqual(cm.exception.status, 402)


class VisionGuardTest(HandlerTest):
    async def test_photo_to_text_only_model_suggests_vision_models(self):
        await self.db.upsert_user(U1, "u", "U")
        await self.db.set_model(U1, "deepseek/deepseek-chat:free")          # demo catalogue: no vision
        bot = FakeBot({"p": b"jpeg"})
        log = []
        await chat.chat(FakeMsg(log, photo=[SimpleNamespace(file_id="p", file_size=4)], caption="что это?"),
                        bot, self.db, self.cfg, DemoAI("m"), self.catalog)
        self.assertIn("не видит изображения", log[-1][1])
        self.assertEqual(await self.db.used_today(U1), 0)                    # not charged


if __name__ == "__main__":
    unittest.main()
