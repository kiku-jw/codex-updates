import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codex_updates.config import load_config
from codex_updates.telegram import TelegramClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def close(self):
        pass


class TelegramMirrorTests(unittest.TestCase):
    def test_config_parses_mirror_chat_ids(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            env_path = Path(temporary_directory) / ".env"
            env_path.write_text(
                "\n".join(
                    [
                        "TELEGRAM_CHAT_ID=@codex_updates",
                        "TELEGRAM_MIRROR_CHAT_IDS=-1001234567890, -1009876543210",
                    ]
                ),
                encoding="utf-8",
            )

            config = load_config(env_path)

            self.assertEqual(config.telegram_chat_id, "@codex_updates")
            self.assertEqual(config.telegram_mirror_chat_ids, ("-1001234567890", "-1009876543210"))

    def test_send_message_posts_to_primary_and_mirror_chats(self):
        sent_payloads = []

        def fake_urlopen(request, timeout):
            sent_payloads.append(json.loads(request.data.decode("utf-8")))
            return FakeResponse({"ok": True, "result": {"message_id": len(sent_payloads)}})

        client = TelegramClient(
            bot_token="123:abc",
            chat_id="@codex_updates",
            mirror_chat_ids=("-1001234567890",),
            timeout_seconds=5,
            disable_link_preview=False,
        )

        with patch("codex_updates.telegram.urllib.request.urlopen", side_effect=fake_urlopen):
            result = client.send_message("<b>Hello</b>")

        self.assertEqual(result["sent_count"], 2)
        self.assertEqual(
            [payload["chat_id"] for payload in sent_payloads],
            ["-1001234567890", "@codex_updates"],
        )
        self.assertTrue(all(payload["parse_mode"] == "HTML" for payload in sent_payloads))

    def test_send_message_to_chat_ids_can_target_private_only(self):
        sent_payloads = []

        def fake_urlopen(request, timeout):
            sent_payloads.append(json.loads(request.data.decode("utf-8")))
            return FakeResponse({"ok": True, "result": {"message_id": len(sent_payloads)}})

        client = TelegramClient(
            bot_token="123:abc",
            chat_id="@codex_updates",
            mirror_chat_ids=("-100private",),
            timeout_seconds=5,
            disable_link_preview=True,
        )

        with patch("codex_updates.telegram.urllib.request.urlopen", side_effect=fake_urlopen):
            result = client.send_message_to_chat_ids("<b>Draft</b>", ("-100private",))

        self.assertEqual(result["sent_count"], 1)
        self.assertEqual(sent_payloads[0]["chat_id"], "-100private")
        self.assertTrue(sent_payloads[0]["link_preview_options"]["is_disabled"])

    def test_send_rich_message_posts_input_rich_message_payload(self):
        sent_payloads = []
        sent_urls = []

        def fake_urlopen(request, timeout):
            sent_urls.append(request.full_url)
            sent_payloads.append(json.loads(request.data.decode("utf-8")))
            return FakeResponse({"ok": True, "result": {"message_id": len(sent_payloads)}})

        client = TelegramClient(
            bot_token="123:abc",
            chat_id="@codex_updates",
            mirror_chat_ids=("-100private",),
            timeout_seconds=5,
            disable_link_preview=True,
        )

        with patch("codex_updates.telegram.urllib.request.urlopen", side_effect=fake_urlopen):
            result = client.send_rich_message("<h2>Digest</h2><p>Useful update.</p>")

        self.assertEqual(result["sent_count"], 2)
        self.assertTrue(all(url.endswith("/sendRichMessage") for url in sent_urls))
        self.assertEqual([payload["chat_id"] for payload in sent_payloads], ["-100private", "@codex_updates"])
        self.assertEqual(sent_payloads[0]["rich_message"]["html"], "<h2>Digest</h2><p>Useful update.</p>")
        self.assertNotIn("parse_mode", sent_payloads[0])


if __name__ == "__main__":
    unittest.main()
