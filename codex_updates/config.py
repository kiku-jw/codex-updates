from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class Config:
    github_owner: str
    github_repo: str
    github_token: str
    include_prereleases: bool
    github_per_page: int
    max_releases_per_check: int
    state_db_path: Path
    post_on_first_run: bool
    poll_interval_seconds: int
    omniroute_base_url: str
    omniroute_api_key: str
    omniroute_model: str
    request_timeout_seconds: int
    max_release_body_chars: int
    min_interest_score: int
    enable_compare_enrichment: bool
    auto_publish_mode: str
    telegram_bot_token: str
    telegram_chat_id: str
    telegram_mirror_chat_ids: tuple[str, ...]
    telegram_disable_link_preview: bool


def load_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    text = path.read_text(encoding="utf-8")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_value = value.strip()
        if len(clean_value) >= 2 and clean_value[0] == clean_value[-1] and clean_value[0] in ("'", '"'):
            clean_value = clean_value[1:-1]
        values[clean_key] = clean_value
    return values


def load_config(env_file: str | Path = ".env") -> Config:
    env_path = Path(env_file)
    file_values = load_env_file(env_path)

    def get(name: str, default: str = "") -> str:
        return os.environ.get(name, file_values.get(name, default))

    def get_bool(name: str, default: bool) -> bool:
        raw = get(name, "true" if default else "false").strip().lower()
        return raw in ("1", "true", "yes", "y", "on")

    def get_int(name: str, default: int) -> int:
        raw = get(name, str(default)).strip()
        try:
            return int(raw)
        except ValueError:
            return default

    def get_list(name: str) -> tuple[str, ...]:
        raw = get(name).strip()
        if not raw:
            return ()
        values = []
        for item in raw.split(","):
            value = item.strip()
            if value:
                values.append(value)
        return tuple(values)

    return Config(
        github_owner=get("GITHUB_OWNER", "openai"),
        github_repo=get("GITHUB_REPO", "codex"),
        github_token=get("GITHUB_TOKEN"),
        include_prereleases=get_bool("INCLUDE_PRERELEASES", True),
        github_per_page=get_int("GITHUB_PER_PAGE", 30),
        max_releases_per_check=get_int("MAX_RELEASES_PER_CHECK", 3),
        state_db_path=Path(get("STATE_DB_PATH", "data/state.sqlite3")),
        post_on_first_run=get_bool("POST_ON_FIRST_RUN", False),
        poll_interval_seconds=get_int("POLL_INTERVAL_SECONDS", 900),
        omniroute_base_url=get("OMNIROUTE_BASE_URL", "http://localhost:20128/v1"),
        omniroute_api_key=get("OMNIROUTE_API_KEY"),
        omniroute_model=get("OMNIROUTE_MODEL", "grok-composer/composer-2.5"),
        request_timeout_seconds=get_int("REQUEST_TIMEOUT_SECONDS", 90),
        max_release_body_chars=get_int("MAX_RELEASE_BODY_CHARS", 6000),
        min_interest_score=get_int("MIN_INTEREST_SCORE", 3),
        enable_compare_enrichment=get_bool("ENABLE_COMPARE_ENRICHMENT", True),
        auto_publish_mode=get("AUTO_PUBLISH_MODE", "public"),
        telegram_bot_token=get("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=get("TELEGRAM_CHAT_ID", "@codex_updates"),
        telegram_mirror_chat_ids=get_list("TELEGRAM_MIRROR_CHAT_IDS"),
        telegram_disable_link_preview=get_bool("TELEGRAM_DISABLE_LINK_PREVIEW", False),
    )
