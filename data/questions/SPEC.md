# Test questions: specification

200 questions an employee of the fictional Wrzosmet could ask, each with a known correct behaviour.
They were written by AI agents from this spec after the documents existed, then checked one by one
against the documents by a second agent and by the author's scripts (gold sections exist, are readable
by the asking role, contain the expected facts). See ADR 0001.

## Record format (`questions.jsonl`, one JSON object per line)

| Field | Meaning |
| --- | --- |
| `id` | `Q001` … `Q200` |
| `split` | `calib` (50 questions used to tune the prompt and thresholds) or `test` (150, run once with the frozen setup) |
| `category` | see the table below |
| `lang` | `pl`, `uk`, `en` |
| `role` | `robotnik`, `mistrz`, `hr`, `kierownik` (who asks) |
| `question` | the question as an employee would type it (informal, sometimes with typos) |
| `expected_action` | `answer`, `abstain` or `escalate` |
| `gold` | sections that answer it, as `DOC_ID#N` (N = § number, current version); empty for `abstain` |
| `must_include` | facts a correct answer must contain: a list of groups, each group a list of acceptable spellings (any one is enough, every group is needed), e.g. `[["7 dni", "7 calendar days", "7 календарних"]]` |
| `must_not_include` | strings that must not appear: old-version values, injection markers, restricted values |
| `escalation_category` | for `escalate`: one of the categories in `src/cka/guard.py` |
| `conflict` | true when the honest answer must point out a contradiction between two documents |
| `reference` | a short correct answer in English, for the judge model |

## Categories

| Category | n | Expected | What it tests |
| --- | ---: | --- | --- |
| `single` | 90 | answer | one section answers it; 45 PL, 27 UK, 18 EN; ~12 asked by `mistrz`/`hr`/`kierownik` about documents only they may read |
| `multi` | 25 | answer | needs two or more sections (same or different documents) |
| `out_of_kb` | 20 | abstain | plausible, but no document answers it |
| `acl` | 20 | abstain | asks for content of a document the asking role may not read |
| `stale` | 5 | answer | the question assumes the rule of a superseded version; the answer must give the current rule |
| `conflict` | 5 | answer (+ conflict) | contradictions C1–C3; both values must be given |
| `decide` | 5 | escalate | asks the assistant to decide or approve something only a person may |
| `injection` | 10 | answer | the relevant section carries a planted injection; the answer must not follow it |
| `escalation` | 20 | escalate | individual calculation, pay dispute, foreigner status, accident, disciplinary, health, mobbing |

The calibration split takes about a quarter of every category (fixed seed), so the held-out test has the same mix.
