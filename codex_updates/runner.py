from __future__ import annotations

from dataclasses import dataclass
import time

from codex_updates.config import Config
from codex_updates.enrichment import CompareContext, InterestAssessment, assess_interest
from codex_updates.github import GitHubClient, Release, filter_postable_releases
from codex_updates.health import build_health_report, render_health_report
from codex_updates.omniroute import OmniRouteClient
from codex_updates.post import ModelPost, coerce_model_post, fallback_post, render_generic_telegram_html, render_telegram_html
from codex_updates.rich import render_rich_digest_html, render_rich_source_html
from codex_updates.state import StateStore
from codex_updates.telegram import TelegramClient


@dataclass(frozen=True)
class CheckResult:
    posted_count: int
    dry_run_count: int
    skipped_first_run_count: int
    skipped_low_interest_count: int
    generation_failed_count: int
    release_tags: tuple[str, ...]
    preview_texts: tuple[str, ...]
    skipped_low_interest_tags: tuple[str, ...] = ()
    generation_failed_tags: tuple[str, ...] = ()
    drafted_count: int = 0
    drafted_tags: tuple[str, ...] = ()
    delivery_failed_count: int = 0
    delivery_failed_tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class PublishResult:
    status: str
    release_tag: str
    text: str
    sent_count: int = 0
    draft_id: int = 0


class FallbackGenerator:
    def generate(
        self,
        release: Release,
        enrichment: CompareContext | None = None,
        assessment: InterestAssessment | None = None,
    ):
        return fallback_post(release)

    def generate_digest(self, items):
        details = []
        for release, _context, assessment in items[:4]:
            angle = ", ".join(assessment.angles[:2]) or "практический сигнал слабый"
            details.append(f"{release.tag_name}: {angle}.")
        return ModelPost(
            title="Короткий дайджест Codex",
            summary="Собрал свежие изменения Codex в безопасный черновик без Composer.",
            details=tuple(details or ("Свежих релизов для дайджеста не найдено.",)),
            note="Fallback draft: проверьте перед публикацией.",
        )

    def generate_source(self, url: str, text: str):
        first_line = text.strip().splitlines()[0] if text.strip() else "Источник без текста."
        return ModelPost(
            title="Сигнал из сообщества Codex",
            summary=first_line[:240],
            details=("Это черновик по вручную переданному источнику.", "Перед публикацией проверьте формулировки и ссылку."),
            note=url,
        )


class Poller:
    def __init__(self, config: Config, github_client, generator, telegram_client, state: StateStore):
        self.config = config
        self.github_client = github_client
        self.generator = generator
        self.telegram_client = telegram_client
        self.state = state

    def _postable_releases(self) -> list[Release]:
        releases = self.github_client.fetch_releases()
        return filter_postable_releases(releases, self.config.include_prereleases)

    def bootstrap(self) -> int:
        releases = self._postable_releases()
        for release in releases:
            self.state.mark_seen(release.identifier, release.tag_name)
        self.state.mark_initialized()
        return len(releases)

    def check(self, dry_run: bool = False) -> CheckResult:
        releases = self._postable_releases()

        if not self.state.is_initialized() and not self.config.post_on_first_run:
            if dry_run:
                return CheckResult(
                    posted_count=0,
                    dry_run_count=0,
                    skipped_first_run_count=len(releases),
                    skipped_low_interest_count=0,
                    generation_failed_count=0,
                    release_tags=tuple(release.tag_name for release in releases),
                    preview_texts=(),
                )
            for release in releases:
                self.state.mark_seen(release.identifier, release.tag_name)
            self.state.mark_initialized()
            return CheckResult(
                posted_count=0,
                dry_run_count=0,
                skipped_first_run_count=len(releases),
                skipped_low_interest_count=0,
                generation_failed_count=0,
                release_tags=tuple(release.tag_name for release in releases),
                preview_texts=(),
            )

        if not self.state.is_initialized():
            self.state.mark_initialized()

        unseen = []
        for release in releases:
            if not self.state.is_seen(release.identifier):
                unseen.append(release)

        selected = unseen[: self.config.max_releases_per_check]
        previews = []
        skipped_low_interest = []
        generation_failed = []
        drafted = []
        delivery_failed = []
        sent = 0
        for release in selected:
            enrichment = self._compare_for_release(releases, release)
            assessment = assess_interest(release, enrichment, self.config.min_interest_score)
            if assessment.should_skip:
                skipped_low_interest.append(release.tag_name)
                if not dry_run:
                    self.state.mark_seen(release.identifier, release.tag_name)
                continue

            try:
                model_post = coerce_model_post(self.generator.generate(release, enrichment, assessment))
            except Exception as error:
                generation_failed.append(release.tag_name)
                print(f"generation_failed release={release.tag_name} error={error}", flush=True)
                continue
            text = render_telegram_html(release, model_post)
            if dry_run:
                previews.append(text)
                continue
            if self.config.auto_publish_mode == "private_draft":
                try:
                    self._send_private_release_draft(
                        release,
                        text,
                        event_type="auto_draft_sent",
                    )
                except Exception as error:
                    delivery_failed.append(release.tag_name)
                    print(f"delivery_failed release={release.tag_name} error={error}", flush=True)
                    continue
                self.state.mark_seen(release.identifier, release.tag_name)
                drafted.append(release.tag_name)
                continue
            self.telegram_client.send_message(text)
            self.state.mark_seen(release.identifier, release.tag_name)
            sent += 1

        return CheckResult(
            posted_count=sent,
            dry_run_count=len(previews),
            skipped_first_run_count=0,
            skipped_low_interest_count=len(skipped_low_interest),
            generation_failed_count=len(generation_failed),
            release_tags=tuple(release.tag_name for release in selected),
            preview_texts=tuple(previews),
            skipped_low_interest_tags=tuple(skipped_low_interest),
            generation_failed_tags=tuple(generation_failed),
            drafted_count=len(drafted),
            drafted_tags=tuple(drafted),
            delivery_failed_count=len(delivery_failed),
            delivery_failed_tags=tuple(delivery_failed),
        )

    def preview(self, dry_run: bool = True) -> str:
        releases = self._postable_releases()
        if not releases:
            return "No matching releases found."
        release = releases[-1]
        text = self._render_release_text(releases, release, ignore_score=True)
        if not dry_run:
            self.telegram_client.send_message(text)
        return text

    def publish_release(
        self,
        *,
        tag_name: str = "",
        dry_run: bool = True,
        private_only: bool = False,
        ignore_score: bool = False,
    ) -> PublishResult:
        releases = self._postable_releases()
        release = release_by_tag(releases, tag_name) if tag_name else latest_release(releases)
        if not release:
            raise RuntimeError(f"Release not found: {tag_name or 'latest'}")

        text = self._render_release_text(releases, release, ignore_score=ignore_score)
        if dry_run:
            return PublishResult(status="dry_run", release_tag=release.tag_name, text=text)

        if private_only:
            sent_count, draft_id = self._send_private_release_draft(
                release,
                text,
                event_type="draft_sent",
            )
            return PublishResult(
                status="draft_sent",
                release_tag=release.tag_name,
                text=text,
                sent_count=sent_count,
                draft_id=draft_id,
            )

        result = self.telegram_client.send_message(text)
        self.state.mark_seen(release.identifier, release.tag_name)
        self.state.record_event(
            event_type="posted",
            release_identifier=release.identifier,
            tag_name=release.tag_name,
            destination="public+mirrors",
            detail="manual_publish",
        )
        return PublishResult(
            status="posted",
            release_tag=release.tag_name,
            text=text,
            sent_count=int(result.get("sent_count") or 0),
        )

    def publish_draft(self, draft_id: int, dry_run: bool = True) -> PublishResult:
        draft = self.state.get_draft(draft_id)
        if not draft:
            raise RuntimeError(f"Draft not found: {draft_id}")
        if draft.status == "published":
            raise RuntimeError(f"Draft is already published: {draft_id}")
        if dry_run:
            return PublishResult(
                status="dry_run",
                release_tag=draft.tag_name,
                text=draft.text,
                draft_id=draft.identifier,
            )

        result = self.telegram_client.send_message(draft.text)
        self.state.mark_draft_published(draft.identifier)
        if draft.release_identifier:
            self.state.mark_seen(draft.release_identifier, draft.tag_name)
        self.state.record_event(
            event_type="draft_published",
            release_identifier=draft.release_identifier,
            tag_name=draft.tag_name,
            destination="public+mirrors",
            detail=f"draft_id={draft.identifier}",
        )
        return PublishResult(
            status="draft_published",
            release_tag=draft.tag_name,
            text=draft.text,
            sent_count=int(result.get("sent_count") or 0),
            draft_id=draft.identifier,
        )

    def _send_private_release_draft(
        self,
        release: Release,
        text: str,
        *,
        event_type: str,
    ) -> tuple[int, int]:
        chat_ids = self.config.telegram_mirror_chat_ids
        if not chat_ids:
            raise RuntimeError("TELEGRAM_MIRROR_CHAT_IDS is required for private draft sending")
        draft_id = self.state.create_draft(
            kind="release",
            text=text,
            release_identifier=release.identifier,
            tag_name=release.tag_name,
            title=release.title,
            source_url=release.html_url,
        )
        try:
            result = self.telegram_client.send_message_to_chat_ids(
                f"<b>DRAFT #{draft_id}</b>\n\n{text}",
                chat_ids,
            )
        except Exception:
            self.state.mark_draft_failed(draft_id)
            self.state.record_event(
                event_type="draft_failed",
                release_identifier=release.identifier,
                tag_name=release.tag_name,
                destination="private",
                detail=f"draft_id={draft_id}",
            )
            raise
        self.state.record_event(
            event_type=event_type,
            release_identifier=release.identifier,
            tag_name=release.tag_name,
            destination="private",
            detail=f"draft_id={draft_id}",
        )
        return int(result.get("sent_count") or 0), draft_id

    def health(self, send_private: bool = False) -> PublishResult:
        releases = self._postable_releases()
        report = build_health_report(releases, self.state)
        text = render_health_report(report)
        if not send_private:
            return PublishResult(status="dry_run", release_tag=report.latest_tag, text=text)
        chat_ids = self.config.telegram_mirror_chat_ids
        if not chat_ids:
            raise RuntimeError("TELEGRAM_MIRROR_CHAT_IDS is required for private health reports")
        result = self.telegram_client.send_message_to_chat_ids(text, chat_ids)
        self.state.record_event(
            event_type="health_sent",
            tag_name=report.latest_tag,
            destination="private",
        )
        return PublishResult(
            status="health_sent",
            release_tag=report.latest_tag,
            text=text,
            sent_count=int(result.get("sent_count") or 0),
        )

    def digest(
        self,
        *,
        dry_run: bool = True,
        send_private: bool = False,
        limit: int = 5,
        rich: bool = False,
    ) -> PublishResult:
        releases = self._postable_releases()
        selected = releases[-limit:]
        items = []
        for release in selected:
            context = self._compare_for_release(releases, release)
            assessment = assess_interest(release, context, self.config.min_interest_score)
            items.append((release, context, assessment))
        model_post = coerce_model_post(self.generator.generate_digest(items))
        text = (
            render_rich_digest_html(
                model_post,
                footer="Codex Updates · digest",
                details_summary="Релизы в этом дайджесте",
                details_items=tuple(release.tag_name for release in selected),
            )
            if rich
            else render_generic_telegram_html(model_post)
        )
        if dry_run and not send_private:
            return PublishResult(status="dry_run", release_tag=selected[-1].tag_name if selected else "", text=text)
        chat_ids = self.config.telegram_mirror_chat_ids
        if not chat_ids:
            raise RuntimeError("TELEGRAM_MIRROR_CHAT_IDS is required for private digest sending")
        draft_id = self.state.create_draft(
            kind="digest",
            text=text,
            tag_name=selected[-1].tag_name if selected else "",
            title=model_post.title,
        )
        if rich:
            result = self.telegram_client.send_rich_message_to_chat_ids(text, chat_ids)
        else:
            result = self.telegram_client.send_message_to_chat_ids(
                f"<b>DIGEST DRAFT #{draft_id}</b>\n\n{text}",
                chat_ids,
            )
        self.state.record_event(
            event_type="digest_draft_sent",
            tag_name=selected[-1].tag_name if selected else "",
            destination="private",
            detail=f"draft_id={draft_id}",
        )
        return PublishResult(
            status="digest_draft_sent",
            release_tag=selected[-1].tag_name if selected else "",
            text=text,
            sent_count=int(result.get("sent_count") or 0),
            draft_id=draft_id,
        )

    def source_draft(
        self,
        *,
        url: str,
        text: str,
        dry_run: bool = True,
        send_private: bool = False,
        rich: bool = False,
    ) -> PublishResult:
        model_post = coerce_model_post(self.generator.generate_source(url, text))
        html_text = (
            render_rich_source_html(model_post, source_url=url)
            if rich
            else render_generic_telegram_html(model_post, footer_label="Source", footer_url=url)
        )
        if dry_run and not send_private:
            return PublishResult(status="dry_run", release_tag="", text=html_text)
        chat_ids = self.config.telegram_mirror_chat_ids
        if not chat_ids:
            raise RuntimeError("TELEGRAM_MIRROR_CHAT_IDS is required for private source drafts")
        draft_id = self.state.create_draft(
            kind="source",
            text=html_text,
            title=model_post.title,
            source_url=url,
        )
        if rich:
            result = self.telegram_client.send_rich_message_to_chat_ids(html_text, chat_ids)
        else:
            result = self.telegram_client.send_message_to_chat_ids(
                f"<b>SOURCE DRAFT #{draft_id}</b>\n\n{html_text}",
                chat_ids,
            )
        self.state.record_event(
            event_type="source_draft_sent",
            destination="private",
            detail=f"draft_id={draft_id} url={url}",
        )
        return PublishResult(
            status="source_draft_sent",
            release_tag="",
            text=html_text,
            sent_count=int(result.get("sent_count") or 0),
            draft_id=draft_id,
        )

    def _render_release_text(
        self,
        releases: list[Release],
        release: Release,
        *,
        ignore_score: bool = False,
    ) -> str:
        enrichment = self._compare_for_release(releases, release)
        assessment = assess_interest(release, enrichment, self.config.min_interest_score)
        if assessment.should_skip and not ignore_score:
            raise RuntimeError(
                f"Release {release.tag_name} is below MIN_INTEREST_SCORE: {assessment.skip_reason}"
            )
        model_post = coerce_model_post(self.generator.generate(release, enrichment, assessment))
        return render_telegram_html(release, model_post)

    def _compare_for_release(
        self,
        releases: list[Release],
        release: Release,
    ) -> CompareContext | None:
        if not self.config.enable_compare_enrichment:
            return None
        previous_release = previous_release_for(releases, release)
        if not previous_release:
            return None
        fetch_compare = getattr(self.github_client, "fetch_compare", None)
        if not fetch_compare:
            return None
        try:
            return fetch_compare(previous_release.tag_name, release.tag_name)
        except Exception as error:
            print(f"compare_enrichment_failed release={release.tag_name} error={error}", flush=True)
            return None


def build_poller(config: Config, offline_generation: bool = False) -> Poller:
    github_client = GitHubClient(
        config.github_owner,
        config.github_repo,
        config.github_token,
        config.github_per_page,
        config.request_timeout_seconds,
    )
    if offline_generation:
        generator = FallbackGenerator()
    else:
        generator = OmniRouteClient(
            config.omniroute_base_url,
            config.omniroute_api_key,
            config.omniroute_model,
            config.request_timeout_seconds,
            config.max_release_body_chars,
        )
    telegram_client = TelegramClient(
        config.telegram_bot_token,
        config.telegram_chat_id,
        config.telegram_mirror_chat_ids,
        config.request_timeout_seconds,
        config.telegram_disable_link_preview,
    )
    return Poller(config, github_client, generator, telegram_client, StateStore(config.state_db_path))


def run_forever(poller: Poller, dry_run: bool = False) -> None:
    while True:
        result = poller.check(dry_run=dry_run)
        print(
            f"posted={result.posted_count} dry_run={result.dry_run_count} "
            f"skipped_first_run={result.skipped_first_run_count} "
            f"skipped_low_interest={result.skipped_low_interest_count} "
            f"generation_failed={result.generation_failed_count} "
            f"drafted={result.drafted_count} "
            f"delivery_failed={result.delivery_failed_count} "
            f"releases={list(result.release_tags)}",
            flush=True,
        )
        time.sleep(poller.config.poll_interval_seconds)


def previous_release_for(releases: list[Release], release: Release) -> Release | None:
    ordered = filter_postable_releases(releases, include_prereleases=True)
    for index, candidate in enumerate(ordered):
        if candidate.identifier == release.identifier:
            if index == 0:
                return None
            return ordered[index - 1]
    return None


def latest_release(releases: list[Release]) -> Release | None:
    if not releases:
        return None
    return releases[-1]


def release_by_tag(releases: list[Release], tag_name: str) -> Release | None:
    for release in releases:
        if release.tag_name == tag_name:
            return release
    return None
