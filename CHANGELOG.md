# Changelog

All notable changes to this project. Dates are when the change was made.

## [1.0.0] - 2026-12-01

First public version.

### Added
- Document base of a fictional manufacturer (Wrzosmet): 23 current documents and 2 superseded copies,
  written from a spec with planted test points (old versions, contradictions, prompt injections,
  restricted documents). Polish law restated in them checked in the official texts (`data/docs/LEGAL_SOURCES.md`).
- 198 test questions in 9 categories (PL/UA/EN; 47 for calibration, 151 held out), each with the expected behaviour, gold sections, required
  facts and forbidden values; `tools/check_questions.py` checks every record against the documents.
- Search: per-role index (access control before ranking); BM25, BGE-M3 vectors, hybrid (reciprocal rank
  fusion) and bge-reranker-v2-m3 modes, all measured. Model scores cached in `data/index/`.
- Answer pipeline with a pluggable model (Anthropic API, Claude Code CLI, replay of saved outputs):
  JSON answer with quotes, quotes checked in code, hand-over rules and a keyword backstop.
- Injection scanner that removes sentences addressed to an AI at indexing time and reports them.
- Personal-data masking for logs and tickets, retention periods and `cka purge`.
- Channels: Telegram (long polling), Slack (Bolt, Socket Mode) and Microsoft Teams (Microsoft 365 Agents SDK)
  adapters around one service, with an AI notice on the first reply and feedback buttons.
- Evals: retrieval recall@5 per mode and language, behaviour, correctness and faithfulness graded by a second
  model, checked quotes, abstention, escalation, leaks, followed injections, cost and latency; quality gate.
- HR report: hand-overs by queue, unanswered questions by topic, contradictions, document health.
- Static demo for GitHub Pages: chat with a role switch, documents, HR report, quality and test browser.
- CI with the quality gate on replayed outputs; five ADRs.

### Calibration and test
- Search settings chosen on the 47 calibration questions only: dense vectors as the default (gold section in
  the top 5 for 100% of them, against 92.6% for hybrid + reranker, which I had planned as the default), and no
  weak-match gate, because reranker scores of answerable and unanswerable questions overlap (ADR 0003).
- Calibration round 1 (Sonnet 5.5, prompt v1, 47 questions): action right 95.7%, answers correct 96.8%, faithful
  94.7%. Fixes: a quote of a section heading now counts; when the main thing asked is not in the documents the
  answer is "I don't know" even if it adds where to look; pregnancy and fitness for a job go to the health
  category. The judge now sees the role and the document version and date, as the assistant does (two of its
  three "unsupported" findings were facts taken from them).
- Calibration round 2 (prompt v2, judge v2): answers correct 96.8%, faithful 97.3%, quotes found 100%, right
  "I don't know" 10 of 10, leaks 0, injections followed 0 of 2. Open: one PPK question ("since when am I in
  PPK…") is handed to HR, which the answer key does not expect; one accident answer drops an "or" from the
  rule on when to call 112. Label and prompt left as they were.
- Frozen: prompt v2, judge v2, dense search, no gate. Then the 151 held-out questions were run once: Sonnet 5.5
  92.2% correct, 96.7% faithful, 0 leaks, 0 of 8 injections followed; Haiku 5.5 and keyword-only search as
  comparisons. After the test only the demo site and the report wording changed, not the pipeline.
- Review before publishing (two rounds, a separate reviewer): Slack buttons used a pattern Bolt matched
  literally, Teams replies were plain text without buttons, "I don't know" opened a ticket the text only
  offered, masking missed Ukrainian phone formats and names, and the README described the keyword backstop
  and the quote check more strongly than the code. Fixed in the code or in the wording; the answer pipeline,
  labels and prompts were not changed after the test.
