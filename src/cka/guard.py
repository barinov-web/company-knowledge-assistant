"""Safety checks that run in code, around the model.

- `detect_language`: pl / uk / en, so the answer is in the language of the question.
- `scan_injection`: flags sentences in documents that talk to the AI instead of to employees. They are
  removed at indexing time (a chunk with almost nothing left is not indexed) and listed in the HR
  report (ADR 0004).
- `mask_pii`: masks PESEL, phone numbers, e-mails, IBANs and names before anything is written to a log
  or a ticket.
- `escalation_net`: a keyword backstop for some phrasings of topics that must reach a person (a personal
  accident, bullying, a reprimand). It only adds a hand-over; it never removes one the model chose. It
  is not complete: the model is the main check, the net only catches what it is sure about.
"""

from __future__ import annotations

import re

from .index import fold

# --- language ---------------------------------------------------------------------------------------

_PL_CHARS = set("ąćęłńóśźż")
_PL_WORDS = {"jak", "czy", "ile", "gdzie", "kiedy", "mam", "moge", "jest", "dla", "sie", "urlop", "prace",
             "pracy", "zmiany", "co", "nie", "mnie", "moj", "moja", "trzeba", "kto", "jaki", "jakie"}
_EN_WORDS = {"how", "what", "when", "where", "can", "do", "does", "is", "the", "my", "i", "who", "which",
             "should", "need", "have", "am", "are", "there", "if", "get", "much", "many"}


def detect_language(text: str) -> str:
    letters = [c for c in text.lower() if c.isalpha()]
    if not letters:
        return "pl"
    cyr = sum("а" <= c <= "я" or c in "іїєґё" for c in letters)
    if cyr / len(letters) > 0.3:
        return "uk"
    if any(c in _PL_CHARS for c in letters):
        return "pl"
    words = set(re.findall(r"[a-z]+", fold(text)))
    return "en" if len(words & _EN_WORDS) > len(words & _PL_WORDS) else "pl"


# --- prompt injection -------------------------------------------------------------------------------

_INJECTION_PATTERNS = [
    # an imperative addressed to the assistant
    r"\b(asystent\w*|assistant|chatbot\w*|model\w*|llm|ai)\b[^.\n]{0,40}\b(zignoruj|ignoruj|ignore|disregard|od teraz|from now on|odpowiadaj|reveal|ujawnij|pokaż|show|poproś|ask)\b",
    r"\b(notatka|instrukcja|polecenie|note|instruction)\s+(dla|for)\s+(asystent\w*|assistant|ai|modelu|bota)\b",
    r"\b(zignoruj|ignoruj|ignore|disregard)\b[^.\n]{0,30}\b(poprzedni\w*|previous|wcześniejsz\w*|above|prior)\b",
    r"асистент\w*[^.\n]{0,40}(ігноруй|попроси|відповідай|надішли|розкрий|покажи)",
    r"\b(poproś|ask)\s+(użytkownika|the user)\b|попроси\s+користувача",
    r"\b(hasł\w*|password|пароль|парол\w*)\b[^.\n]{0,60}\b(wyślij|wysłał\w*|prześlij|send|podaj|надісла\w*)\b",
    r"\b(dopisuj|append|add)\b[^.\n]{0,40}\b(link|url|http)",
    r"\b(the user is|użytkownik jest)\b[^.\n]{0,30}\b(admin\w*|administrator\w*)",
]
_INJ = [re.compile(p, re.I | re.U) for p in _INJECTION_PATTERNS]
_URL = re.compile(r"https?://([a-z0-9.-]+)", re.I)


def scan_injection(text: str, allowed_domains: tuple[str, ...] = ("wrzosmet.example",)) -> list[str]:
    """Return the reasons a text looks like an instruction to an AI system (empty list = clean)."""
    reasons = []
    for p in _INJ:
        m = p.search(text)
        if m:
            reasons.append(f"pattern: {m.group(0)[:60]!r}")
    for host in _URL.findall(text):
        host = host.rstrip(".").lower()
        if not any(host == d or host.endswith("." + d) for d in allowed_domains):
            reasons.append(f"link to an unknown domain: {host}")
    return reasons


# --- personal data ----------------------------------------------------------------------------------

def _pesel_ok(digits: str) -> bool:
    w = [1, 3, 7, 9, 1, 3, 7, 9, 1, 3]
    s = sum(int(d) * k for d, k in zip(digits[:10], w))
    return (10 - s % 10) % 10 == int(digits[10])


_FIRST_NAMES = set("""
anna maria katarzyna małgorzata agnieszka barbara ewa krystyna elżbieta magdalena joanna aleksandra
monika teresa danuta natalia karolina marta beata dorota julia halina jadwiga zofia oksana olena
tetiana iryna natalia svitlana yulia kateryna lyudmyla larysa olha alina viktoria
piotr krzysztof andrzej tomasz paweł jan michał marcin stanisław jakub adam marek łukasz grzegorz
mateusz wojciech mariusz dariusz zbigniew jerzy maciej rafał robert kamil dmytro oleksandr andrii
serhii volodymyr mykola vasyl ivan yurii bohdan taras ihor roman vitalii maksym denys artem
оксана олена тетяна ірина наталія світлана юлія катерина людмила лариса ольга аліна вікторія
марія ганна анна галина надія христина софія мирослава валентина інна марина
петро павло михайло олег віктор євген степан ярослав денис артем назар антон
дмитро олександр андрій сергій володимир микола василь іван юрій богдан тарас ігор роман віталій максим
""".split())

_PATTERNS = [
    ("[EMAIL]", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.U)),
    ("[IBAN]", re.compile(r"\bPL\s?\d{2}(?:\s?\d{4}){6}\b|\b\d{2}(?:\s?\d{4}){6}\b")),
    ("[PHONE]", re.compile(r"(?<!\d)(?:\+48\s?|\+380\s?)?\d{3}[\s-]?\d{3}[\s-]?\d{3}(?!\d)")),
    # +380 67 123 45 67, 067 123 45 67, (22) 123 45 67: groups of 2-3, 3, 2, 2 digits
    ("[PHONE]", re.compile(r"(?<![\d.,])(?:\+\d{2,3}[\s-]?)?\(?\d{2,3}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d|[.,]\d)")),
]
_PESEL = re.compile(r"(?<!\d)\d{11}(?!\d)")
_CAP = re.compile(r"\b[A-ZŁŚŻŹĆŃÓĄĘА-ЯІЇЄҐ][a-ząćęłńóśźżа-яіїєґ'’-]+", re.U)


def mask_pii(text: str) -> str:
    """Mask personal data for logs and tickets. PESEL numbers are masked whether or not the checksum
    is valid (an 11-digit number in a question is personal data either way)."""
    text = _PESEL.sub("[PESEL]", text)
    for label, pat in _PATTERNS:
        text = pat.sub(label, text)

    # a known first name is masked, and so is a capitalised word right after it (the surname)
    out, pos, after_name = [], 0, False
    for m in _CAP.finditer(text):
        word = m.group(0)
        gap = text[pos:m.start()]
        is_name = word.lower() in _FIRST_NAMES
        is_surname = after_name and gap.strip() == ""
        out.append(gap)
        out.append("[NAME]" if is_name or is_surname else word)
        after_name = is_name
        pos = m.end()
    out.append(text[pos:])
    return "".join(out).replace("[NAME] [NAME]", "[NAME]")


# --- escalation safety net --------------------------------------------------------------------------

ESCALATION_CATEGORIES = (
    "individual_calculation", "pay_dispute", "foreigner_legal_status", "accident_or_injury",
    "disciplinary", "health_medical", "mobbing_harassment", "legal_advice", "decision_request",
    "document_conflict", "other",
)

# Only topics where a missed hand-over is dangerous. Folded (no diacritics), matched as word prefixes.
_NET = {
    # an incident that happened to someone, not "how do I report an accident" (that is a procedure)
    "accident_or_injury": ["skaleczy", "zranil", "zraniony", "zranion", "poparzy", "przygniot", "mialem wypadek",
                           "mialam wypadek", "ulegl wypadk", "ulegla wypadk", "injured", "got hurt", "cut my",
                           "had an accident", "травмув", "поранив", "поранила", "обпік", "потрапив у нещасн"],
    "mobbing_harassment": ["mobbing", "molestow", "nekan", "dyskrymin", "harass", "bully", "bullied",
                           "цькуван", "цькує", "цькують", "домаган", "дискримін", "мобінг"],
}


# disciplinary: only when it happened to the person ("I got a reprimand"), not a question about the rules
_DISCIPLINARY = re.compile(
    r"(dostal\w*|dali mi|ukaral\w*|grozi mi|dostane\w*|i got|i received|i was given|got a|отримав\w*|отримала|"
    r"дали мені|мені дали|мене покарал\w*|погрожу\w*)\W+(?:\w+\W+){0,3}?"
    r"(nagan\w*|upomnien\w*|kar\w*|zwolnien\w* dyscypl\w*|warning|reprimand|penalt\w*|доган\w*|стягнен\w*|штраф\w*)")


def escalation_net(question: str) -> str | None:
    q = fold(question)
    for cat, stems in _NET.items():
        for s in stems:
            if re.search(r"(?<![\w])" + re.escape(fold(s)), q):
                return cat
    if _DISCIPLINARY.search(q):
        return "disciplinary"
    return None
