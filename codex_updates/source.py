from __future__ import annotations

import json


def build_source_prompt(url: str, text: str, max_chars: int = 6000) -> str:
    clipped = text.strip()
    if len(clipped) > max_chars:
        clipped = clipped[:max_chars] + "\n\n[Source text truncated for prompt size.]"
    payload = {
        "source_url": url,
        "source_text": clipped,
        "editorial_rules": [
            "Write in Russian.",
            "Do not repost the source verbatim.",
            "Summarize why this is useful for people following Codex.",
            "Give attribution through the source link, not by pretending this is original reporting.",
            "Keep it short: one paragraph and 2-3 practical bullets.",
            "Do not infer specific features, APIs, tools, protocols, model names, or commands from the URL, channel name, or general context.",
            "If the source text is vague, write a vague but honest draft instead of inventing concrete details.",
            "Every concrete technical noun in the output must appear in source_text.",
            "Return strict JSON with title, summary, details, note.",
        ],
    }
    return (
        "Turn this community source into a short attributed Telegram draft for a Codex updates channel. "
        "Use only the supplied source text and URL. Return strict JSON only.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
