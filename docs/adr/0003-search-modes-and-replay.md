# ADR 0003: Search modes measured, dense vectors chosen; cached model outputs and replay

Status: accepted · 2026-12-01

## Context

Employees ask in Polish, Ukrainian and English; the documents are in Polish. Keyword search (BM25) is
strong on exact Polish terms (e-Kadry, L4, LOTO, §-numbers) and useless for a Ukrainian question. Dense
vectors handle other languages and paraphrases but miss exact codes. The assistant also has to decide when
the best match is too weak to answer.

## Decision

- **Chunks are sections** (`## § N.`) of a document version, with title, section, version and date kept for
  the citation.
- **Search modes built and measured:** BM25 (diacritics folded, words cut to 6 characters), BGE-M3 dense
  vectors, both fused with reciprocal rank fusion (hybrid), and either list reranked by
  `bge-reranker-v2-m3` (top 20 candidates). The top 5 chunks go to the model.
- **Default chosen on the calibration questions only** (47 questions, 34 with gold sections;
  `tools/calibrate_retrieval.py`, `results/evals/calib-retrieval-configs.json`). Gold section in the top 5:
  dense 100%; hybrid 77.9% (BM25 adds noise for Ukrainian questions: 62.5%); hybrid with keywords only for
  Polish questions 97.1%; hybrid + reranker 92.6%; dense + reranker 95.6%. I expected hybrid + reranker to
  win; on these documents it did not, so the default is **dense vectors**. The other modes stay in the code
  and are measured again on the held-out test questions.
- **No weak-match gate by default.** I planned to say "I don't know" without calling the model when the best
  reranker score is low. On the calibration questions the scores of answerable questions (from 0.02) and of
  questions that should get "I don't know" (up to 0.19) overlap, so any threshold either blocks real answers
  or lets most unanswerable questions through. The model decides instead, and an answer without a quote
  that the code finds in the source becomes "I don't know". The gate is still in the code
  (`min_rerank_score` for the rerank modes) and covered by a test.
- **Pluggable model** (as in sales-call-coach): Anthropic API, Claude Code CLI, or **replay** of saved
  outputs. The embedding and reranker scores are cached in `data/index/`.

## Consequences

- Tests, CI, the evals and the demo need no key and no 2 GB model download: they read the caches and the
  saved runs. `cka warm` (with `pip install -e ".[local]"`) recomputes the caches; a new question asked with
  `cka ask` uses the models live.
- The demo site cannot embed arbitrary text in the browser. It replays saved answers for 24 demo questions
  in every role, and runs a keyword search over the role's chunks in the browser for typed questions.
