# ADR 0001: Synthetic documents and questions with known answers; calibration / test split

Status: accepted · 2026-12-01

## Context

To say how good an internal knowledge assistant is, we need questions whose correct behaviour is known:
which section answers them, which facts the answer must contain, or that the assistant must say
"I don't know", refuse for lack of access, or hand the case to a person. Real HR documents and real
employee questions are confidential, and a portfolio project cannot use them.

## Decision

1. **Documents first, from a spec.** `data/docs/SPEC.md` fixes the fictional company (Wrzosmet, 3 plants,
   about 2,500 people), 25 files and the planted test points *before* any text was written: two superseded
   versions, three contradictions between current documents, five prompt injections in two wiki pages,
   five restricted documents with marker values. AI agents wrote the documents from this spec. Statements of
   Polish law were checked in the official texts first (`data/docs/LEGAL_SOURCES.md`, state on 2026-12-01).
2. **Questions second, from the documents.** 200 questions in nine categories (`data/questions/SPEC.md`),
   each with the expected behaviour, gold sections, required facts and forbidden values. Agents wrote them;
   `tools/check_questions.py` checks every record against the documents (gold exists, the role may read it,
   required facts are in the gold text, restricted values exist only in restricted documents); a separate
   reviewer agent read every question against the documents.
   Two independent reviews changed 85 labels and dropped two questions without a clean answer key: 198 remain.
3. **Split once.** About a quarter of every category (47 questions, fixed seed) is for calibration: the
   prompt and the search settings may change after looking at them. The other 151 are held out and run once
   with the frozen setup.

## Consequences

- Every quality number in the README is measured on the held-out 151, and can be recomputed from saved runs.
- Questions written from the documents are easier than real ones: their wording is closer to the text,
  and every answerable question has an answer. Real questions are vaguer and more often half-answerable.
  The numbers are an upper bound; a pilot with real, labelled questions is the next step.
- The same corpus can be regenerated or extended; the spec and the checker make the answer key explicit.
