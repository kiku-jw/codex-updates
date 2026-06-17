from __future__ import annotations

from dataclasses import dataclass
import html
import json
import re

from codex_updates.github import Release


MAX_TELEGRAM_TEXT_LENGTH = 4096
INTERNAL_RELEASE_DETAIL_MARKERS = (
    "app-server",
    "registry",
    "backoff",
    "warm cache",
    "cache warming",
    "ci",
    "tests",
    "release script",
    "helper",
    "wrapper",
    "plumbing",
)
CODE_LIKE_PATTERN = re.compile(
    r"(?<![\w/.-])("
    r"[A-Za-z_][A-Za-z0-9_-]*=[A-Za-z0-9_.:/-]+"
    r"|/[A-Za-z][A-Za-z0-9_-]*"
    r"|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+){1,}"
    r"|[A-Za-z_][A-Za-z0-9_-]*_[A-Za-z0-9_.-]*"
    r")(?![\w/-])"
)


@dataclass(frozen=True)
class ModelPost:
    title: str
    summary: str
    details: tuple[str, ...]
    note: str = ""


def _strip_json_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    first = text.find("{")
    last = text.rfind("}")
    if first >= 0 and last > first:
        text = text[first : last + 1]
    return text


def _clean(value, fallback: str = "", max_chars: int = 0) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    if max_chars and len(text) > max_chars:
        text = text[:max_chars].rstrip()
    return text or fallback


def _clean_details(value, max_items: int = 2, max_chars: int = 170) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    details = []
    for item in value:
        text = _clean(item, max_chars=max_chars)
        if text:
            details.append(text)
        if len(details) == max_items:
            break
    return tuple(details)


def parse_model_post(raw: str) -> ModelPost:
    payload = json.loads(_strip_json_fence(raw))
    if not isinstance(payload, dict):
        raise ValueError("Model response JSON must be an object")
    return ModelPost(
        title=_clean(payload.get("title"), "Codex release update", max_chars=90),
        summary=_clean(payload.get("summary"), "A new Codex release is available.", max_chars=320),
        details=_clean_details(payload.get("details")),
        note=_clean(payload.get("note"), max_chars=160),
    )


def coerce_model_post(value) -> ModelPost:
    if isinstance(value, ModelPost):
        return value
    if isinstance(value, str):
        return parse_model_post(value)
    if isinstance(value, dict):
        return ModelPost(
            title=_clean(value.get("title"), "Codex release update", max_chars=90),
            summary=_clean(value.get("summary"), "A new Codex release is available.", max_chars=320),
            details=_clean_details(value.get("details")),
            note=_clean(value.get("note"), max_chars=160),
        )
    raise TypeError("Unsupported model post value")


def fallback_post(release: Release) -> ModelPost:
    title = f"Codex {release.title or release.tag_name}"
    summary = "Вышел новый релиз Codex. Я пока показываю безопасный черновик без Composer, потому что ключ OmniRoute не задан."
    details = []
    if release.prerelease:
        details.append("Это prerelease/alpha, так что лучше воспринимать его как раннее обновление.")
    if release.body.strip():
        first_line = release.body.strip().splitlines()[0].strip("# ").strip()
        if first_line:
            details.append(first_line[:220])
    if release.asset_names:
        details.append(f"В релизе есть сборки: {', '.join(release.asset_names[:3])}.")
    if not details:
        details.append("Подробности есть в release notes.")
    return ModelPost(title=title, summary=summary, details=tuple(details[:4]), note="")


def _escape(text: str) -> str:
    return html.escape(text, quote=True)


def _format_inline_text(text: str) -> str:
    escaped = _escape(text)

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        return f"<code>{token}</code>"

    return CODE_LIKE_PATTERN.sub(replace, escaped)


def _normalize_title(release: Release, title: str) -> str:
    text = title.strip()
    for prefix in (
        f"Codex {release.tag_name}:",
        f"Codex {release.title}:",
        f"{release.tag_name}:",
        f"{release.title}:",
    ):
        if text.lower().startswith(prefix.lower()):
            text = text[len(prefix) :].strip()
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text or "Codex release update"


def _render(release: Release, post: ModelPost, channel_footer: str) -> str:
    summary = _public_release_summary(post.summary)
    lines = [
        f"<b>{_escape(_normalize_title(release, post.title))}</b>",
        "",
        _format_inline_text(summary),
    ]
    details = _public_release_details(post.details, summary)
    if details:
        lines.append("")
        for detail in details:
            lines.append(f"- {_format_inline_text(detail)}")
    if post.note:
        lines.append("")
        lines.append(f"<i>{_escape(post.note)}</i>")
    note_lower = post.note.lower()
    has_prerelease_note = any(
        marker in note_lower
        for marker in ("alpha", "pre", "prerelease", "альфа", "предрелиз", "предрелизная")
    )
    if release.prerelease and not has_prerelease_note:
        lines.append("")
        lines.append("<i>Это prerelease, поэтому ставить стоит осознанно.</i>")
    lines.append("")
    lines.append(f"<a href=\"{_escape(release.html_url)}\">{_escape(channel_footer)}</a>")
    return "\n".join(lines)


def _public_release_details(details: tuple[str, ...], summary: str = "") -> tuple[str, ...]:
    public_details = []
    for detail in details:
        normalized = detail.lower()
        if any(marker in normalized for marker in INTERNAL_RELEASE_DETAIL_MARKERS):
            continue
        if _is_redundant_detail(detail, summary):
            continue
        public_details.append(detail)
        if len(public_details) == 2:
            break
    return tuple(public_details)


def _is_redundant_detail(detail: str, summary: str) -> bool:
    if not summary:
        return False
    summary_lower = summary.lower()
    for token in re.findall(r"[A-Za-z0-9_./-]{8,}", detail):
        if token.lower() in summary_lower:
            return True
    return False


def _public_release_summary(summary: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", summary.strip())
    public_sentences = []
    for sentence in sentences:
        normalized = sentence.lower()
        if any(marker in normalized for marker in INTERNAL_RELEASE_DETAIL_MARKERS):
            continue
        if sentence:
            public_sentences.append(sentence)
    if public_sentences:
        return " ".join(public_sentences)
    return summary


def render_telegram_html(
    release: Release,
    post: ModelPost,
    channel_footer: str = "Release notes",
    max_length: int = MAX_TELEGRAM_TEXT_LENGTH,
) -> str:
    html_text = _render(release, post, channel_footer)
    if len(html_text) <= max_length:
        return html_text

    shortened = ModelPost(
        title=post.title[:100].rstrip(),
        summary=post.summary[:700].rstrip(),
        details=tuple(detail[:260].rstrip() for detail in post.details[:2]),
        note=post.note[:180].rstrip(),
    )
    html_text = _render(release, shortened, channel_footer)
    if len(html_text) <= max_length:
        return html_text

    shortest = ModelPost(
        title=post.title[:80].rstrip(),
        summary=post.summary[:500].rstrip(),
        details=(),
        note="",
    )
    html_text = _render(release, shortest, channel_footer)
    if len(html_text) <= max_length:
        return html_text

    return html_text[: max_length - 20] + "\n..."


def render_generic_telegram_html(
    post: ModelPost,
    footer_label: str = "",
    footer_url: str = "",
    max_length: int = MAX_TELEGRAM_TEXT_LENGTH,
) -> str:
    lines = [
        f"<b>{_escape(post.title)}</b>",
        "",
        _escape(post.summary),
    ]
    if post.details:
        lines.append("")
        for detail in post.details[:4]:
            lines.append(f"- {_escape(detail)}")
    if post.note:
        lines.append("")
        lines.append(f"<i>{_escape(post.note)}</i>")
    if footer_label and footer_url:
        lines.append("")
        lines.append(f"<a href=\"{_escape(footer_url)}\">{_escape(footer_label)}</a>")
    html_text = "\n".join(lines)
    if len(html_text) <= max_length:
        return html_text

    shortened = ModelPost(
        title=post.title[:100].rstrip(),
        summary=post.summary[:700].rstrip(),
        details=tuple(detail[:260].rstrip() for detail in post.details[:2]),
        note=post.note[:180].rstrip(),
    )
    lines = [
        f"<b>{_escape(shortened.title)}</b>",
        "",
        _escape(shortened.summary),
    ]
    if shortened.details:
        lines.append("")
        for detail in shortened.details:
            lines.append(f"- {_escape(detail)}")
    if shortened.note:
        lines.append("")
        lines.append(f"<i>{_escape(shortened.note)}</i>")
    if footer_label and footer_url:
        lines.append("")
        lines.append(f"<a href=\"{_escape(footer_url)}\">{_escape(footer_label)}</a>")
    html_text = "\n".join(lines)
    if len(html_text) <= max_length:
        return html_text
    return html_text[: max_length - 20] + "\n..."
