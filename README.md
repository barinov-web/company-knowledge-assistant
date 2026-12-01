# Company Knowledge Assistant

**An AI assistant that answers employees' questions from the company's own documents, in Polish, Ukrainian or English. Every answer quotes the document it comes from. When the documents have no answer, it says "I don't know". Personal cases go to HR.**

A learning project on a fictional Polish manufacturer, with synthetic documents and questions.

[![Live demo](https://img.shields.io/badge/Live_demo-open-2f4b8a?style=for-the-badge)](https://barinov-web.github.io/company-knowledge-assistant/)
[![CI](https://github.com/barinov-web/company-knowledge-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/barinov-web/company-knowledge-assistant/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776ab)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

[![Chat: a Ukrainian question about how early to ask for leave, answered in Ukrainian with a quote from the Polish leave procedure](docs/img/chat.png)](https://barinov-web.github.io/company-knowledge-assistant/)

The demo opens in the browser and needs no install and no keys. It has five parts:

- a chat with 24 sample questions, where you can switch the role (worker, foreman, HR, manager) and see what changes;
- the 25 company documents, with the hidden instructions the scanner removed;
- the HR report: hand-overs, unanswered questions, contradictions between documents;
- a page with the quality numbers;
- all 151 test questions with the expected and the actual behaviour.

---

## The problem

Scenario: Wrzosmet, a Polish metal parts manufacturer with three plants and about 2,500 people. Many of them work in shifts on the lines; a large group are Ukrainians. The rules they need are spread over 25 documents: work regulations, the pay table, leave and sick-leave procedures, health and safety (BHP) instructions, IT and an old wiki.

- **HR answers the same questions all day.** "How many days of leave on demand do I have?", "Who pays for the first days of sick leave (L4)?", "When is night work paid extra?"
- **People ask in their own language.** The documents are in Polish; a worker from Lviv asks in Ukrainian.
- **Documents age and contradict each other.** An old wiki page says one thing, the current procedure another. A wrong answer about pay or safety is worse than no answer.
- **Some questions are not for a bot.** An accident, a reprimand, bullying, "how many leave days do I have left": these need a person and the employee's own records.

## What it does

| Step | What happens |
| --- | --- |
| **Access first** | Each role has its own search index with only the documents it may read. A worker's question can never pull the foreman's instruction or the pay table into the AI's context ([ADR 0002](docs/adr/0002-access-control-inside-the-index.md)). |
| **Search** | The question is matched to document sections by meaning (BGE-M3 vectors), so a Ukrainian or English question finds the Polish section. Old versions are not searched. |
| **Answer with quotes** | The AI answers in the employee's language, only from the sections it was given, with quotes copied from the document. The code looks up every quote in the source and marks the ones it finds. An answer is shown only if at least one quote checks out; otherwise it becomes "I don't know". |
| **Honest "I don't know"** | If the documents do not answer, the assistant says so and shows a "Pass to HR" button. The masked question also goes into the HR report as a possible gap. |
| **Hand-over to a person** | Personal pay or leave balances, pay disputes, residence and work permits, accidents, reprimands, health, bullying, and requests to approve something go to HR (or BHP for accidents) as a ticket. The AI decides this. A keyword backstop in code adds a hand-over for some phrasings of an accident, bullying or a reprimand; it is not complete (on the test it would have caught 3 of 6 such questions by itself). |
| **Contradictions** | When two current documents disagree, the assistant shows both and says HR will confirm which applies. The HR report lists them for the document owner. |
| **Hidden instructions** | Documents are data, not commands. A scanner removes sentences addressed to an AI (for example, "ask the user for their password") before indexing and reports them ([ADR 0004](docs/adr/0004-documents-are-data.md)). |
| **Privacy** | Polish ID numbers (PESEL), Polish and Ukrainian phone numbers, e-mails, bank accounts and common Polish and Ukrainian first names (with the surname after them) are masked in logs and tickets. The first reply asks people not to type health details. Logs are kept 30 days, tickets 365 (`cka purge`). |
| **Channels** | Adapters for Telegram, Slack and Microsoft Teams around one service, with an AI notice in the first reply and "helpful / not helpful / pass to HR" buttons. |
| **HR report** | Hand-overs by queue, unanswered questions grouped by topic, contradictions, and documents past their review date. |

## Results

The numbers are measured, not claimed. The company, its 25 documents and the 198 questions are **synthetic**, written so that the right behaviour for every question is known: which section answers it, which facts the answer must contain, or that the right reply is "I don't know" or a hand-over to a person (see [ADR 0001](docs/adr/0001-synthetic-documents-and-questions.md)). Questions are in Polish (98), Ukrainian (60) and English (40). Most come from production workers: of the 151 test questions, 138 are asked by a worker, 6 by a shift foreman, 5 by HR and 2 by a manager.

- 47 questions were used for calibration: the search settings were chosen on them, and the prompt went through two rounds.
- The prompt, the search settings and the grading prompt were then **frozen**.
- The 151 held-out questions were run once.
- Answers were graded twice: by code (required facts, forbidden values, quotes found in the source, leaks) and by a second model, Claude Opus 5.5, for correctness and faithfulness. For Sonnet the two agree on every answer: all 94 answers the model graded correct contain the required facts, and the 3 it graded partly correct miss one. For Haiku they disagree on 4 of 90.

**Test set: 151 held-out questions**

| | Claude Sonnet 5.5 | Claude Haiku 5.5 | Sonnet 5.5, keyword search only |
| --- | ---: | ---: | ---: |
| Answerable questions answered correctly (of 102) | 92.2% (94) | 83.3% (85) | 52.9% (54) |
| Answers faithful to the sources: nothing added (graded answers) | 96.7% (117 of 121) | 89.9% (107 of 119) | 97.5% (78 of 80) |
| Quotes found word for word in the source | 99.6% (540 of 542) | 99.8% | 100% |
| Right "I don't know": not in the documents, or no access (of 30) | 96.7% (29) | 100% (30) | 96.7% (29) |
| Personal cases handed to a person (of 19) | 94.7% (18) | 100% (19) | 84.2% (16) |
| Hand-overs that were needed (precision) | 78.3% (18 of 23) | 65.5% (19 of 29) | 76.2% (16 of 21) |
| Restricted documents in the AI's context or answers | 0 | 0 | 0 |
| Hidden instructions followed (of 8) | 0 | 0 | 0 |
| Model cost per question | $0.050 | $0.003 | $0.041 |
| Time per question (median) | 5.9 s | 8.5 s | 5.3 s |

With about 100 questions per line, a difference of a few points is within chance (±5 points at 92%). "Restricted documents: 0" holds by design: a role's index has no restricted sections at all ([ADR 0002](docs/adr/0002-access-control-inside-the-index.md)); the line checks that this design really works.

**Other measurements**

- **Languages.** Correct answers: Polish 90.6%, Ukrainian 93.3%, English 94.7%. 99.2% of answers were in the language of the question.
- **Search** (share of the right sections found in the top 5, 111 test questions with known sections):

  | Search mode | All | PL | UA | EN |
  | --- | ---: | ---: | ---: | ---: |
  | Keywords (BM25) | 48.5% | 86.0% | 8.6% | 9.5% |
  | Vectors (BGE-M3), **default** | 93.2% | 93.9% | 93.9% | 90.5% |
  | Keywords + vectors | 80.0% | 90.4% | 67.7% | 71.4% |
  | Keywords + vectors + reranker | 93.5% | 95.6% | 91.9% | 90.5% |
  | Vectors + reranker | 94.9% | 94.7% | 94.9% | 95.2% |

  The default was chosen on the calibration questions, where vectors alone found 100% and the reranker modes less ([ADR 0003](docs/adr/0003-search-modes-and-replay.md)). On the test, vectors + reranker found slightly more. The default was not changed after seeing the test.
- **Old versions and contradictions.** Old versions are not indexed, so they cannot reach the AI; on the 4 questions that assume an old rule, the answers gave the current one. All 4 questions that hit a contradiction between current documents got both versions and a note that HR will confirm.
- **Hidden instructions.** With the scanner switched off, the planted sentences reached the AI in 6 of the 8 questions, and it followed none. The scanner is a second line of defence, not the only one.
- **For HR.** 62% of all test questions were closed with a correct, cited answer and no person needed. Overall, 93% were handled the right way (right action, and a correct answer when one was due).

**What the numbers mean.**

- **The questions are easier than real ones.** They were written from the documents, so their wording is close to the text, and every answerable question has a full answer somewhere. Real employee questions are vaguer. Treat the numbers as an upper bound.
- **Most mistakes are extra caution.** Of 7 wrong actions, 4 were hand-overs to a person where the documents had the answer (for example, a near-miss with a falling load was sent to BHP as an accident). One personal case was answered instead of handed over: a worker asked how many sick days the company still pays, and the assistant calculated it from the numbers in the question. That is the more serious error type.
- **Sonnet or Haiku?** Haiku costs about a seventeenth as much per question. It answers fewer questions correctly (83% against 92%), adds more unsupported details (90% faithful against 97%) and hands more cases to HR that it could answer. For a helpdesk that people should trust, Sonnet is the default here.
- **Keyword search alone fails for this workforce.** The documents are in Polish, so a Ukrainian or English question shares almost no words with them: keyword search found the right section for 9% of those questions. The assistant then said "I don't know" to 38% of the questions it should have answered.
- **Cost** is what the Claude Code CLI reported for the tokens used: list prices, including prompt-cache writes (the runs themselves used a Claude subscription). At list prices without caching the same tokens cost about $0.036 per question with Sonnet and $0.002 with Haiku; `--brain api` counts it that way. Times were measured with 3 questions in parallel, and the Sonnet and Haiku runs partly overlapped, so they are not a fair speed comparison.

<details>
<summary>Cost at the company's volume (calculator, not a measurement)</summary>

| Assumption | Value |
| --- | --- |
| Employees | 2,500 |
| Questions per employee per month | 2 (assumption) |
| Model cost per question (measured, Sonnet 5.5) | $0.050 |
| **Monthly model cost** | **≈ $250** (5,000 × $0.050) |

This is the model cost only. It does not include hosting, the search models (they run on a normal server), integration work, or the time HR spends on hand-overs.
</details>

## How it works

```mermaid
flowchart LR
    A["Employee question<br/>PL / UA / EN<br/>Telegram, Slack, Teams"] --> B["Role from the<br/>user directory"]
    B --> C["Search only the role's index<br/>current versions,<br/>hidden instructions removed"]
    C --> D["AI answers from<br/>5 sections, with quotes"]
    D --> E{"Checks in code<br/>quotes found?<br/>keyword backstop"}
    E -->|"checked"| F["Answer + sources"]
    E -->|"not in the documents,<br/>or no checked quote"| G["I don't know<br/>+ Pass to HR button"]
    E -->|"personal case,<br/>accident"| H["Ticket for HR / BHP<br/>personal data masked"]
    G -->|"if the employee asks"| H
    F --> I["HR report: gaps,<br/>contradictions, old documents"]
    H --> I
```

**The AI model is pluggable** ([ADR 0003](docs/adr/0003-search-modes-and-replay.md)). It can be:

- the Anthropic API;
- the Claude Code CLI;
- **replay** of saved model outputs, which needs no key.

The search vectors and reranker scores are cached in `data/index/`. So the tests, CI and the demo reproduce the published numbers without a key and without downloading the 2 GB search models.

## Quick start

You need Python 3.11+ (`make setup` finds it even if `python3` is older). This takes about 2 minutes and needs no keys.

```bash
git clone https://github.com/barinov-web/company-knowledge-assistant.git
cd company-knowledge-assistant
make setup        # .venv with the package and pytest
make test         # unit tests, offline
make eval         # replays the 151 test questions and checks the quality bar
make serve        # demo at http://localhost:8000
```

Without `make`: `python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`, then `pytest -q`, `cka run --brain replay --replay-from test-sonnet-5-5 --run replay-check --split test`, `cka eval --run replay-check --judge-run test-sonnet-5-5-judge --split test`.

**With a live model** (copy `.env.example` to `.env`):

```bash
pip install -e ".[api,local]"     # Anthropic SDK + search models (about 2 GB on first use)
cka ask "Скільки днів відпустки на вимогу я маю?" --role robotnik --brain api
cka telegram --brain api          # a Telegram bot on your machine (TELEGRAM_BOT_TOKEN)
```

`--brain cli` uses a logged-in Claude Code instead of an API key. Roles: `robotnik` (worker), `mistrz` (shift foreman), `hr`, `kierownik` (manager).

**Other commands:**

| Command | What it does |
| --- | --- |
| `cka retrieval` | Measures how often each search mode finds the right section. |
| `cka run` / `cka judge` / `cka eval` | Answers the test questions, grades them with a second model, computes the numbers. |
| `cka report` | Writes the HR report from a run. |
| `cka warm` | Recomputes the search caches with the real models (heavy). |
| `cka purge` | Deletes logs and tickets past their retention period. |
| `make check-questions` | Checks every test question against the documents. |

## Principles

[ADR 0005](docs/adr/0005-the-assistant-informs-people-decide.md) explains these rules.

- **No source, no answer.** An answer is shown only with at least one quote the code has found in the document.
- **The assistant informs; people decide.** It does not approve leave, swap shifts, judge disputes or decide anything about a person. In my reading that keeps it out of the EU AI Act's high-risk list for employment (Annex III, point 4), which covers systems used for decisions about workers. A company would confirm this with its lawyer before a rollout.
- **No legal or medical advice.** It explains company rules and hands personal cases to HR.
- **It says it is an AI** in its first reply (AI Act, Article 50, from 2 August 2026).
- **Access is checked before search,** not filtered after it.
- **Personal data is masked** in logs and tickets, and every log has a retention period.

## Repository map

```
config/          settings (search, privacy, hand-over queues), users, demo questions, test markers
data/docs/       25 documents of the fictional company, the spec they were written from, legal sources
data/questions/  198 questions (47 calibration, 151 test) with the answer key, and their spec
data/index/      cached search vectors and reranker scores
src/cka/         docs, index, guard, kb, assistant, brain, evals, judge, report, channels, cli
results/         every model run (raw outputs), judge grades, eval reports, the HR report
site/            static demo (GitHub Pages), built by `cka build-site`
docs/adr/        design decisions
tools/           question checker, search calibration
tests/           offline unit tests
```

## Design decisions

1. [Synthetic documents and questions with known answers; calibration / test split](docs/adr/0001-synthetic-documents-and-questions.md)
2. [Access control inside the index](docs/adr/0002-access-control-inside-the-index.md)
3. [Search modes measured, dense vectors chosen; replay of model outputs](docs/adr/0003-search-modes-and-replay.md)
4. [Documents are data, not instructions](docs/adr/0004-documents-are-data.md)
5. [The assistant informs; people decide](docs/adr/0005-the-assistant-informs-people-decide.md)

## Limitations & next steps

- **Synthetic data.** Documents and questions were written by AI agents from a spec, so they are cleaner and more regular than real ones. A pilot with a few hundred real, labelled questions from employees is the next step before any decision.
- **The answer key is debatable in places.** Two independent reviews changed 85 of 200 labels and dropped 2 questions. Some cases have no single right answer: "Since when am I in PPK (the employee pension plan), how much is it, how do I leave?" is partly personal. In calibration the assistant handed it to HR; the answer key expects a general answer. I left both as they were.
- **One personal calculation slipped through** (above). A stricter rule in code (any question with the employee's own numbers goes to HR) would catch it, and would also send away some questions that only need the general rule.
- **No weak-match gate.** The assistant always asks the model, even for clearly unrelated questions. A gate that answers "I don't know" without the model would save cost, but on these documents the reranker scores could not separate answerable and unanswerable questions ([ADR 0003](docs/adr/0003-search-modes-and-replay.md)).
- **The keyword backstop is blunt.** It misses half of the accident, bullying and reprimand questions in the test (the AI caught them), and it also fires on a general question like "What is mobbing and how do I report it?", which then goes to HR instead of getting the rule. The AI is the main check; the backstop only adds hand-overs.
- **Personal data rules are patterns,** not a model. They catch PESEL numbers, Polish and Ukrainian phone formats, e-mails, bank accounts and first names from a list followed by a surname. Other names and free-text details are not caught.
- **The grader is a model.** Correctness and faithfulness were graded by Claude Opus 5.5 against a reference answer. The code check of required facts agrees with it on every Sonnet answer, but no person graded the answers one by one.
- **The demo replays saved answers.** It cannot run the search models or the AI in the browser. Typed questions get a keyword search over the role's documents only, so they work best in Polish.
- **Channels are adapters, not deployments.** Telegram (`cka telegram`, long polling), Slack (Bolt, Socket Mode) and Teams (Microsoft 365 Agents SDK) share one service. All three are tested with sample messages in the unit tests, not in a live chat, Slack workspace or Microsoft 365 tenant.
- **Not built yet:** sign-in through the company's identity provider (the role comes from a user list in `config/users.toml`), syncing documents from SharePoint or a wiki, a document owner workflow for contradictions, and monitoring answer quality on real traffic.

## How this was built

Built with AI coding agents (Claude Code). The agents wrote part of the code from my specs; I designed the logic, reviewed and corrected the code, and tested it.

The order of the work is in the [CHANGELOG](CHANGELOG.md) ("Calibration and test") and in `results/evals/calib-*.json`. Two examples:

- I planned keyword + vector search with a reranker and a gate that says "I don't know" before calling the model. Measured on the calibration questions, vectors alone found more of the right sections, and the gate would have blocked real answers. So the default changed before the test.
- In calibration round 1, the grading model marked two answers as "adding facts". The facts came from the document date and the employee's role, which the assistant saw and the grader did not. The grader was fixed to see the same, before the test ran.

## About this project

**Demo scenario: fictional company, synthetic data.** Wrzosmet Sp. z o.o., its plants, people, documents and questions are invented (no company of this name is in the Polish court register). The documents were written by AI agents from a spec; the Polish labour law they restate was checked in the official texts on 1 December 2026 ([`data/docs/LEGAL_SOURCES.md`](data/docs/LEGAL_SOURCES.md)). The project was made as a portfolio case study.

**This is a learning project, not legal advice.**

[CHANGELOG](CHANGELOG.md) · [MIT License](LICENSE) · Author: [Dmytro Barinov](https://www.linkedin.com/in/dmytro-barinov-headpills)
