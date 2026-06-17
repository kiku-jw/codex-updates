from __future__ import annotations

import json
import urllib.error
import urllib.request

from codex_updates.rich import validate_rich_html


class TelegramClient:
    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        mirror_chat_ids: tuple[str, ...],
        timeout_seconds: int,
        disable_link_preview: bool,
    ):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.mirror_chat_ids = mirror_chat_ids
        self.timeout_seconds = timeout_seconds
        self.disable_link_preview = disable_link_preview

    def send_message(self, text: str) -> dict:
        return self.send_message_to_chat_ids(text, (*self.mirror_chat_ids, self.chat_id))

    def send_message_to_chat_ids(self, text: str, chat_ids: tuple[str, ...]) -> dict:
        if not self.bot_token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is required to send messages")
        if not chat_ids:
            raise RuntimeError("At least one Telegram chat id is required")

        results = []
        for chat_id in chat_ids:
            results.append(self._send_message_to_chat(chat_id, text))
        return {"ok": True, "sent_count": len(results), "results": results}

    def send_rich_message(self, html: str) -> dict:
        return self.send_rich_message_to_chat_ids(html, (*self.mirror_chat_ids, self.chat_id))

    def send_rich_message_to_chat_ids(self, html: str, chat_ids: tuple[str, ...]) -> dict:
        if not self.bot_token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is required to send messages")
        if not chat_ids:
            raise RuntimeError("At least one Telegram chat id is required")
        validate_rich_html(html)

        results = []
        for chat_id in chat_ids:
            results.append(self._send_rich_message_to_chat(chat_id, html))
        return {"ok": True, "sent_count": len(results), "results": results}

    def _send_message_to_chat(self, chat_id: str, text: str) -> dict:
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": self.disable_link_preview},
        }
        body = json.dumps(payload).encode("utf-8")
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "codex-updates-telegram-poller",
            },
            method="POST",
        )
        try:
            response = urllib.request.urlopen(request, timeout=self.timeout_seconds)
        except urllib.error.HTTPError as error:
            raw_error = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram sendMessage failed HTTP {error.code}: {raw_error}") from error
        try:
            raw_body = response.read().decode("utf-8")
        finally:
            response.close()
        data = json.loads(raw_body)
        if not data.get("ok"):
            raise RuntimeError(f"Telegram sendMessage failed: {data}")
        return data

    def _send_rich_message_to_chat(self, chat_id: str, html: str) -> dict:
        payload = {
            "chat_id": chat_id,
            "rich_message": {"html": html},
        }
        body = json.dumps(payload).encode("utf-8")
        url = f"https://api.telegram.org/bot{self.bot_token}/sendRichMessage"
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "codex-updates-telegram-poller",
            },
            method="POST",
        )
        try:
            response = urllib.request.urlopen(request, timeout=self.timeout_seconds)
        except urllib.error.HTTPError as error:
            raw_error = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram sendRichMessage failed HTTP {error.code}: {raw_error}") from error
        try:
            raw_body = response.read().decode("utf-8")
        finally:
            response.close()
        data = json.loads(raw_body)
        if not data.get("ok"):
            raise RuntimeError(f"Telegram sendRichMessage failed: {data}")
        return data
