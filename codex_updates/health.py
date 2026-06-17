from __future__ import annotations

from dataclasses import dataclass

from codex_updates.github import Release
from codex_updates.state import PostEvent, StateStore


@dataclass(frozen=True)
class HealthReport:
    initialized: bool
    latest_tag: str
    latest_seen: bool
    unseen_count: int
    recent_events: tuple[PostEvent, ...]


def build_health_report(releases: list[Release], state: StateStore, recent_limit: int = 5) -> HealthReport:
    latest = releases[-1] if releases else None
    unseen_count = sum(1 for release in releases if not state.is_seen(release.identifier))
    return HealthReport(
        initialized=state.is_initialized(),
        latest_tag=latest.tag_name if latest else "",
        latest_seen=state.is_seen(latest.identifier) if latest else False,
        unseen_count=unseen_count,
        recent_events=state.recent_events(recent_limit),
    )


def render_health_report(report: HealthReport) -> str:
    lines = [
        "<b>Codex Updates health</b>",
        "",
        f"initialized={int(report.initialized)}",
        f"latest={report.latest_tag or '-'}",
        f"latest_seen={int(report.latest_seen)}",
        f"unseen_count={report.unseen_count}",
    ]
    if report.recent_events:
        lines.append("")
        lines.append("recent_events:")
        for event in report.recent_events:
            tag = event.tag_name or "-"
            detail = f" {event.detail}" if event.detail else ""
            lines.append(f"- #{event.identifier} {event.event_type} {tag} {event.destination}{detail}")
    return "\n".join(lines)
