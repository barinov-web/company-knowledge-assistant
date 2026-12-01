"""Slack adapter (Bolt for Python, Socket Mode: no public URL needed).

Tokens: SLACK_BOT_TOKEN (xoxb-…) and SLACK_APP_TOKEN (xapp-…, connections:write).
Bot scopes for direct messages: im:history, chat:write. The sender is `event["user"]`.
Tested on mocks; `pip install slack_bolt` to run it against a workspace.
"""

from __future__ import annotations

import re

from . import ChannelReply, ChannelService

BUTTON_ACTIONS = re.compile(r"^cka_")  # the action_id of every button in to_blocks


def to_blocks(reply: ChannelReply) -> list[dict]:
    blocks = []
    if reply.disclosure:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "ℹ️ " + reply.disclosure}]})
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": reply.text[:2900]}})
    for s in reply.sources[:3]:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"📄 *{s.label}*\n„{s.quote}”"}]})
    if reply.status:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "→ " + reply.status}]})
    if reply.buttons:
        blocks.append({"type": "actions", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": label}, "action_id": f"cka_{action}",
             "value": action} for label, action in reply.buttons]})
    return blocks


def handle_message(service: ChannelService, event: dict, say) -> None:
    """Body of the `message` handler; `say` is Bolt's reply function."""
    if event.get("bot_id") or event.get("subtype") or not event.get("text"):
        return
    reply = service.reply("slack", event["user"], event["text"])
    say(text=reply.text, blocks=to_blocks(reply))


def handle_button(service: ChannelService, body: dict, say) -> None:
    action = body["actions"][0]["value"]
    note = service.feedback("slack", body["user"]["id"], action)
    if note:
        say(text=note)


def build_app(service: ChannelService, bot_token: str):  # pragma: no cover - needs slack_bolt
    from slack_bolt import App

    app = App(token=bot_token)

    @app.event("message")
    def on_message(event, say):
        handle_message(service, event, say)

    @app.action(BUTTON_ACTIONS)  # Bolt treats a compiled pattern as a regex; a plain string must match exactly
    def on_button(ack, body, say):
        ack()
        handle_button(service, body, say)

    return app


def run_socket_mode(service: ChannelService, bot_token: str, app_token: str):  # pragma: no cover
    from slack_bolt.adapter.socket_mode import SocketModeHandler

    SocketModeHandler(build_app(service, bot_token), app_token).start()
