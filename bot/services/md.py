"""Claude's Markdown → Telegram HTML, and splitting long answers without breaking code blocks."""
from __future__ import annotations

import re
from html import escape

LIMIT = 3900          # Telegram allows 4096 characters per message; leave room for tags

_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__", re.S)
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)([^_\n]+?)(?<!\s)_(?![\w_])")
_STRIKE = re.compile(r"~~(.+?)~~")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_HEADER = re.compile(r"^#{1,6}\s+(.+)$", re.M)
_BULLET = re.compile(r"^(\s*)[-*]\s+", re.M)


def _inline(text: str) -> str:
    """Escape, then apply inline formatting. Inline code is protected first."""
    codes: list[str] = []

    def keep(m: re.Match) -> str:
        codes.append(f"<code>{escape(m.group(1), quote=False)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = _INLINE_CODE.sub(keep, text)
    text = escape(text, quote=False)
    text = _LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', text)
    text = _HEADER.sub(r"<b>\1</b>", text)
    text = _BOLD.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = _ITALIC.sub(lambda m: f"<i>{m.group(1) or m.group(2)}</i>", text)
    text = _STRIKE.sub(r"<s>\1</s>", text)
    text = _BULLET.sub(lambda m: f"{m.group(1)}• ", text)
    text = re.sub(r"(?m)^&gt;\s?(.*)$", r"<blockquote>\1</blockquote>", text)
    text = text.replace("</blockquote>\n<blockquote>", "\n")
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)


def to_html(md: str) -> str:
    out, pos = [], 0
    for m in re.finditer(r"```([\w+#.-]*)\n?(.*?)(```|\Z)", md, re.S):
        out.append(_inline(md[pos:m.start()]))
        lang, code = m.group(1), m.group(2).rstrip("\n")
        cls = f' class="language-{escape(lang)}"' if lang else ""
        out.append(f"<pre><code{cls}>{escape(code, quote=False)}</code></pre>")
        pos = m.end()
    out.append(_inline(md[pos:]))
    return "".join(out).strip()


def split(md: str, limit: int = LIMIT) -> list[str]:
    """Split Markdown into chunks under `limit`, preferring paragraph breaks; a code block cut in two is
    closed and reopened so each chunk stays valid."""
    chunks: list[str] = []
    rest = md.strip()
    while len(rest) > limit:
        cut = rest.rfind("\n\n", 0, limit)
        if cut < limit // 3:
            cut = rest.rfind("\n", 0, limit)
        if cut < limit // 3:
            cut = limit
        head, rest = rest[:cut], rest[cut:].lstrip("\n")
        fences = re.findall(r"```([\w+#.-]*)", head)
        if len(fences) % 2:                              # inside an open code block
            lang = fences[-1]
            head += "\n```"
            rest = f"```{lang}\n" + rest
        chunks.append(head)
    if rest:
        chunks.append(rest)
    return chunks or [""]
