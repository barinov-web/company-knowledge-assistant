import asyncio
from types import SimpleNamespace

from conftest import FakeBrain, answer

from cka.channels import ChannelService, TicketStore, UserDirectory
from cka.channels import slack, teams, telegram

SETTINGS = {"retrieval": {"min_rerank_score": 0.0}, "escalation": {"no_answer": "HR"}, "privacy": {"mask_logs": True}}


def service(kb, tmp_path, raw=None):
    raw = raw or answer("Masz 4 dni [S1].", "Pracownikowi przysługują 4 dni urlopu na żądanie")
    d = UserDirectory(data={"telegram": {"111": "robotnik"}, "slack": {"U1": "robotnik"},
                            "teams": {"aad-1": "robotnik"}, "default": {"role": ""}})
    return ChannelService(kb, FakeBrain(raw), SETTINGS, d, TicketStore(tmp_path / "t"), tmp_path / "log.jsonl")


def test_unknown_user_is_refused_before_any_search(kb, tmp_path):
    s = service(kb, tmp_path)
    r = s.reply("telegram", "999", "Ile dni urlopu na żądanie?")
    assert r.action == "refuse" and s.brain.calls == []


def test_first_reply_carries_the_ai_notice_then_not_again(kb, tmp_path):
    s = service(kb, tmp_path)
    assert s.reply("telegram", "111", "Ile dni urlopu na żądanie?").disclosure.startswith("Rozmawiasz z asystentem AI")
    assert s.reply("telegram", "111", "A ile dni urlopu na żądanie?").disclosure == ""


def test_abstain_creates_a_masked_ticket(kb, tmp_path):
    s = service(kb, tmp_path, raw=answer("Nie wiem.", None, action="abstain"))
    r = s.reply("telegram", "111", "Mój PESEL 92071314765, czy jest Multisport?")
    assert r.ticket_id and "→" in r.status or r.status
    files = list((tmp_path / "t").glob("*.json"))
    assert len(files) == 1 and "92071314765" not in files[0].read_text()
    assert "92071314765" not in (tmp_path / "log.jsonl").read_text()


def test_telegram_update_roundtrip(kb, tmp_path):
    sent = []
    bot = telegram.TelegramBot("TOKEN", service(kb, tmp_path), post=lambda url, p: sent.append((url, p)) or {"result": []})
    bot.handle_update({"update_id": 5, "message": {"text": "Ile dni urlopu na żądanie?", "from": {"id": 111},
                                                   "chat": {"id": 42}}})
    url, payload = sent[0]
    assert url.endswith("/sendMessage") and payload["chat_id"] == 42
    assert "4 dni" in payload["text"] and "Procedura urlopowa" in payload["text"]
    buttons = payload["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in buttons] == ["helpful", "not_helpful", "to_hr"]
    bot.handle_update({"update_id": 6, "callback_query": {"id": "c1", "data": "to_hr", "from": {"id": 111}}})
    assert sent[1][0].endswith("/answerCallbackQuery") and "HR" in sent[1][1]["text"]


def test_telegram_poll_moves_the_offset(kb, tmp_path):
    calls = []

    def post(url, p):
        calls.append(p)
        return {"result": [{"update_id": 10, "message": {"text": "hej", "from": {"id": 999}, "chat": {"id": 1}}}]} \
            if url.endswith("getUpdates") else {}
    bot = telegram.TelegramBot("T", service(kb, tmp_path), post=post)
    assert bot.poll_once() == 1 and bot.offset == 11


def test_slack_blocks_and_bot_messages_ignored(kb, tmp_path):
    s = service(kb, tmp_path)
    said = []
    slack.handle_message(s, {"user": "U1", "text": "Ile dni urlopu na żądanie?"}, lambda **kw: said.append(kw))
    blocks = said[0]["blocks"]
    assert blocks[0]["type"] == "context" and "AI" in blocks[0]["elements"][0]["text"]
    assert any(b["type"] == "actions" for b in blocks)
    slack.handle_message(s, {"user": "U1", "text": "x", "bot_id": "B1"}, lambda **kw: said.append(kw))
    assert len(said) == 1


def test_teams_turn_uses_entra_object_id(kb, tmp_path):
    s = service(kb, tmp_path)
    sent = []

    class Ctx:
        activity = SimpleNamespace(text="Ile dni urlopu na żądanie?", value=None,
                                   from_property=SimpleNamespace(id="29:xyz", aad_object_id="aad-1"))

        async def send_activity(self, msg):
            sent.append(msg)

    asyncio.run(teams.handle_turn(s, Ctx()))
    assert "4 dni" in sent[0] and "**Procedura urlopowa" in sent[0]
    card = teams.to_adaptive_card(s.reply("teams", "aad-1", "Ile dni urlopu na żądanie?"))
    assert card["type"] == "AdaptiveCard" and card["actions"][0]["type"] == "Action.Submit"
