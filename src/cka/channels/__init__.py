"""Chat channels. Each adapter is thin: it turns a channel message into (user id, text), asks the
shared `ChannelService`, and turns the reply back into the channel's format.

- web chat: the demo site (static, replays saved answers)
- Telegram: live when run locally with a bot token (`cka telegram`)
- Slack (Bolt, Socket Mode) and Microsoft Teams (Microsoft 365 Agents SDK): adapters tested on mocks
"""

from __future__ import annotations

import datetime as dt
import json
import tomllib
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .. import CONFIG_DIR, ROLES, WORK_DIR
from ..assistant import AI_DISCLOSURE, Response, ask, log_entry
from ..brain import Brain
from ..guard import detect_language, mask_pii
from ..kb import KnowledgeBase

NOT_REGISTERED = {
    "pl": "Nie znam jeszcze Twojego konta. Poproś dział kadr o połączenie go z asystentem.",
    "uk": "Я ще не знаю вашого облікового запису. Попросіть відділ кадрів підключити його до асистента.",
    "en": "I don't know your account yet. Ask HR to connect it to the assistant.",
}
ACTION_LABEL = {
    "abstain": {"pl": "Brak odpowiedzi w dokumentach", "uk": "Немає відповіді в документах",
                "en": "Not in the documents"},
    "escalate": {"pl": "Przekazano do", "uk": "Передано", "en": "Passed to"},
}
BUTTONS = {
    "pl": {"helpful": "👍 Pomocne", "not_helpful": "👎 Niepomocne", "to_hr": "Przekaż do kadr"},
    "uk": {"helpful": "👍 Корисно", "not_helpful": "👎 Не допомогло", "to_hr": "Передати до відділу кадрів"},
    "en": {"helpful": "👍 Helpful", "not_helpful": "👎 Not helpful", "to_hr": "Pass to HR"},
}


@dataclass
class Source:
    label: str
    quote: str


@dataclass
class ChannelReply:
    text: str
    language: str
    action: str
    sources: list[Source] = field(default_factory=list)
    status: str = ""                 # e.g. "Passed to: HR"
    disclosure: str = ""             # AI notice, sent with the first reply to a user
    buttons: list[tuple[str, str]] = field(default_factory=list)  # (label, action id)
    ticket_id: str | None = None


class UserDirectory:
    def __init__(self, path: Path | None = None, data: dict | None = None):
        if data is None:
            p = path or CONFIG_DIR / "users.toml"
            data = tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        self.data = data

    def role(self, channel: str, user_id: str) -> str | None:
        role = self.data.get(channel, {}).get(str(user_id)) or self.data.get("default", {}).get("role") or None
        return role if role in ROLES else None


class TicketStore:
    """Tickets for HR as JSON files (a real deployment would create them in the HR/ITSM system)."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder or WORK_DIR / "tickets"

    def create(self, channel: str, user_id: str, question: str, resp: Response) -> str:
        tid = "T-" + uuid.uuid4().hex[:8]
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{tid}.json").write_text(json.dumps({
            "id": tid, "created": dt.datetime.now().isoformat(timespec="seconds"), "channel": channel,
            "user": user_id, "role": resp.role, "language": resp.language,
            "question": mask_pii(question),  # HR sees who asked from `user`; the text is masked like a log
            "action": resp.action, "category": resp.escalation.get("category"),
            "queue": resp.escalation.get("queue"),
            "sources": [c.chunk_id for c in resp.citations if c.verified], "status": "open",
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        return tid


class ChannelService:
    def __init__(self, kb: KnowledgeBase, brain: Brain, settings: dict, directory: UserDirectory | None = None,
                 tickets: TicketStore | None = None, log_path: Path | None = None):
        self.kb, self.brain, self.settings = kb, brain, settings
        self.directory = directory or UserDirectory()
        self.tickets = tickets or TicketStore()
        self.log_path = log_path or WORK_DIR / "logs" / "questions.jsonl"
        self.seen: set[tuple[str, str]] = set()
        self.last: dict[tuple[str, str], tuple[str, Response]] = {}

    def reply(self, channel: str, user_id: str, text: str) -> ChannelReply:
        lang = detect_language(text)
        role = self.directory.role(channel, user_id)
        if role is None:
            return ChannelReply(NOT_REGISTERED[lang], lang, "refuse")
        r = self.settings.get("retrieval", {})
        resp = ask(text, role, brain=self.brain, index=self.kb.index, mode=r.get("mode", "dense"),
                   top_k=r.get("top_k", 5), pool=r.get("pool", 20), min_score=r.get("min_rerank_score", 0.0),
                   routes=self.settings.get("escalation", {}))
        self._log(resp, text)
        out = ChannelReply(resp.answer, resp.language, resp.action,
                           [Source(c.label, c.quote) for c in resp.citations if c.verified])
        first = (channel, str(user_id)) not in self.seen
        self.seen.add((channel, str(user_id)))
        if first:
            out.disclosure = AI_DISCLOSURE[resp.language]
        b = BUTTONS[resp.language]
        if resp.action == "escalate":
            # a personal case: the ticket is opened right away
            out.ticket_id = self.tickets.create(channel, str(user_id), text, resp)
            queue = resp.escalation.get("queue") or "HR"
            out.status = f"{ACTION_LABEL['escalate'][resp.language]}: {queue} ({out.ticket_id})"
        else:
            # an answer or "I don't know": the employee decides whether HR should see the question
            # (the masked question is in the log either way, so gaps reach the HR report)
            out.buttons = [(b["to_hr"], "to_hr")] if resp.action == "abstain" else \
                [(b["helpful"], "helpful"), (b["not_helpful"], "not_helpful"), (b["to_hr"], "to_hr")]
            self.last[(channel, str(user_id))] = (text, resp)
        return out

    def feedback(self, channel: str, user_id: str, action: str) -> str:
        """Button press on an answer. 'to_hr' turns the last question into a ticket."""
        key = (channel, str(user_id))
        if key not in self.last:
            return ""
        text, resp = self.last[key]
        self._append({"type": "feedback", "question_id": resp.question_id, "value": action,
                      "time": dt.datetime.now().isoformat(timespec="seconds")})
        if action == "to_hr":
            tid = self.tickets.create(channel, str(user_id), text, resp)
            return f"{ACTION_LABEL['escalate'][resp.language]}: HR ({tid})"
        return "👍" if action == "helpful" else "📝"

    def _log(self, resp: Response, text: str) -> None:
        if self.settings.get("privacy", {}).get("mask_logs", True):
            self._append({"type": "question", "time": dt.datetime.now().isoformat(timespec="seconds"),
                          **log_entry(resp, text)})

    def _append(self, row: dict) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def plain_text(reply: ChannelReply, max_sources: int = 3) -> str:
    """Channel-neutral text: disclosure, answer, sources, status."""
    parts = []
    if reply.disclosure:
        parts.append("ℹ️ " + reply.disclosure)
    parts.append(reply.text)
    for s in reply.sources[:max_sources]:
        parts.append(f"📄 {s.label}\n   „{s.quote}”")
    if reply.status:
        parts.append("→ " + reply.status)
    return "\n\n".join(parts)
