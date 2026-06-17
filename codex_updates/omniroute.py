from __future__ import annotations

import json
import urllib.request

from codex_updates.digest import build_digest_prompt
from codex_updates.github import Release
from codex_updates.post import ModelPost, parse_model_post
from codex_updates.prompt import SYSTEM_PROMPT, build_user_prompt
from codex_updates.source import build_source_prompt
from codex_updates.enrichment import CompareContext, InterestAssessment


class OmniRouteClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: int,
        max_release_body_chars: int,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_release_body_chars = max_release_body_chars

    def generate(
        self,
        release: Release,
        enrichment: CompareContext | None = None,
        assessment: InterestAssessment | None = None,
    ) -> ModelPost:
        content = self._chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": build_user_prompt(
                        release,
                        self.max_release_body_chars,
                        enrichment,
                        assessment,
                    ),
                },
            ]
        )
        return parse_model_post(content)

    def generate_digest(self, items) -> ModelPost:
        content = self._chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_digest_prompt(items)},
            ]
        )
        return parse_model_post(content)

    def generate_source(self, url: str, text: str) -> ModelPost:
        content = self._chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_source_prompt(url, text)},
            ]
        )
        return parse_model_post(content)

    def _chat(self, messages: list[dict[str, str]]) -> str:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.6,
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "codex-updates-telegram-poller",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        response = urllib.request.urlopen(request, timeout=self.timeout_seconds)
        try:
            raw_body = response.read().decode("utf-8")
        finally:
            response.close()

        data = json.loads(raw_body)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("OmniRoute response did not contain choices")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("OmniRoute response did not contain message content")
        return content
