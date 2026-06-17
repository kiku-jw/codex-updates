from __future__ import annotations

from dataclasses import dataclass
import html
import re

from codex_updates.post import ModelPost


MAX_RICH_CHARS = 32768
MAX_RICH_BLOCKS = 500
MAX_RICH_NESTING = 16
MAX_RICH_MEDIA = 50
MAX_TABLE_COLUMNS = 20


@dataclass(frozen=True)
class RichMessage:
    html: str


class RichMessageValidationError(ValueError):
    pass


def render_rich_digest_html(
    post: ModelPost,
    *,
    footer: str = "Codex Updates",
    details_summary: str = "",
    details_items: tuple[str, ...] = (),
) -> str:
    lines = [
        f"<h2>{_escape(post.title)}</h2>",
        f"<p>{_escape(post.summary)}</p>",
    ]
    if post.details:
        lines.append("<ul>")
        for detail in post.details[:7]:
            lines.append(f"  <li>{_escape(detail)}</li>")
        lines.append("</ul>")
    if details_summary and details_items:
        lines.append(f"<details><summary>{_escape(details_summary)}</summary>")
        lines.append("<ol>")
        for item in details_items[:30]:
            lines.append(f"  <li>{_escape(item)}</li>")
        lines.append("</ol>")
        lines.append("</details>")
    if post.note:
        lines.append(f"<p><i>{_escape(post.note)}</i></p>")
    lines.append("<hr/>")
    lines.append(f"<footer>{_escape(footer)}</footer>")
    html_text = "\n".join(lines)
    validate_rich_html(html_text)
    return html_text


def render_rich_source_html(
    post: ModelPost,
    *,
    source_url: str,
    footer: str = "Codex Updates · community source",
) -> str:
    html_text = render_rich_digest_html(
        post,
        footer=footer,
    )
    source_line = f'<p><a href="{_escape(source_url)}">Источник</a></p>'
    html_text = html_text.replace("<hr/>", source_line + "\n<hr/>")
    validate_rich_html(html_text)
    return html_text


def validate_rich_html(html_text: str) -> None:
    if len(html_text.encode("utf-8")) > MAX_RICH_CHARS:
        raise RichMessageValidationError("Rich message is too long")
    block_count = estimate_block_count(html_text)
    if block_count > MAX_RICH_BLOCKS:
        raise RichMessageValidationError(f"Rich message has too many blocks: {block_count}")
    nesting = estimate_max_nesting(html_text)
    if nesting > MAX_RICH_NESTING:
        raise RichMessageValidationError(f"Rich message nesting is too deep: {nesting}")
    media_count = len(re.findall(r"<(?:img|video|audio)\b", html_text, flags=re.IGNORECASE))
    if media_count > MAX_RICH_MEDIA:
        raise RichMessageValidationError(f"Rich message has too many media blocks: {media_count}")
    for table in re.findall(r"<table\b.*?</table>", html_text, flags=re.IGNORECASE | re.DOTALL):
        rows = re.findall(r"<tr\b.*?</tr>", table, flags=re.IGNORECASE | re.DOTALL)
        for row in rows:
            columns = len(re.findall(r"<t[dh]\b", row, flags=re.IGNORECASE))
            if columns > MAX_TABLE_COLUMNS:
                raise RichMessageValidationError(f"Rich message table has too many columns: {columns}")


def estimate_block_count(html_text: str) -> int:
    tags = re.findall(
        r"<(?:h[1-6]|p|ul|ol|li|details|blockquote|aside|table|tr|hr|footer|pre|tg-collage|tg-slideshow|tg-map|img|video|audio)\b",
        html_text,
        flags=re.IGNORECASE,
    )
    return len(tags)


def estimate_max_nesting(html_text: str) -> int:
    depth = 0
    max_depth = 0
    for match in re.finditer(r"</?([A-Za-z0-9-]+)\b[^>]*>", html_text):
        tag = match.group(1).lower()
        if tag in {"br", "hr", "img", "tg-map"}:
            continue
        is_closing = match.group(0).startswith("</")
        if is_closing:
            depth = max(0, depth - 1)
        else:
            depth += 1
            max_depth = max(max_depth, depth)
    return max_depth


def _escape(text: str) -> str:
    return html.escape(text, quote=True)
