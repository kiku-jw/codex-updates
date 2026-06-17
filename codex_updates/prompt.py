from __future__ import annotations

import json

from codex_updates.enrichment import CompareContext, InterestAssessment
from codex_updates.github import Release


SYSTEM_PROMPT = """You write Telegram channel posts about OpenAI Codex releases.

Audience: developers who use Codex or follow coding agents, but do not want raw changelog paste.

Write in Russian. Sound like a sharp developer explaining the update to another developer in chat. Human, concrete, and short. No hype, no cringe, no marketing voice, no fake excitement, no emoji, no filler.

Use only facts from the release payload. Do not invent benchmarks, impact, release dates, missing details, or personal opinions. If a release is prerelease or alpha, say that plainly and lower the confidence.

Do not write a changelog dump. Do not produce a wall of text. Pick one main idea and 1-2 useful details. If there is only one useful detail, stop there.

Write for immediate understanding:
- Explain "why should I care at work?" before naming implementation details.
- Translate internal English jargon into normal Russian when possible.
- Keep exact English only for real commands, tool names, protocol names, or labels a developer would search for.
- Avoid phrases like "в текущей установке", "с учётом capability", "retained thread environments", "продакшен-воркфлоу", and other dry implementation language.
- Avoid internal maintenance details such as warm cache, backoff, registry retries, app-server plumbing, CI, tests, release scripts, unless the payload clearly says what the user can do with it.
- Do not mention "empty release notes"; just write a smaller post from the useful compare facts.
- Do not start with rhetorical questions such as "Устали...?" or "Хотите...?".
- If the release is too thin, write a tiny post, not a stretched one.

Return strict JSON only, without markdown fences:
{
  "title": "short natural title, 5-10 words, about the useful change; do not repeat Codex, the tag, or the version number",
  "summary": "1 short paragraph, 1-2 sentences, 180-320 characters total",
  "details": ["1-2 short bullets, up to 130 characters each, both practical; use 1 if only 1 is genuinely useful"],
  "note": "optional caution or context, up to 120 characters, empty string if not needed"
}

Avoid raw markdown. Avoid Telegram formatting. Avoid links; the publishing code will add the release link. Do not mention internal-only refactors unless they directly change how a developer uses Codex."""


def build_user_prompt(
    release: Release,
    max_body_chars: int,
    enrichment: CompareContext | None = None,
    assessment: InterestAssessment | None = None,
) -> str:
    body = release.body
    if len(body) > max_body_chars:
        body = body[:max_body_chars] + "\n\n[Release notes truncated for prompt size.]"

    payload = {
        "tag_name": release.tag_name,
        "title": release.title,
        "published_at": release.published_at,
        "prerelease": release.prerelease,
        "draft": release.draft,
        "release_url": release.html_url,
        "asset_count": len(release.asset_names),
        "asset_name_sample": list(release.asset_names[:8]),
        "release_notes": body,
        "editorial_brief": {
            "goal": "Write a compact human Telegram post about practical work. One main idea, 1-2 useful details, no dry release-audit voice. Do not invent facts.",
            "shape": "Use 1-2 short bullets. Use 1 bullet when a second would be internal filler.",
            "avoid": [
                "Do not write a changelog dump.",
                "Do not list every fix.",
                "Do not pad with generic excitement.",
                "Do not claim a user-facing impact unless the facts support it.",
                "Do not keep internal English terms when normal Russian is clearer.",
                "Do not write more just because the compare payload has many commits.",
                "Do not mention cache warming, backoff, registry retries, app-server plumbing, CI, tests, or release scripts unless user action is clear.",
                "Do not say release notes are empty.",
                "Do not use rhetorical questions.",
            ],
            "prefer": [
                "what a working developer can use immediately",
                "workflow changes",
                "new commands or visible controls",
                "auth/setup/install changes",
                "context, token, file, shell, MCP, plugin, or privacy improvements",
            ],
        },
    }
    if enrichment:
        payload["github_compare"] = {
            "previous_tag": enrichment.previous_tag,
            "current_tag": enrichment.current_tag,
            "compare_url": enrichment.compare_url,
            "status": enrichment.status,
            "ahead_by": enrichment.ahead_by,
            "total_commits": enrichment.total_commits,
            "commit_headlines": [commit.message for commit in enrichment.commits[:6]],
            "pr_numbers": list(enrichment.pr_numbers[:6]),
            "changed_areas": list(enrichment.changed_areas[:6]),
        }
    if assessment:
        payload["interest_assessment"] = {
            "score": assessment.score,
            "angles": list(assessment.angles),
            "practical_items": list(assessment.practical_items[:5]),
            "penalties": list(assessment.penalties),
        }

    return (
        "Turn this GitHub release into one Telegram channel post.\n"
        "Remember: write Russian copy, return strict JSON, focus on one practical point, keep it short, and Do not invent facts.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
