"""Microsoft Teams adapter on the Microsoft 365 Agents SDK for Python (successor of the Bot Framework SDK,
which Microsoft archived; checked 2026-12-01).

Packages: microsoft-agents-hosting-aiohttp, microsoft-agents-authentication-msal (1.10.0).
Config (.env): CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID / CLIENTSECRET / TENANTID.
The role comes from the sender's Entra ID object id: `activity.from_property.aad_object_id`
(in production: Entra ID group membership instead of config/users.toml).

Tested on mocks: a real run needs a Microsoft 365 tenant and an Azure Bot registration.
"""

from __future__ import annotations

from . import ChannelReply, ChannelService


def user_id_of(activity) -> str:
    frm = getattr(activity, "from_property", None)
    return str(getattr(frm, "aad_object_id", None) or getattr(frm, "id", ""))


def to_markdown(reply: ChannelReply) -> str:
    parts = []
    if reply.disclosure:
        parts.append(f"_ℹ️ {reply.disclosure}_")
    parts.append(reply.text)
    if reply.sources:
        parts.append("\n".join(f"- 📄 **{s.label}**: „{s.quote}”" for s in reply.sources[:3]))
    if reply.status:
        parts.append(f"→ {reply.status}")
    return "\n\n".join(parts)


def to_adaptive_card(reply: ChannelReply) -> dict:
    body = []
    if reply.disclosure:
        body.append({"type": "TextBlock", "text": reply.disclosure, "isSubtle": True, "wrap": True, "size": "Small"})
    body.append({"type": "TextBlock", "text": reply.text, "wrap": True})
    for s in reply.sources[:3]:
        body.append({"type": "TextBlock", "text": f"📄 {s.label}\n„{s.quote}”", "wrap": True, "size": "Small",
                     "isSubtle": True})
    if reply.status:
        body.append({"type": "TextBlock", "text": "→ " + reply.status, "wrap": True, "weight": "Bolder"})
    card = {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.5", "body": body}
    if reply.buttons:
        card["actions"] = [{"type": "Action.Submit", "title": label, "data": {"cka": action}}
                           for label, action in reply.buttons]
    return card


async def handle_turn(service: ChannelService, context) -> None:
    """Body of the `message` activity handler. `context` is the SDK's TurnContext."""
    act = context.activity
    uid = user_id_of(act)
    value = getattr(act, "value", None)
    if isinstance(value, dict) and "cka" in value:  # a button on an earlier card
        note = service.feedback("teams", uid, value["cka"])
        if note:
            await context.send_activity(note)
        return
    if not getattr(act, "text", None):
        return
    reply = service.reply("teams", uid, act.text)
    await context.send_activity(card_activity(reply))


def card_activity(reply: ChannelReply):
    """The reply as an Adaptive Card (so the feedback buttons work). With the Agents SDK installed this is
    `MessageFactory.attachment(CardFactory.adaptive_card(card))`; without it (unit tests) the same
    activity as a plain dict."""
    card = to_adaptive_card(reply)
    try:
        from microsoft_agents.hosting.core import CardFactory, MessageFactory
    except ImportError:
        return {"type": "message", "text": to_markdown(reply),
                "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}
    return MessageFactory.attachment(CardFactory.adaptive_card(card))


def build_agent_app(service: ChannelService):  # pragma: no cover - needs the Agents SDK and a tenant
    from os import environ

    from microsoft_agents.activity import load_configuration_from_env
    from microsoft_agents.authentication.msal import MsalConnectionManager
    from microsoft_agents.hosting.aiohttp import CloudAdapter
    from microsoft_agents.hosting.core import AgentApplication, Authorization, MemoryStorage, TurnContext, TurnState

    config = load_configuration_from_env(environ)
    storage = MemoryStorage()
    connections = MsalConnectionManager(**config)
    adapter = CloudAdapter(connection_manager=connections)
    app = AgentApplication[TurnState](storage=storage, adapter=adapter,
                                      authorization=Authorization(storage, connections, **config), **config)

    @app.activity("message")
    async def on_message(context: TurnContext, _state: TurnState):
        await handle_turn(service, context)

    return app
