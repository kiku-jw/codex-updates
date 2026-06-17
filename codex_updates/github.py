from __future__ import annotations

from dataclasses import dataclass
import json
import urllib.parse
import urllib.request

from codex_updates.enrichment import CompareContext, compare_from_github


@dataclass(frozen=True)
class Release:
    identifier: str
    tag_name: str
    title: str
    body: str
    html_url: str
    published_at: str
    prerelease: bool
    draft: bool
    asset_names: tuple[str, ...]


def release_from_github(payload: dict) -> Release:
    assets = []
    for asset in payload.get("assets") or []:
        name = asset.get("name")
        if isinstance(name, str) and name:
            assets.append(name)

    identifier = str(payload.get("id", payload.get("node_id", payload.get("tag_name", ""))))
    tag_name = str(payload.get("tag_name", ""))
    title = str(payload.get("name") or tag_name)
    body = str(payload.get("body") or "")
    html_url = str(payload.get("html_url") or "")
    published_at = str(payload.get("published_at") or payload.get("created_at") or "")

    return Release(
        identifier=identifier,
        tag_name=tag_name,
        title=title,
        body=body,
        html_url=html_url,
        published_at=published_at,
        prerelease=bool(payload.get("prerelease")),
        draft=bool(payload.get("draft")),
        asset_names=tuple(assets),
    )


def filter_postable_releases(releases: list[Release], include_prereleases: bool) -> list[Release]:
    postable = []
    for release in releases:
        if release.draft:
            continue
        if release.prerelease and not include_prereleases:
            continue
        postable.append(release)
    return sorted(postable, key=lambda release: release.published_at)


class GitHubClient:
    def __init__(self, owner: str, repo: str, token: str, per_page: int, timeout_seconds: int):
        self.owner = owner
        self.repo = repo
        self.token = token
        self.per_page = per_page
        self.timeout_seconds = timeout_seconds

    def fetch_releases(self) -> list[Release]:
        safe_owner = urllib.parse.quote(self.owner, safe="")
        safe_repo = urllib.parse.quote(self.repo, safe="")
        url = (
            f"https://api.github.com/repos/{safe_owner}/{safe_repo}/releases"
            f"?per_page={self.per_page}"
        )
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "codex-updates-telegram-poller",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        request = urllib.request.Request(url, headers=headers, method="GET")
        response = urllib.request.urlopen(request, timeout=self.timeout_seconds)
        try:
            raw_body = response.read().decode("utf-8")
        finally:
            response.close()

        payload = json.loads(raw_body)
        if not isinstance(payload, list):
            raise RuntimeError("GitHub releases response was not a list")
        return [release_from_github(item) for item in payload if isinstance(item, dict)]

    def fetch_compare(self, previous_tag: str, current_tag: str) -> CompareContext:
        safe_owner = urllib.parse.quote(self.owner, safe="")
        safe_repo = urllib.parse.quote(self.repo, safe="")
        safe_previous = urllib.parse.quote(previous_tag, safe="")
        safe_current = urllib.parse.quote(current_tag, safe="")
        url = (
            f"https://api.github.com/repos/{safe_owner}/{safe_repo}/compare/"
            f"{safe_previous}...{safe_current}"
        )
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "codex-updates-telegram-poller",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        request = urllib.request.Request(url, headers=headers, method="GET")
        response = urllib.request.urlopen(request, timeout=self.timeout_seconds)
        try:
            raw_body = response.read().decode("utf-8")
        finally:
            response.close()

        payload = json.loads(raw_body)
        if not isinstance(payload, dict):
            raise RuntimeError("GitHub compare response was not an object")
        return compare_from_github(previous_tag, current_tag, payload)
