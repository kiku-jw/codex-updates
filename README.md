# Codex Updates Telegram Poller

Local automation for `@codex_updates`.

It reads `openai/codex` GitHub releases, asks OmniRoute `grok-composer/composer-2.5` to write a short Russian Telegram post, and publishes through `@crabkiku_bot`.

Posts are sent to `TELEGRAM_CHAT_ID` and also mirrored to every chat in `TELEGRAM_MIRROR_CHAT_IDS`.
For private Telegram channels, use the Bot API chat id form, usually `-100...`.

**[Preview locally before sending](#preview)**

[Docs](#setup) · [Examples](#preview) · [Manual publishing](#manual-publishing)

Sample output:

```text
preview: Telegram post draft rendered, no public send
```

```bash
python3 -m codex_updates preview --env-file .env --dry-run
python3 -m codex_updates draft-latest --env-file .env --send
```

Expected result: deterministic preview text or a private stored draft. Public
posting requires an explicit `--send` path and configured chat IDs.

## Setup

1. Add `@crabkiku_bot` as an administrator of `@codex_updates`.
2. Fill secrets in `.env`:

```bash
TELEGRAM_BOT_TOKEN=...
OMNIROUTE_API_KEY=...
GITHUB_TOKEN=...
```

`GITHUB_TOKEN` is optional for the public Codex repository, but it improves rate limits.

Do not commit `.env`, `data/`, `logs/`, `.agent/`, or `.omx/`.

## First Run

The default is safe:

```bash
POST_ON_FIRST_RUN=false
```

That means the first `check` marks current matching releases as seen and does not post old releases.

To initialize explicitly:

```bash
python3 -m codex_updates bootstrap --env-file .env
```

## Preview

Render the latest matching release without sending to Telegram:

```bash
python3 -m codex_updates preview --env-file .env --dry-run
```

If `OMNIROUTE_API_KEY` is empty during dry-run, the CLI uses deterministic fallback copy so the local preview still works.

## Manual Publishing

Manual commands default to preview-only. They do not send to Telegram unless a send flag is present.

Render or publish the latest seen/unseen release:

```bash
python3 -m codex_updates publish-latest --env-file .env
python3 -m codex_updates publish-latest --env-file .env --send
```

Render or publish a specific tag:

```bash
python3 -m codex_updates publish-tag rust-v0.141.0-alpha.3 --env-file .env
python3 -m codex_updates publish-tag rust-v0.141.0-alpha.3 --env-file .env --send
```

Use `--ignore-score` only when you intentionally want to publish a release that the interest filter would normally suppress.

## Private Drafts

Send release drafts to `TELEGRAM_MIRROR_CHAT_IDS` first:

```bash
python3 -m codex_updates draft-latest --env-file .env --send
python3 -m codex_updates draft-tag rust-v0.141.0-alpha.3 --env-file .env --send
```

List and publish stored drafts:

```bash
python3 -m codex_updates list-drafts --env-file .env
python3 -m codex_updates publish-draft 1 --env-file .env
python3 -m codex_updates publish-draft 1 --env-file .env --send
```

`publish-draft` uses the stored text and does not regenerate the model output.

## Health, Digest, and Sources

Health report:

```bash
python3 -m codex_updates health --env-file .env
python3 -m codex_updates health --env-file .env --send-private
```

Create a no-release digest draft from recent GitHub release/compare context:

```bash
python3 -m codex_updates digest --env-file .env
python3 -m codex_updates digest --env-file .env --send-private
python3 -m codex_updates digest --env-file .env --rich
```

Create a community source draft from manually supplied text:

```bash
python3 -m codex_updates source-draft --env-file .env \
  --url https://t.me/example/1 \
  --text "Short source text"
```

For longer source text:

```bash
python3 -m codex_updates source-draft --env-file .env \
  --url https://t.me/example/1 \
  --text-file /path/to/source.txt \
  --rich \
  --send-private
```

Source drafts should summarize and attribute. They should not repost external posts verbatim by default.

## Telegram Formatting Strategy

Short release posts intentionally use normal Bot API `sendMessage` with HTML. This keeps releases compact and avoids turning every alpha into a document.

The renderer still improves readability:

- code-like values such as `apps._default.default_tools_approval_mode`, `/goal`, and `AUTO_PUBLISH_MODE=private_draft` are rendered as inline `<code>`;
- internal plumbing details are filtered out of visible release copy;
- repeated detail bullets are dropped.

Rich Messages are reserved for structured posts:

```bash
python3 -m codex_updates digest --env-file .env --rich
python3 -m codex_updates source-draft --env-file .env --rich --url ... --text-file ...
```

Rich output uses Bot API 10.1 `sendRichMessage` markup with headings, lists, optional collapsible details, divider, and footer. It is validated locally before sending.

## Check Once

```bash
python3 -m codex_updates check --env-file .env --dry-run
python3 -m codex_updates check --env-file .env
```

Production safety mode:

```bash
AUTO_PUBLISH_MODE=private_draft
```

With this mode, automatic `check` sends new releases to the private mirror as stored drafts and marks them seen to avoid duplicate drafts. Public posting then happens through:

```bash
python3 -m codex_updates list-drafts --env-file .env
python3 -m codex_updates publish-draft <id> --env-file .env --send
```

Set `AUTO_PUBLISH_MODE=public` only when the editorial prompt is trusted enough for direct public autoposting.

## Run Forever

```bash
python3 -m codex_updates run --env-file .env
```

`POLL_INTERVAL_SECONDS` controls the loop interval.

## Editorial Filtering

The bot enriches releases with GitHub compare data before asking Composer to write the post. This gives empty alpha releases real context from commits and changed file areas.

Low-signal releases are marked as seen without posting when their practical interest score is below:

```bash
MIN_INTEREST_SCORE=3
```

The scorer favors changes people can apply in work: `/usage`, `/goal`, `/import`, delete/session cleanup, MCP, plugins, auth/provider setup, context/token visibility, files, shell commands, installs/platform support, privacy/security, and LSP/dev UX.

It penalizes pure release commits, test-only changes, CI-only changes, and generic internal fix noise.

## LaunchAgent

This workspace includes a user LaunchAgent:

```text
launchd/com.kikuai.codex-updates.plist
```

Installed path:

```text
~/Library/LaunchAgents/com.kikuai.codex-updates.plist
```

It runs:

```bash
python3 -m codex_updates check --env-file "/absolute/path/to/codex-updates/.env"
```

every 900 seconds.

Before installing, edit `launchd/com.kikuai.codex-updates.plist` and replace `/absolute/path/to/codex-updates` with the real checkout path.

Logs:

```bash
tail -f logs/launchd.out.log
tail -f logs/launchd.err.log
```

Stop/start:

```bash
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.kikuai.codex-updates.plist"
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.kikuai.codex-updates.plist"
```

## Prompt Contract

Composer receives a strict JSON-only prompt. The generated text must:

- be in Russian;
- stay specific to the release notes;
- avoid hype, filler, fake certainty, and emoji;
- mention prerelease/alpha status plainly;
- not include links because the publisher adds the release link.

The renderer escapes all model text before sending Telegram HTML.

## License

AGPL-3.0. See [LICENSE](LICENSE).

<!-- author-links:start -->
<p align="center">
  <a href="https://kikuai.dev/"><img src="https://img.shields.io/badge/Website-kikuai.dev-111827?style=for-the-badge&logo=safari&logoColor=white" alt="KikuAI website"></a>
  <a href="https://t.me/kiku_ai"><img src="https://img.shields.io/badge/Telegram-%40kiku__ai-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram @kiku_ai"></a>
  <a href="https://github.com/kiku-jw"><img src="https://img.shields.io/badge/GitHub-%40kiku--jw-181717?style=for-the-badge&logo=github&logoColor=white" alt="GitHub @kiku-jw"></a>
</p>
<p align="center">
  <sub>Follow new projects and updates from <a href="https://github.com/kiku-jw">@kiku-jw</a>.</sub>
</p>
<!-- author-links:end -->
