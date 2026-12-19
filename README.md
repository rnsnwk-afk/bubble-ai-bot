<p align="center">
  <a id="top"></a>
  <picture>
    <source media="(max-width: 576px) and (prefers-color-scheme: light)" srcset="docs/readme/compact-light.svg">
    <source media="(max-width: 576px)" srcset="docs/readme/compact.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/cover-light.svg">
    <img src="docs/readme/cover.svg" alt="Bubble AI — ИИ-ассистент в Telegram" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://t.me/BubbleAiChatBot"><img src="docs/readme/demo-violet.svg" alt="Демо" width="105"></a> &nbsp;
  <a href="#start"><img src="docs/readme/start.svg" alt="Запуск" width="112"></a> &nbsp;
  <a href="https://rnsnwk-afk.github.io/bubble-ai-bot/"><img src="docs/showcase/site.svg" alt="Обзор" width="115"></a>
</p>

<p align="center"><strong>ИИ-ассистент в Telegram: бесплатные и платные нейросети через OpenRouter, веб-поиск, фото и PDF.</strong></p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/actions/workflows/tests.yml"><img src="https://github.com/rnsnwk-afk/bubble-ai-bot/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiogram-3.x-2CA5E0?logo=telegram&logoColor=white" alt="aiogram 3">
  <img src="https://img.shields.io/badge/Telegram_Stars-F5B700?logo=telegram&logoColor=white" alt="Telegram Stars">
  <img src="https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-View_and_Reference-lightgrey" alt="View and Reference License"></a>
</p>

<p align="center">
  <a href="#stats">Статистика</a> · <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/discussions">Обсуждения</a> · <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/releases">Релизы</a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/bubble-ai-bot/#flow"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/demo-light.svg"><img src="docs/showcase/demo.svg" alt="Вопрос → Выбор модели → Ответ" width="100%"></picture></a>
</p>

<p align="center"><b>Попробовать:</b> <a href="https://t.me/BubbleAiChatBot">@BubbleAiChatBot</a>. Просто напиши вопрос. Доступны бесплатные модели; платные и Premium в демо отключены.</p>

## <a><img src="docs/readme/robot.svg" width="35" alt="" align="absmiddle"></a>Как выглядит

<p align="center"><img src="docs/chat.png" width="380" alt="чат с ботом"></p>

## <a><img src="docs/readme/robot.svg" width="35" alt="" align="absmiddle"></a>Описание

Чат-бот с выбором нейросети через **OpenRouter**: бесплатные модели (Gemma, Nemotron и другие) доступны всем, топовые платные (Claude Opus, Claude Sonnet, GPT, Gemini, Grok, DeepSeek) открываются в Premium. Бот помнит контекст диалога, отвечает потоком прямо в сообщении, понимает фото и PDF, умеет искать в интернете. Есть дневной лимит и Premium за Telegram Stars. Можно работать напрямую через Claude API, а без ключей включается демо-режим.

## <a><img src="docs/readme/robot.svg" width="35" alt="" align="absmiddle"></a>Выбор нейросети (OpenRouter)

- **Каталог берётся сам** из `GET https://openrouter.ai/api/v1/models` и обновляется раз в 6 часов. Если OpenRouter недоступен, остаётся последний удачный список.
- **Бесплатные:** модели с суффиксом `:free` и нулевой ценой, только от известных разработчиков (Google, NVIDIA, Meta, DeepSeek, Qwen, Mistral…), не больше двух от одного. Нужен контекст от 16K.
- **Premium:** самая новая модель каждого семейства (Claude Opus, Claude Sonnet, GPT, Gemini, Grok, DeepSeek). Узкие и урезанные варианты (cyber, mini, flash, nano, batch, датированные срезы) пропускаются. Слова сравниваются целиком, поэтому «gemini» не отсеивается из-за «mini».
- **Свой список:** можно задать вручную в `FREE_MODELS` и `PAID_MODELS`.
- **Кнопка «🧠 Модель».** Платная модель без Premium не выбирается, а если Premium закончился, бот тихо переключается на бесплатную.
- **Запасные модели.** Бесплатные модели часто упираются в лимиты у провайдера (429). Поэтому к ним в запрос добавляются ещё две бесплатные (`models`), и OpenRouter сам переключается на следующую. Под ответом бот пишет, какая модель ответила вместо выбранной.
- **Картинки.** Если пользователь прислал фото, а модель картинок не видит, бот предложит подходящие модели, и запрос не спишется.
- **Запрос:** `POST /api/v1/chat/completions` со `stream: true`, разбор SSE с пропуском служебных строк `: OPENROUTER PROCESSING` до `data: [DONE]`. Ошибка посреди потока, когда приходит `error` при HTTP 200, обрабатывается так же, как ошибка до начала ответа.
- **Вложения:** фото уходят как `image_url` с data-URL, PDF как `file` с `file_data`. Для моделей без нативного чтения файлов подключается бесплатный парсер `cloudflare-ai`, а не платный OCR по умолчанию. Веб-поиск включается плагином `web`.
- **Ошибки:**
  - 402 (кончились кредиты): пользователю «модель временно недоступна, выбери другую», админу уведомление;
  - 429 и 5xx: «перегружено»;
  - во всех случаях запрос возвращается в лимит.

![Баннер](bot/assets/welcome.png)

## <a><img src="docs/readme/star.svg" width="35" alt="" align="absmiddle"></a>Возможности

- **Диалог с памятью.** В контекст уходят последние 30 сообщений, `🆕 Новый диалог` (или `/new`) начинает новую тему.
- **Потоковый ответ.** Текст появляется по мере генерации (сообщение обновляется раз в ~1,2 с), кнопка «Стоп» обрывает генерацию и сохраняет уже написанное.
- **Режимы:** ассистент, программист, переводчик, редактор, учитель. Свой системный промпт у каждого.
- **Вложения:**
  - фото и скриншоты: Claude видит картинку;
  - PDF: читает документ целиком;
  - файлы с кодом и текстом (`.py`, `.js`, `.json`, `.csv`, `.md` и др.).
- **Premium (Stars):** 300 запросов в день вместо 15, веб-поиск (серверный инструмент `web_search`) и режим «думать глубже» (effort `high`).
- **Красивые ответы.** Markdown от Claude превращается в разметку Telegram: жирный, курсив, ссылки, цитаты, блоки кода с языком. Длинный ответ режется на несколько сообщений так, что блок кода не ломается. Если Telegram не примет разметку, ответ уйдёт обычным текстом.

## <a><img src="docs/readme/robot.svg" width="35" alt="" align="absmiddle"></a>Прямое подключение к Claude (`AI_MODE=claude`)

Запрос идёт через официальный Python SDK, `AsyncAnthropic().beta.messages.stream(...)`:

| Параметр | Значение | Зачем |
|---|---|---|
| `model` | `claude-opus-5-5` | текущая модель по умолчанию (меняется в `CLAUDE_MODEL`) |
| `thinking` | не передаётся | на Opus 5.5 адаптивное мышление включено всегда |
| `output_config.effort` | `low`, а с «думать глубже» `high` | для чата хватает `low`, `high` для сложных задач |
| `system` + `cache_control` | стабильный промпт режима | системный промпт кэшируется, повторные запросы дешевле |
| `fallbacks: "default"` | бета `server-side-fallback-2026-07-01` | если модель отказала, сервер сам переспросит подходящую |
| `tools` | `web_search_20260209` (только Premium) | `pause_turn` продолжается повторной отправкой |

- **История хранит только текст** прошлых ответов: блоки рассуждений обратно не отправляются.
- **Отказ модели:** если ответа нет совсем, пользователь получает понятное сообщение.
- **Ошибки API:** при 429, 5xx, обрыве сети и других ошибках запрос возвращается в лимит. Если ключ недействителен, админ получает уведомление.

## <a><img src="docs/readme/shield.svg" width="35" alt="" align="absmiddle"></a>Надёжность

- **Лимит атомарный:** проверка и списание делаются одним `UPDATE … WHERE n < limit`, и 20 одновременных запросов не пробьют лимит (есть тест).
- **Один ответ на пользователя за раз.** Пока идёт генерация, новое сообщение получает «я ещё отвечаю».
- **История согласована:** реплики пользователя и ассистента сохраняются вместе, а запрос в историю всегда начинается с реплики пользователя.
- **Premium применяется один раз.** На pre-checkout сверяются владелец, токен, валюта и сумма.
- **Ответы Telegram учтены:** ограничения частоты (`retry_after`) соблюдаются, ошибка «message is not modified» не ломает поток.

<a id="start"></a>

## <a><img src="docs/readme/terminal.svg" width="35" alt="" align="absmiddle"></a>Запуск

```bash
pip install -r requirements.txt
cp .env.example .env         # BOT_TOKEN, ADMIN_IDS, OPENROUTER_API_KEY (или ANTHROPIC_API_KEY)
./run.sh
```

Mini App и туннель не нужны, бот работает через long polling.

## <a><img src="docs/readme/check.svg" width="35" alt="" align="absmiddle"></a>Тесты

```bash
python -m unittest -v tests.test_ai    # 33 теста, без Telegram и без внешних API
```

Покрыто:
- OpenRouter:
  - выбор бесплатных и платных моделей, явные списки;
  - фильтр узких вариантов, правила доступа;
  - перевод вложений, плагины;
  - разбор SSE на фейковом сервере, ошибка посреди потока, HTTP 402;
  - проверка «видит ли модель картинки»;
- Markdown → HTML: экранирование, блоки кода, звёздочки в формулах;
- нарезка длинных ответов с целыми блоками кода;
- форма запроса: модель, effort, страховка, кэш, веб-поиск, стабильность системного промпта;
- потоковый ответ и продолжение `pause_turn` через подменённый SDK, отказ модели;
- атомарный лимит, история, Premium;
- обработчик чата: живые правки и итоговая разметка, лимит, ошибка API без списания, «Стоп» с сохранением части ответа, фото, PDF и текстовые файлы, веб-поиск и глубина только в Premium.

<details>
<summary>Баннер проекта</summary>

<p align="center"><img src="docs/banner.png" width="720" alt="Bubble AI"></p>

</details>

---

<p align="center">
  <a href="https://t.me/cunemu"><img src="docs/readme/dm-violet.svg" alt="Написать в Telegram" width="222"></a>
</p>

<p align="center">
  <img src="docs/showcase/line.svg" alt="" width="100%">
</p>

<a id="stats"></a>

<details>
<summary><strong>Статистика проекта · языки, коммиты и календарь</strong></summary>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/stargazers"><img src="https://img.shields.io/github/stars/rnsnwk-afk/bubble-ai-bot?style=flat&amp;label=%D0%B7%D0%B2%D1%91%D0%B7%D0%B4%D1%8B&amp;labelColor=202E3D&amp;color=bd99ff" alt="Звёзды GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/forks"><img src="https://img.shields.io/github/forks/rnsnwk-afk/bubble-ai-bot?style=flat&amp;label=%D1%84%D0%BE%D1%80%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=bd99ff" alt="Форки GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/commits/main/"><img src="https://img.shields.io/github/last-commit/rnsnwk-afk/bubble-ai-bot/main?style=flat&amp;label=%D0%BA%D0%BE%D0%BC%D0%BC%D0%B8%D1%82&amp;labelColor=202E3D&amp;color=bd99ff" alt="Последнее изменение в main"></a>
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/tree/main"><img src="https://img.shields.io/github/repo-size/rnsnwk-afk/bubble-ai-bot?style=flat&amp;label=%D1%80%D0%B0%D0%B7%D0%BC%D0%B5%D1%80&amp;labelColor=202E3D&amp;color=bd99ff" alt="Размер репозитория"></a>
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/releases"><img src="https://img.shields.io/github/downloads/rnsnwk-afk/bubble-ai-bot/total?style=flat&amp;label=%D0%B7%D0%B0%D0%B3%D1%80%D1%83%D0%B7%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=bd99ff" alt="Загрузки вложений релизов"></a>
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/actions"><img src="https://github.com/rnsnwk-afk/bubble-ai-bot/actions/workflows/pages/pages-build-deployment/badge.svg" alt="Публикация сайта"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/bubble-ai-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chart-light.svg"><img src="docs/showcase/chart.svg" alt="9 коммитов в main. Языки проекта — Python, HTML, Shell" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/bubble-ai-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/grid-light.svg"><img src="docs/showcase/grid.svg" alt="Календарь активности. Активных дней — 2, рекорд подряд — 1" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/bubble-ai-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/events-light.svg"><img src="docs/showcase/events.svg" alt="Коммиты за последние 30 дней — 9" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/tree/main"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/terminal-light.svg"><img src="docs/showcase/terminal.svg" alt="Клонировать bubble-ai-bot через Git" width="100%"></picture></a>
</p>

Данные на 19 декабря 2026 г. Учтены коммиты в [основной ветке](https://github.com/rnsnwk-afk/bubble-ai-bot/commits/main/). Доли языков рассчитаны по объёму кода в GitHub Linguist.

<p align="center">
  <a href="https://rnsnwk-afk.github.io/bubble-ai-bot/#stats">Статистика на сайте</a> · <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/activity">Активность</a> · <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/actions">Сборки</a> · <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/releases">Релизы</a>
</p>

</details>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chase-light.svg"><img src="docs/showcase/chase.svg" alt="Все проекты severom" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/discussions"><img src="docs/showcase/discuss.svg" alt="Обсудить" width="133"></a> &nbsp; <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/releases/tag/showcase-2026.12"><img src="docs/showcase/assets.svg" alt="Оформление" width="161"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/">Портфолио</a> · <a href="https://github.com/rnsnwk-afk/bubble-ai-bot/releases">Релизы</a> · <a href="LICENSE">Лицензия</a> · <a href="docs/showcase/README.md">Об оформлении</a>
</p>

<p align="center">
  <a href="#top"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/footer-light.svg"><img src="docs/showcase/footer.svg" alt="Наверх" width="100%"></picture></a>
</p>
