from __future__ import annotations

from dataclasses import dataclass
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from codex_updates.github import Release


@dataclass(frozen=True)
class CommitSummary:
    sha: str
    message: str
    author: str


@dataclass(frozen=True)
class CompareContext:
    previous_tag: str
    current_tag: str
    compare_url: str
    status: str
    ahead_by: int
    total_commits: int
    commits: tuple[CommitSummary, ...]
    pr_numbers: tuple[int, ...]
    changed_areas: tuple[str, ...]


@dataclass(frozen=True)
class InterestAssessment:
    score: int
    should_skip: bool
    angles: tuple[str, ...]
    practical_items: tuple[str, ...]
    penalties: tuple[str, ...]
    skip_reason: str


PRACTICAL_PATTERNS = (
    ("usage/context visibility", ("usage", "token", "context remaining", "context window", "budget")),
    ("goal workflow", ("/goal", "goal objective", "goal routing", "goal lifecycle")),
    ("import/migration workflow", ("/import", "import", "claude code")),
    ("session cleanup", ("delete", "thread/delete", "/delete")),
    ("integrations", ("mcp", "plugin", "plugins", "skills", "marketplace")),
    ("auth/provider setup", ("auth", "oauth", "bedrock", "api key", "credential")),
    ("terminal control", ("shell", "command", "interruptible", "ctrl-c", "exec")),
    ("platform/install", ("linux", "windows", "installer", "winget", "macos", "release artifacts")),
    ("privacy/security", ("sensitive", "privacy", "security", "permission", "trust")),
    ("developer experience", ("lsp", "diff", "approval", "mentions", "@")),
)

LOW_SIGNAL_PATTERNS = (
    "release ",
    "use expect in integration tests",
    "integration tests",
    "nextest",
    "ci",
    "cargo.lock",
    "bazel/rules/testing",
    ".github/workflows",
)


def compare_from_github(previous_tag: str, current_tag: str, payload: dict) -> CompareContext:
    commits = []
    pr_numbers = []
    for item in payload.get("commits") or []:
        if not isinstance(item, dict):
            continue
        commit = item.get("commit") or {}
        message = str(commit.get("message") or "").splitlines()[0].strip()
        if not message:
            continue
        sha = str(item.get("sha") or "")[:8]
        author_data = commit.get("author") or {}
        author = str(author_data.get("name") or "")
        commits.append(CommitSummary(sha=sha, message=message, author=author))
        for match in re.findall(r"#(\d+)", message):
            number = int(match)
            if number not in pr_numbers:
                pr_numbers.append(number)

    changed_areas = []
    for item in payload.get("files") or []:
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename") or "")
        area = changed_area(filename)
        if area and area not in changed_areas:
            changed_areas.append(area)

    return CompareContext(
        previous_tag=previous_tag,
        current_tag=current_tag,
        compare_url=str(payload.get("html_url") or ""),
        status=str(payload.get("status") or ""),
        ahead_by=_int_value(payload.get("ahead_by")),
        total_commits=_int_value(payload.get("total_commits") or len(commits)),
        commits=tuple(commits[:20]),
        pr_numbers=tuple(pr_numbers[:20]),
        changed_areas=tuple(changed_areas[:20]),
    )


def changed_area(filename: str) -> str:
    if not filename:
        return ""
    parts = filename.split("/")
    if filename.startswith(".github/") and len(parts) >= 2:
        return "/".join(parts[:2])
    if len(parts) >= 2:
        return "/".join(parts[:2])
    return parts[0]


def assess_interest(
    release: "Release",
    context: CompareContext | None = None,
    min_score: int = 3,
) -> InterestAssessment:
    text_parts = [release.title, release.body]
    if context:
        text_parts.extend(commit.message for commit in context.commits)
        text_parts.extend(context.changed_areas)
    text = "\n".join(text_parts).lower()

    score = 0
    angles = []
    practical_items = []
    penalties = []

    if "## new features" in text or "new features" in text:
        score += 3
        practical_items.append("release notes include new features")
    if "## bug fixes" in text and "## new features" in text:
        score += 1

    for angle, patterns in PRACTICAL_PATTERNS:
        if any(pattern in text for pattern in patterns):
            if angle not in angles:
                angles.append(angle)
                score += 2

    if context:
        user_commits = [
            commit.message
            for commit in context.commits
            if not is_low_signal_text(commit.message)
        ]
        practical_items.extend(user_commits[:5])
        if user_commits:
            score += min(3, len(user_commits))
        if context.compare_url:
            practical_items.append(f"compare: {context.compare_url}")

    low_signal_count = 0
    if context:
        low_signal_count += sum(1 for commit in context.commits if is_low_signal_text(commit.message))
        low_signal_count += sum(1 for area in context.changed_areas if is_low_signal_text(area))
    release_body = release.body.strip().lower()
    if release_body.startswith("release ") and len(release_body) < 80:
        low_signal_count += 2

    if low_signal_count:
        penalty = min(4, low_signal_count)
        score -= penalty
        penalties.append(f"low-signal maintenance/test/release-only evidence: -{penalty}")

    if release.prerelease and score <= min_score:
        score -= 1
        penalties.append("alpha needs a clearer practical hook: -1")

    score = max(0, score)
    should_skip = score < min_score
    skip_reason = ""
    if should_skip:
        skip_reason = f"low practical signal: score {score} below {min_score}"

    return InterestAssessment(
        score=score,
        should_skip=should_skip,
        angles=tuple(angles[:6]),
        practical_items=tuple(practical_items[:8]),
        penalties=tuple(penalties),
        skip_reason=skip_reason,
    )


def is_low_signal_text(text: str) -> bool:
    normalized = text.strip().lower()
    if not normalized:
        return True
    if normalized.startswith("release "):
        return True
    return any(pattern in normalized for pattern in LOW_SIGNAL_PATTERNS)


def _int_value(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
