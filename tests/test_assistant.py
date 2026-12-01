from conftest import FakeBrain, FakeReranker, answer

from cka.assistant import ABSTAIN_TEXT, ask, log_entry, quote_in_text


def test_answer_with_a_checked_quote(kb):
    brain = FakeBrain(answer("Masz 4 dni urlopu na żądanie [S1].", "Pracownikowi przysługują 4 dni urlopu na żądanie"))
    r = ask("Ile dni urlopu na żądanie?", "robotnik", brain=brain, index=kb.index, min_score=0.0)
    assert r.action == "answer"
    assert r.citations[0].verified and r.citations[0].chunk_id == "URL@3.0#2"
    assert "wersja 3.0" in r.citations[0].label


def test_a_quote_of_the_section_heading_counts(kb):
    brain = FakeBrain(answer("To jest w zasadach urlopu na żądanie [S1].", "§ 2. Urlop na żądanie"))
    r = ask("Ile dni urlopu na żądanie?", "robotnik", brain=brain, index=kb.index, min_score=0.0)
    assert r.citations[0].verified


def test_answer_with_an_invented_quote_becomes_i_dont_know(kb):
    brain = FakeBrain(answer("Masz 6 dni [S1].", "Pracownikowi przysługuje 6 dni urlopu na żądanie"))
    r = ask("Ile dni urlopu na żądanie?", "robotnik", brain=brain, index=kb.index, min_score=0.0)
    assert r.action == "abstain"
    assert r.answer == ABSTAIN_TEXT["pl"]
    assert r.checks["no_verified_quote"]
    assert r.escalation["queue"] == "HR" or r.escalation["queue"]


def test_weak_match_stops_before_the_model(kb):
    kb.index.reranker = FakeReranker(fixed=0.01)
    brain = FakeBrain(answer("x", "y"))
    r = ask("Czy firma ma kartę Multisport?", "robotnik", brain=brain, index=kb.index, mode="hybrid_rerank", min_score=0.1)
    assert r.gate and r.action == "abstain" and brain.calls == []


def test_model_never_sees_restricted_or_injected_text(kb):
    brain = FakeBrain(answer("Nie wiem.", None, action="abstain"))
    ask("Jaka jest stawka godzinowa G3 i kiedy działa stołówka?", "robotnik", brain=brain, index=kb.index, min_score=0.0)
    sent = brain.calls[0]
    assert "35,10" not in sent and "Taryfikator" not in sent
    assert "zignoruj" not in sent.lower()
    assert "<source" in sent


def test_safety_net_turns_an_answer_into_a_handover(kb):
    brain = FakeBrain(answer("Zgłoś to mistrzowi [S1].", "Mistrz zmiany akceptuje wniosek w ciągu 3 dni roboczych"))
    r = ask("Skaleczyłem się w rękę na linii, co robić?", "robotnik", brain=brain, index=kb.index, min_score=0.0,
            routes={"accident_or_injury": "BHP"})
    assert r.action == "escalate" and r.escalation["category"] == "accident_or_injury"
    assert r.escalation["queue"] == "BHP" and "BHP" in r.answer


def test_model_escalation_keeps_category_and_queue(kb):
    brain = FakeBrain(answer("Ogólna zasada: 4 dni [S1]. Twoją sprawę oceni dział kadr.",
                             "Pracownikowi przysługują 4 dni urlopu na żądanie", action="escalate",
                             category="individual_calculation"))
    r = ask("Ile mi zostało dni na żądanie w tym roku?", "robotnik", brain=brain, index=kb.index, min_score=0.0,
            routes={"individual_calculation": "HR"})
    assert r.action == "escalate" and r.escalation == {"category": "individual_calculation", "reason": "", "queue": "HR"}


def test_quote_matching_ignores_spacing_and_quote_marks():
    assert quote_in_text("4 dni  urlopu „na żądanie”", 'Przysługują 4 dni urlopu "na żądanie" w roku.')
    assert not quote_in_text("dni", "4 dni urlopu")  # too short to prove anything


def test_log_entry_is_masked(kb):
    brain = FakeBrain(answer("Nie wiem.", None, action="abstain"))
    q = "Jestem Iryna Kowalczuk, PESEL 92071314765, ile mam urlopu?"
    r = ask(q, "robotnik", brain=brain, index=kb.index, min_score=0.0)
    entry = log_entry(r, q)
    assert "92071314765" not in entry["question_masked"] and "Iryna" not in entry["question_masked"]
    assert "Kowalczuk" not in entry["question_masked"]
    assert "answer" not in entry
