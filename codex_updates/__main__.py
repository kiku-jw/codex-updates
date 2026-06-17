from __future__ import annotations

import argparse
import sys
from pathlib import Path

from codex_updates.config import load_config
from codex_updates.runner import build_poller, run_forever


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--env-file", default=".env")
    common.add_argument(
        "--offline-generation",
        action="store_true",
        help="Use deterministic fallback copy instead of OmniRoute.",
    )

    parser = argparse.ArgumentParser(prog="codex-updates")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("bootstrap", parents=[common], help="Mark current releases as seen.")

    check_parser = subparsers.add_parser("check", parents=[common], help="Check once for new releases.")
    check_parser.add_argument("--dry-run", action="store_true")

    preview_parser = subparsers.add_parser("preview", parents=[common], help="Render the latest matching release.")
    preview_parser.add_argument("--dry-run", action="store_true")

    publish_latest_parser = subparsers.add_parser(
        "publish-latest",
        parents=[common],
        help="Render or publish the latest matching release, even if it was already seen.",
    )
    publish_latest_parser.add_argument("--send", action="store_true", help="Send to Telegram. Default prints only.")
    publish_latest_parser.add_argument("--ignore-score", action="store_true")

    publish_tag_parser = subparsers.add_parser(
        "publish-tag",
        parents=[common],
        help="Render or publish a specific release tag, even if it was already seen.",
    )
    publish_tag_parser.add_argument("tag")
    publish_tag_parser.add_argument("--send", action="store_true", help="Send to Telegram. Default prints only.")
    publish_tag_parser.add_argument("--ignore-score", action="store_true")

    draft_latest_parser = subparsers.add_parser(
        "draft-latest",
        parents=[common],
        help="Render or send the latest release as a private draft.",
    )
    draft_latest_parser.add_argument("--send", action="store_true", help="Send draft to mirror/private chats. Default prints only.")
    draft_latest_parser.add_argument("--ignore-score", action="store_true")

    draft_tag_parser = subparsers.add_parser(
        "draft-tag",
        parents=[common],
        help="Render or send a release tag as a private draft.",
    )
    draft_tag_parser.add_argument("tag")
    draft_tag_parser.add_argument("--send", action="store_true", help="Send draft to mirror/private chats. Default prints only.")
    draft_tag_parser.add_argument("--ignore-score", action="store_true")

    list_drafts_parser = subparsers.add_parser("list-drafts", parents=[common], help="List stored drafts.")
    list_drafts_parser.add_argument("--limit", type=int, default=10)
    list_drafts_parser.add_argument("--status", default="")

    publish_draft_parser = subparsers.add_parser("publish-draft", parents=[common], help="Publish a stored draft.")
    publish_draft_parser.add_argument("draft_id", type=int)
    publish_draft_parser.add_argument("--send", action="store_true", help="Send to Telegram. Default prints only.")

    health_parser = subparsers.add_parser("health", parents=[common], help="Show current bot health.")
    health_parser.add_argument("--send-private", action="store_true", help="Send health report to mirror/private chats.")

    digest_parser = subparsers.add_parser("digest", parents=[common], help="Create a private no-release digest draft.")
    digest_parser.add_argument("--limit", type=int, default=5)
    digest_parser.add_argument("--send-private", action="store_true", help="Send digest draft to mirror/private chats.")
    digest_parser.add_argument("--rich", action="store_true", help="Render as Telegram Bot API Rich Message HTML.")

    source_parser = subparsers.add_parser("source-draft", parents=[common], help="Create a private draft from a manually supplied community source.")
    source_parser.add_argument("--url", required=True)
    source_text = source_parser.add_mutually_exclusive_group(required=True)
    source_text.add_argument("--text")
    source_text.add_argument("--text-file")
    source_parser.add_argument("--send-private", action="store_true", help="Send source draft to mirror/private chats.")
    source_parser.add_argument("--rich", action="store_true", help="Render as Telegram Bot API Rich Message HTML.")

    run_parser = subparsers.add_parser("run", parents=[common], help="Poll forever.")
    run_parser.add_argument("--dry-run", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.env_file)
    use_offline_generation = args.offline_generation or (
        getattr(args, "dry_run", False) and not config.omniroute_api_key
    )
    poller = build_poller(config, offline_generation=use_offline_generation)

    if args.command == "bootstrap":
        count = poller.bootstrap()
        print(f"Bootstrapped {count} releases.")
        return 0

    if args.command == "check":
        result = poller.check(dry_run=args.dry_run)
        print(
            f"posted={result.posted_count} dry_run={result.dry_run_count} "
            f"skipped_first_run={result.skipped_first_run_count} "
            f"skipped_low_interest={result.skipped_low_interest_count} "
            f"generation_failed={result.generation_failed_count} "
            f"drafted={result.drafted_count} "
            f"delivery_failed={result.delivery_failed_count}"
        )
        if result.skipped_low_interest_tags:
            print("skipped_low_interest_tags=" + ",".join(result.skipped_low_interest_tags))
        if result.generation_failed_tags:
            print("generation_failed_tags=" + ",".join(result.generation_failed_tags))
        if result.drafted_tags:
            print("drafted_tags=" + ",".join(result.drafted_tags))
        if result.delivery_failed_tags:
            print("delivery_failed_tags=" + ",".join(result.delivery_failed_tags))
        for preview in result.preview_texts:
            print("\n--- preview ---")
            print(preview)
        return 0

    if args.command == "preview":
        print(poller.preview(dry_run=args.dry_run))
        return 0

    if args.command == "publish-latest":
        result = poller.publish_release(
            dry_run=not args.send,
            ignore_score=args.ignore_score,
        )
        _print_publish_result(result)
        return 0

    if args.command == "publish-tag":
        result = poller.publish_release(
            tag_name=args.tag,
            dry_run=not args.send,
            ignore_score=args.ignore_score,
        )
        _print_publish_result(result)
        return 0

    if args.command == "draft-latest":
        result = poller.publish_release(
            dry_run=not args.send,
            private_only=True,
            ignore_score=args.ignore_score,
        )
        _print_publish_result(result)
        return 0

    if args.command == "draft-tag":
        result = poller.publish_release(
            tag_name=args.tag,
            dry_run=not args.send,
            private_only=True,
            ignore_score=args.ignore_score,
        )
        _print_publish_result(result)
        return 0

    if args.command == "list-drafts":
        drafts = poller.state.list_drafts(limit=args.limit, status=args.status)
        if not drafts:
            print("No drafts found.")
            return 0
        for draft in drafts:
            print(
                f"#{draft.identifier} status={draft.status} kind={draft.kind} "
                f"tag={draft.tag_name or '-'} created_at={draft.created_at} title={draft.title or '-'}"
            )
        return 0

    if args.command == "publish-draft":
        result = poller.publish_draft(args.draft_id, dry_run=not args.send)
        _print_publish_result(result)
        return 0

    if args.command == "health":
        result = poller.health(send_private=args.send_private)
        _print_publish_result(result)
        return 0

    if args.command == "digest":
        result = poller.digest(
            dry_run=not args.send_private,
            send_private=args.send_private,
            limit=args.limit,
            rich=args.rich,
        )
        _print_publish_result(result)
        return 0

    if args.command == "source-draft":
        source_text_value = args.text
        if args.text_file:
            source_text_value = Path(args.text_file).read_text(encoding="utf-8")
        result = poller.source_draft(
            url=args.url,
            text=source_text_value,
            dry_run=not args.send_private,
            send_private=args.send_private,
            rich=args.rich,
        )
        _print_publish_result(result)
        return 0

    if args.command == "run":
        run_forever(poller, dry_run=args.dry_run)
        return 0

    parser.error("Unknown command")
    return 2


def _print_publish_result(result) -> None:
    print(
        f"status={result.status} release={result.release_tag or '-'} "
        f"sent={result.sent_count} draft_id={result.draft_id or '-'}"
    )
    print(result.text)


if __name__ == "__main__":
    sys.exit(main())
