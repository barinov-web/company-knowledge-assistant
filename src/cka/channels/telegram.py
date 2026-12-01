"""Telegram adapter: long polling with the Bot API over plain HTTPS (no extra library).

Run locally: put TELEGRAM_BOT_TOKEN in .env and your Telegram user id in config/users.toml, then
`cka telegram`. Long polling needs no public URL. Bot API methods used: getUpdates (offset, timeout),
sendMessage (chat_id, text, reply_markup.inline_keyboard), answerCallbackQuery.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Callable

from . import ChannelReply, ChannelService, plain_text

API = "https://api.telegram.org/bot{token}/{method}"


def http_post(url: str, payload: dict, timeout: float = 40) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed Telegram API host
        return json.loads(r.read())


def to_telegram(chat_id: int, reply: ChannelReply) -> dict:
    msg = {"chat_id": chat_id, "text": plain_text(reply)[:4096]}
    if reply.buttons:
        msg["reply_markup"] = {"inline_keyboard": [[{"text": label, "callback_data": action}
                                                    for label, action in reply.buttons]]}
    return msg


class TelegramBot:
    def __init__(self, token: str, service: ChannelService, post: Callable[[str, dict], dict] = http_post):
        self.token, self.service, self.post = token, service, post
        self.offset = 0

    def call(self, method: str, payload: dict) -> dict:
        return self.post(API.format(token=self.token, method=method), payload)

    def handle_update(self, upd: dict) -> None:
        if "message" in upd and upd["message"].get("text"):
            m = upd["message"]
            reply = self.service.reply("telegram", str(m["from"]["id"]), m["text"])
            self.call("sendMessage", to_telegram(m["chat"]["id"], reply))
        elif "callback_query" in upd:
            cq = upd["callback_query"]
            note = self.service.feedback("telegram", str(cq["from"]["id"]), cq.get("data", ""))
            self.call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": note[:200]})

    def poll_once(self, timeout: int = 30) -> int:
        res = self.call("getUpdates", {"offset": self.offset, "timeout": timeout,
                                       "allowed_updates": ["message", "callback_query"]})
        updates = res.get("result", [])
        for upd in updates:
            self.offset = upd["update_id"] + 1
            self.handle_update(upd)
        return len(updates)

    def run_forever(self) -> None:  # pragma: no cover - network loop
        print("Telegram bot is polling. Ctrl+C to stop.")
        while True:
            self.poll_once()
