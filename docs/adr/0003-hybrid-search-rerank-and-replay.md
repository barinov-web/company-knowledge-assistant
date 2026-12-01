# ADR 0003: Hybrid search with a reranker; cached model outputs and replay

Status: accepted · 2026-12-01

## Context

Employees ask in Polish, Ukrainian and English; the documents are in Polish. Keyword search (BM25) is
strong on exact Polish terms (e-Kadry, L4, LOTO, §-numbers) and useless for a Ukrainian question. Dense
vectors handle other languages and paraphrases but miss exact codes. The assistant also has to decide when
the best match is too weak to answer.

## Decision

- **Chunks are sections** (`## § N.`) of a document version, with title, section, version and date kept for
  the citation.
- **Search:** BM25 (diacritics folded, words cut to 6 characters) and BGE-M3 dense vectors, fused with
  reciprocal rank fusion; the top 20 are reranked by `bge-reranker-v2-m3`; the top 5 go to the model.
  All three modes and the baseline (BM25 only) are measured on the same questions.
- **Gate:** if the best reranker score is below a threshold tuned on the calibration questions, the
  assistant says "I don't know" and opens a ticket without calling the model.
- **Pluggable model** (as in sales-call-coach): Anthropic API, Claude Code CLI, or **replay** of saved
  outputs. The embedding and reranker scores are cached in `data/index/`.

## Consequences

- Tests, CI, the evals and the demo need no key and no 2 GB model download: they read the caches and the
  saved runs. `cka warm` (with `pip install -e ".[local]"`) recomputes the caches; a new question asked with
  `cka ask` uses the models live.
- The demo site cannot embed arbitrary text in the browser. It replays saved answers for 24 demo questions
  in every role, and runs a keyword search over the role's chunks in the browser for typed questions.
