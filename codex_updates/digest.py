from __future__ import annotations

import json

from codex_updates.enrichment import CompareContext, InterestAssessment
from codex_updates.github import Release


def build_digest_prompt(
    items: list[tuple[Release, CompareContext | None, InterestAssessment]],
) -> str:
    payload = []
    for release, context, assessment in items:
        entry = {
            "tag_name": release.tag_name,
            "title": release.title,
            "published_at": release.published_at,
            "prerelease": release.prerelease,
            "release_url": release.html_url,
            "interest_score": assessment.score,
            "angles": list(assessment.angles),
            "practical_items": list(assessment.practical_items[:5]),
        }
        if context:
            entry["compare"] = {
                "url": context.compare_url,
                "commit_headlines": [commit.message for commit in context.commits[:5]],
                "changed_areas": list(context.changed_areas[:5]),
                "pr_numbers": list(context.pr_numbers[:5]),
            }
        payload.append(entry)

    return (
        "Write a short Russian Telegram digest about recent OpenAI Codex changes. "
        "Do not write a changelog wall. Pick 3-5 practical things a working developer can try or notice. "
        "Use only facts from the payload. Return strict JSON with title, summary, details, note.\n\n"
        + json.dumps({"recent_releases": payload}, ensure_ascii=False, indent=2)
    )
